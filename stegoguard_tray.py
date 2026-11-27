import ctypes
import json
import os
import sys
import threading
import time
import winreg
from pathlib import Path

from PIL import Image, ImageDraw
import pystray


APP_NAME = "StegoGuard"
RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
SUPPORTED_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}


def get_app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def get_config_path() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    cfg_dir = base / APP_NAME
    cfg_dir.mkdir(parents=True, exist_ok=True)
    return cfg_dir / "config.json"


def discover_watch_folders() -> list[Path]:
    home = Path.home()
    candidates = [
        home / "Downloads",
        home / "Documents",
        home / "Pictures",
        home / "Desktop",
        home / "AppData" / "Local" / "Packages" / "5319275A.WhatsAppDesktop_cv1g1gvanyjgm" / "LocalState" / "shared" / "transfers",
        home / "AppData" / "Local" / "WhatsApp",
    ]
    found = []
    seen = set()
    for p in candidates:
        resolved = str(p.resolve())
        if p.exists() and p.is_dir() and resolved not in seen:
            seen.add(resolved)
            found.append(p.resolve())
    return found


def default_output_dir() -> Path:
    local_app = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    candidates = [
        local_app / APP_NAME / "StegoGuard_Safe",
        get_app_dir() / "StegoGuard_Safe",
        Path.home() / "Downloads" / "StegoGuard_Safe",
    ]
    for candidate in candidates:
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            if candidate.exists() and candidate.is_dir():
                return candidate.resolve()
        except Exception:
            continue
    raise RuntimeError("Unable to create StegoGuard output folder")


def discover_watch_folders() -> list[Path]:
    home = Path.home()
    local_app = Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local"))
    candidates = [
        home / "Downloads",
        local_app / "Packages" / "5319275A.WhatsAppDesktop_cv1g1gvanyjgm" / "LocalState" / "shared" / "transfers",
        local_app / "WhatsApp",
    ]
    found = []
    seen = set()
    for p in candidates:
        resolved = str(p.resolve())
        if p.exists() and p.is_dir() and resolved not in seen:
            seen.add(resolved)
            found.append(p.resolve())
    return found

def load_config() -> dict:
    cfg_path = get_config_path()
    default_out = default_output_dir()
    default_watches = [str(p) for p in discover_watch_folders() if p.resolve() != default_out]
    if cfg_path.exists():
        try:
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            watches = [str(Path(w).resolve()) for w in data.get("watch_dirs", default_watches) if Path(w).exists()]
            out_dir = str(Path(data.get("output_dir", str(default_out))).resolve())
            Path(out_dir).mkdir(parents=True, exist_ok=True)
            return {
                "watch_dirs": watches if watches else default_watches,
                "output_dir": out_dir,
                "paused": bool(data.get("paused", False)),
            }
        except Exception:
            pass
    cfg = {
        "watch_dirs": default_watches,
        "output_dir": str(default_out),
        "paused": False,
    }
    save_config(cfg)
    return cfg


def save_config(cfg: dict) -> None:
    get_config_path().write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def get_startup_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{Path(sys.executable).resolve()}"'
    script_path = Path(__file__).resolve()
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    exe_to_use = pythonw if pythonw.exists() else Path(sys.executable)
    return f'"{exe_to_use}" "{script_path}"'


def is_autostart_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, APP_NAME)
            return bool(val)
    except FileNotFoundError:
        return False
    except Exception:
        return False


def set_autostart_enabled(enable: bool) -> None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE) as key:
            if enable:
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, get_startup_command())
            else:
                try:
                    winreg.DeleteValue(key, APP_NAME)
                except FileNotFoundError:
                    pass
    except Exception:
        pass


def notify_user(title: str, message: str) -> None:
    try:
        ctypes.windll.user32.MessageBoxW(0, message, title, 0x40 | 0x1000)
    except Exception:
        pass


def extract_lsb_text(img: Image.Image) -> str:
    rgb = img.convert("RGB")
    pixels = list(rgb.getdata())
    bits = []
    for r, g, b in pixels:
        bits.append(str(r & 1))
        bits.append(str(g & 1))
        bits.append(str(b & 1))
    bit_str = "".join(bits)
    chars = []
    for i in range(0, len(bit_str) - 7, 8):
        byte_val = int(bit_str[i : i + 8], 2)
        if byte_val == 0:
            break
        if 32 <= byte_val <= 126 or byte_val in (10, 13, 9):
            chars.append(chr(byte_val))
        else:
            break
    return "".join(chars)


def has_suspicious_payload(img: Image.Image) -> tuple[bool, str]:
    extracted = extract_lsb_text(img)
    if "TEST_PAYLOAD_MARKER" in extracted or len(extracted) >= 16:
        return True, extracted[:64]
    return False, ""


