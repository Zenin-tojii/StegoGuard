import argparse
import sys
import hashlib
import io
import json
import os
from pathlib import Path
import time
from typing import Any
from urllib import request as url_request
import numpy as np
from PIL import Image
from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}

MODE_INTERVALS = {
    "super_optimize": None,
    "optimized": 3600.0,
    "normal": 1800.0,
}

AUTO_REFRESH_SECONDS = {
    "10s": 10.0,
    "60s": 60.0,
    "manual": None,
}


def default_base_dir() -> Path:
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        return Path(local_app) / "StegoGuard"
    return Path.home() / ".stegoguard"


def default_config(base_dir: Path | None = None) -> dict[str, Any]:
    root = base_dir or default_base_dir()
    downloads = Path.home() / "Downloads"
    watched = [str(downloads)] if downloads.exists() else []
    return {
        "watched_folders": watched,
        "log_file": str(root / "logs" / "audit.jsonl"),
        "paused": False,
        "startup_enabled": False,
        "mode": "normal",
        "refresh_interval": "manual",
        "log_refresh_mode": "manual",
        "log_custom_seconds": 15.0,
        "settle_seconds": 0.4,
        "max_metadata_bytes": 4096,
        "lsb_randomness_threshold": 0.495,
        "server_handoff_enabled": False,
        "server_endpoint": "",
    }


def ensure_dirs(cfg: dict[str, Any], base_dir: Path | None = None) -> None:
    root = base_dir or default_base_dir()
    root.mkdir(parents=True, exist_ok=True)
    Path(cfg["log_file"]).parent.mkdir(parents=True, exist_ok=True)


def load_config(base_dir: Path | None = None) -> dict[str, Any]:
    root = base_dir or default_base_dir()
    cfg_path = root / "config.json"
    cfg = default_config(root)
    if cfg_path.exists():
        try:
            loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                cfg.update(loaded)
        except Exception:
            pass
    folders = []
    for item in cfg.get("watched_folders", []):
        p = Path(item)
        if p.exists() and p.is_dir():
            resolved = str(p.resolve())
            if resolved not in folders:
                folders.append(resolved)
    cfg["watched_folders"] = folders
    if cfg.get("mode") not in MODE_INTERVALS:
        cfg["mode"] = "normal"
    if cfg.get("refresh_interval") not in AUTO_REFRESH_SECONDS:
        cfg["refresh_interval"] = "manual"
    if cfg.get("log_refresh_mode") not in {"manual", "10s", "60s", "custom"}:
        cfg["log_refresh_mode"] = "manual"
    try:
        cfg["log_custom_seconds"] = max(1.0, float(cfg.get("log_custom_seconds", 15.0)))
    except Exception:
        cfg["log_custom_seconds"] = 15.0
    ensure_dirs(cfg, root)
    return cfg


def save_config(cfg: dict[str, Any], base_dir: Path | None = None) -> None:
    root = base_dir or default_base_dir()
    ensure_dirs(cfg, root)
    cfg_path = root / "config.json"
    cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def set_windows_startup(enable: bool, script_path: Path) -> bool:
    if os.name != "nt":
        return False
    try:
        import winreg
    except ImportError:
        return False
    run_key = r"Software\Microsoft\Windows\CurrentVersion\Run"
    app_name = "StegoGuard"
    if getattr(sys, "frozen", False):
        cmd = f'"{Path(sys.executable).resolve()}" --tray'
    else:
        cmd = f'"{Path(sys.executable).resolve()}" "{script_path.resolve()}" --tray'
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, run_key, 0, winreg.KEY_SET_VALUE) as key:
            if enable:
                winreg.SetValueEx(key, app_name, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, app_name)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def trailing_eof_bytes(raw: bytes, fmt: str) -> int:
    fmt_up = fmt.upper()
    if fmt_up == "PNG":
        iend = b"IEND"
        idx = raw.rfind(iend)
        if idx != -1 and idx + 8 <= len(raw):
            return max(0, len(raw) - (idx + 8))
    elif fmt_up in {"JPEG", "JPG"}:
        eoi = b"\xff\xd9"
        idx = raw.rfind(eoi)
        if idx != -1:
            return max(0, len(raw) - (idx + 2))
    return 0


def metadata_size_bytes(img: Image.Image) -> int:
    total = 0
    for k, v in (img.info or {}).items():
        if k in {"interlace", "gamma", "chromaticity", "dpi", "aspect"}:
            continue
        if isinstance(v, bytes):
            total += len(v)
        elif isinstance(v, str):
            total += len(v.encode("utf-8", errors="ignore"))
        else:
            total += len(str(v).encode("utf-8", errors="ignore"))
    exif = img.getexif()
    if exif:
        try:
            total += len(exif.tobytes())
        except Exception:
            pass
    return total


def lsb_ones_ratio(img: Image.Image) -> float:
    arr = np.asarray(img.convert("RGB"), dtype=np.uint8)
    if arr.size == 0:
        return 0.0
    return float(np.mean(arr & 1))


def analyze_image(file_path: Path, cfg: dict[str, Any]) -> dict[str, Any]:
    raw = file_path.read_bytes()
    with Image.open(io.BytesIO(raw)) as img:
        img.load()
        fmt = (img.format or file_path.suffix.lstrip(".")).upper()
        trail = trailing_eof_bytes(raw, fmt)
        meta_bytes = metadata_size_bytes(img)
        lsb_ratio = lsb_ones_ratio(img)
        lsb_deviation = abs(lsb_ratio - 0.5)
        suspicious_lsb = lsb_deviation < (0.5 - float(cfg.get("lsb_randomness_threshold", 0.495)))

        flags = []
        if trail > 0:
            flags.append(f"trailing_eof:{trail}B")
        if meta_bytes > int(cfg.get("max_metadata_bytes", 4096)):
            flags.append(f"metadata:{meta_bytes}B")
        if suspicious_lsb:
            flags.append(f"lsb_anomaly:{lsb_ratio:.4f}")

        flagged = len(flags) > 0
        clean_bytes = None
        out_ext = file_path.suffix.lower() or ".png"

        if flagged:
            has_alpha = "A" in img.getbands()
            out_ext = ".png" if (fmt == "PNG" or has_alpha) else ".jpg"
            out_fmt = "PNG" if out_ext == ".png" else "JPEG"
            clean_img = img.convert("RGBA" if out_fmt == "PNG" and has_alpha else "RGB")
            buf = io.BytesIO()
            if out_fmt == "PNG":
                clean_img.save(buf, format="PNG", optimize=True)
            else:
                clean_img.save(buf, format="JPEG", quality=95, subsampling=0)
            clean_bytes = buf.getvalue()

        digest = sha256_bytes(raw)
        return {
            "format": fmt,
            "out_ext": out_ext,
            "trailing_bytes": trail,
            "metadata_bytes": meta_bytes,
            "lsb_ratio": round(lsb_ratio, 4),
            "flags": flags,
            "flagged": flagged,
            "rebuilt": flagged and clean_bytes is not None,
            "clean_bytes": clean_bytes,
            "orig_sha256": digest,
            "clean_sha256": sha256_bytes(clean_bytes) if clean_bytes is not None else digest,
        }