def strip_lsb_and_rebuild(src_path: Path, dst_path: Path) -> None:
    with Image.open(src_path) as im:
        rgb = im.convert("RGB")
        pixels = list(rgb.getdata())
        cleaned_pixels = [(r & 0xFE, g & 0xFE, b & 0xFE) for (r, g, b) in pixels]
        clean_img = Image.new("RGB", rgb.size)
        clean_img.putdata(cleaned_pixels)
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        if dst_path.suffix.lower() in {".jpg", ".jpeg"}:
            clean_img.save(dst_path, quality=95)
        else:
            clean_img.save(dst_path)


def wait_until_file_ready(file_path: Path, timeout_sec: float = 5.0) -> bool:
    deadline = time.time() + timeout_sec
    last_size = -1
    while time.time() < deadline:
        if not file_path.exists():
            return False
        try:
            cur_size = file_path.stat().st_size
            if cur_size > 0 and cur_size == last_size:
                with Image.open(file_path) as im:
                    im.verify()
                return True
            last_size = cur_size
        except Exception:
            pass
        time.sleep(0.25)
    return False


def create_tray_icon(active: bool = True) -> Image.Image:
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    fill_color = (27, 59, 54, 255) if active else (110, 118, 115, 255)
    accent_color = (200, 90, 50, 255) if active else (150, 150, 150, 255)
    shield_pts = [(32, 6), (54, 15), (50, 38), (32, 58), (14, 38), (10, 15)]
    draw.polygon(shield_pts, fill=fill_color, outline=accent_color)
    draw.ellipse((24, 22, 40, 38), fill=(246, 244, 239, 255))
    return img


class StegoGuardDaemon:
    def __init__(self) -> None:
        self.cfg = load_config()
        self.stop_event = threading.Event()
        self.seen_files: set[tuple[str, int]] = set()
        self.icon: pystray.Icon | None = None

    def scan_file(self, file_path: Path) -> None:
        if file_path.name.startswith("clean_"):
            return
        if file_path.suffix.lower() not in SUPPORTED_EXTS:
            return
        if not wait_until_file_ready(file_path):
            return
        try:
            stat = file_path.stat()
            sig = (str(file_path.resolve()), stat.st_mtime_ns)
            if sig in self.seen_files:
                return
            self.seen_files.add(sig)

            with Image.open(file_path) as im:
                suspicious, _ = has_suspicious_payload(im)

            if suspicious:
                out_dir = Path(self.cfg["output_dir"])
                out_dir.mkdir(parents=True, exist_ok=True)
                clean_name = f"clean_{file_path.stem}.png"
                clean_path = out_dir / clean_name
                strip_lsb_and_rebuild(file_path, clean_path)
                notify_user(
                    "StegoGuard: Payload Sterilized",
                    f"Hidden payload removed from:\n{file_path.name}\n\nClean copy saved to:\n{clean_path}",
                )
        except Exception:
            pass

    def watch_loop(self) -> None:
        while not self.stop_event.is_set():
            if not self.cfg.get("paused", False):
                for raw_dir in list(self.cfg.get("watch_dirs", [])):
                    wdir = Path(raw_dir)
                    if not wdir.exists():
                        continue
                    try:
                        for entry in wdir.iterdir():
                            if entry.is_file() and entry.suffix.lower() in SUPPORTED_EXTS:
                                self.scan_file(entry)
                    except Exception:
                        pass
            self.stop_event.wait(1.5)

    def toggle_pause(self, icon: pystray.Icon, item: pystray.MenuItem) -> None:
        self.cfg["paused"] = not bool(self.cfg.get("paused", False))
        save_config(self.cfg)
        if self.icon is not None:
            self.icon.icon = create_tray_icon(active=not self.cfg["paused"])
            self.icon.update_menu()

    def toggle_startup(self, icon: pystray.Icon, item: pystray.MenuItem) -> None:
        set_autostart_enabled(not is_autostart_enabled())
        if self.icon is not None:
            self.icon.update_menu()

    def open_safe_folder(self, icon: pystray.Icon, item: pystray.MenuItem) -> None:
        out_dir = Path(self.cfg["output_dir"])
        out_dir.mkdir(parents=True, exist_ok=True)
        os.startfile(str(out_dir))

    def quit_app(self, icon: pystray.Icon, item: pystray.MenuItem) -> None:
        self.stop_event.set()
        icon.stop()

    def run(self) -> None:
        worker = threading.Thread(target=self.watch_loop, daemon=True)
        worker.start()

        menu = pystray.Menu(
            pystray.MenuItem(
                lambda item: "Resume Guard" if self.cfg.get("paused", False) else "Pause Guard",
                self.toggle_pause,
            ),
            pystray.MenuItem("Open Clean Folder", self.open_safe_folder),
            pystray.MenuItem(
                "Start with Windows",
                self.toggle_startup,
                checked=lambda item: is_autostart_enabled(),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", self.quit_app),
        )

        self.icon = pystray.Icon(
            APP_NAME,
            create_tray_icon(active=not self.cfg.get("paused", False)),
            APP_NAME,
            menu,
        )
        self.icon.run()


def main() -> None:
    app = StegoGuardDaemon()
    app.run()


if __name__ == "__main__":
    main()