def wait_until_settled(path: Path, settle_seconds: float = 0.4, timeout: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout
    last_size = -1
    stable_ticks = 0
    while time.monotonic() < deadline:
        if not path.exists() or not path.is_file():
            time.sleep(0.1)
            continue
        try:
            size = path.stat().st_size
            with path.open("rb"):
                pass
            if size > 0 and size == last_size:
                stable_ticks += 1
                if stable_ticks >= 2:
                    return True
            else:
                stable_ticks = 0
                last_size = size
        except OSError:
            stable_ticks = 0
        time.sleep(max(0.1, settle_seconds / 2))
    return path.exists() and path.is_file()


def send_server_handoff(cfg: dict[str, Any], entry: dict[str, Any]) -> None:
    if not cfg.get("server_handoff_enabled"):
        return
    endpoint = str(cfg.get("server_endpoint", "")).strip()
    if not endpoint.startswith(("http://", "https://")):
        return
    payload = json.dumps(entry).encode("utf-8")
    req = url_request.Request(
        endpoint,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with url_request.urlopen(req, timeout=2.0):
            pass
    except Exception:
        pass


def append_audit_log(cfg: dict[str, Any], entry: dict[str, Any]) -> None:
    log_path = Path(cfg["log_file"])
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")
    send_server_handoff(cfg, entry)


def process_image_file(file_path: Path, cfg: dict[str, Any]) -> dict[str, Any]:
    started = time.perf_counter()
    if not wait_until_settled(file_path, float(cfg.get("settle_seconds", 0.4))):
        return {"file": str(file_path), "status": "skipped_unsettled"}

    try:
        res = analyze_image(file_path, cfg)
    except Exception as exc:
        entry = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "file": str(file_path),
            "status": "error",
            "error": str(exc),
            "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
        }
        append_audit_log(cfg, entry)
        return entry

    target_path = file_path
    if res["rebuilt"] and res["clean_bytes"] is not None:
        target_path = file_path.with_suffix(res["out_ext"])
        tmp_path = file_path.parent / f".{file_path.stem}.stegoguard.tmp"
        tmp_path.write_bytes(res["clean_bytes"])
        if target_path != file_path and file_path.exists():
            file_path.unlink(missing_ok=True)
        tmp_path.replace(target_path)

    entry = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "source_file": str(file_path),
        "clean_file": str(target_path),
        "mode": cfg.get("mode", "normal"),
        "flagged": res["flagged"],
        "rebuilt": res["rebuilt"],
        "flags": res["flags"],
        "trailing_bytes": res["trailing_bytes"],
        "metadata_bytes": res["metadata_bytes"],
        "lsb_ratio": res["lsb_ratio"],
        "orig_sha256": res["orig_sha256"],
        "clean_sha256": res["clean_sha256"],
        "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
    }
    append_audit_log(cfg, entry)
    return entry


class WatchHandler(FileSystemEventHandler):
    def __init__(self, cfg_getter) -> None:
        super().__init__()
        self.cfg_getter = cfg_getter
        self._seen: dict[str, float] = {}

    def _handle(self, src_path: str) -> None:
        cfg = self.cfg_getter()
        if cfg.get("paused"):
            return
        p = Path(src_path)
        if p.name.startswith(".") or p.suffix.lower() not in IMAGE_EXTS:
            return
        try:
            resolved = p.resolve()
        except OSError:
            return
        now = time.monotonic()
        if now - self._seen.get(str(resolved), 0.0) < 2.0:
            return
        self._seen[str(resolved)] = now
        if resolved.exists() and resolved.is_file():
            res = process_image_file(resolved, cfg)
            clean_out = res.get("clean_file")
            if clean_out:
                self._seen[str(Path(clean_out).resolve())] = time.monotonic()

    def on_created(self, event) -> None:
        if not event.is_directory:
            self._handle(event.src_path)

    def on_moved(self, event) -> None:
        if not event.is_directory:
            self._handle(event.dest_path)


def sweep_watched_folders(base_dir: Path | None = None) -> int:
    cfg = load_config(base_dir)
    if cfg.get("paused"):
        return 0
    scanned = 0
    for folder in cfg.get("watched_folders", []):
        root = Path(folder)
        if not root.exists():
            continue
        for item in root.rglob("*"):
            if item.is_file() and not item.name.startswith(".") and item.suffix.lower() in IMAGE_EXTS:
                process_image_file(item, cfg)
                scanned += 1
    return scanned


def run_watcher(base_dir: Path | None = None) -> None:
    load_config(base_dir)
    observer = Observer()
    scheduled: set[str] = set()
    last_mode_sweep = time.monotonic()
    last_auto_sweep = time.monotonic()

    def sync_schedules() -> dict[str, Any]:
        current = load_config(base_dir)
        desired = set(current.get("watched_folders", []))
        for folder in desired - scheduled:
            handler = WatchHandler(lambda: load_config(base_dir))
            observer.schedule(handler, folder, recursive=True)
            scheduled.add(folder)
        return current

    sync_schedules()
    observer.start()
    try:
        while True:
            current = sync_schedules()
            now = time.monotonic()
            mode = current.get("mode", "normal")
            mode_gap = MODE_INTERVALS.get(mode)
            if mode_gap is not None and (now - last_mode_sweep) >= mode_gap:
                last_mode_sweep = now
                sweep_watched_folders(base_dir)

            interval_key = current.get("refresh_interval", "manual")
            auto_gap = AUTO_REFRESH_SECONDS.get(interval_key)
            if auto_gap is not None and (now - last_auto_sweep) >= auto_gap:
                last_auto_sweep = now
                sweep_watched_folders(base_dir)

            time.sleep(1.5)
    except KeyboardInterrupt:
        observer.stop()
    observer.join()


def add_watched_folder(folder_path: str, base_dir: Path | None = None) -> list[str]:
    p = Path(folder_path)
    if not p.exists() or not p.is_dir():
        raise ValueError("Path must be an existing directory")
    cfg = load_config(base_dir)
    resolved = str(p.resolve())
    folders = list(cfg.get("watched_folders", []))
    if resolved not in folders:
        folders.append(resolved)
    cfg["watched_folders"] = folders
    save_config(cfg, base_dir)
    return folders


def remove_watched_folder(folder_path: str, base_dir: Path | None = None) -> list[str]:
    cfg = load_config(base_dir)
    resolved = str(Path(folder_path).resolve())
    folders = [f for f in cfg.get("watched_folders", []) if str(Path(f).resolve()) != resolved]
    cfg["watched_folders"] = folders
    save_config(cfg, base_dir)
    return folders


def set_mode_config(mode: str, sweep: str | None = None, base_dir: Path | None = None) -> dict[str, Any]:
    if mode not in MODE_INTERVALS:
        raise ValueError("Mode must be one of: super_optimize, optimized, normal")
    cfg = load_config(base_dir)
    cfg["mode"] = mode
    if sweep is not None:
        if sweep not in AUTO_REFRESH_SECONDS:
            raise ValueError("Sweep must be one of: manual, 10s, 60s")
        cfg["refresh_interval"] = sweep
    save_config(cfg, base_dir)
    return cfg


def set_log_refresh_config(mode: str, custom_seconds: float | None = None, base_dir: Path | None = None) -> dict[str, Any]:
    if mode not in {"manual", "10s", "60s", "custom"}:
        raise ValueError("Log refresh mode must be one of: manual, 10s, 60s, custom")
    cfg = load_config(base_dir)
    cfg["log_refresh_mode"] = mode
    if custom_seconds is not None:
        if custom_seconds < 1.0:
            raise ValueError("Custom seconds must be 1 or higher")
        cfg["log_custom_seconds"] = float(custom_seconds)
    save_config(cfg, base_dir)
    return cfg


def set_server_handoff_config(enabled: bool, endpoint: str | None = None, base_dir: Path | None = None) -> dict[str, Any]:
    cfg = load_config(base_dir)
    cfg["server_handoff_enabled"] = bool(enabled)
    if endpoint is not None:
        cfg["server_endpoint"] = endpoint.strip()
    save_config(cfg, base_dir)
    return cfg


def uninstall_local(base_dir: Path | None = None, purge_data: bool = False) -> None:
    root = base_dir or default_base_dir()
    set_windows_startup(False, Path(__file__).resolve())
    if purge_data and root.exists():
        import shutil
        shutil.rmtree(root, ignore_errors=True)