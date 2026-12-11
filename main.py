import argparse
import json
from pathlib import Path
import threading
import tkinter as tk
from tkinter import filedialog, messagebox
import webbrowser
from PIL import Image, ImageDraw
import pystray

from guard import (
    add_watched_folder,
    default_base_dir,
    default_config,
    load_config,
    remove_watched_folder,
    run_watcher,
    save_config,
    set_windows_startup,
    sweep_watched_folders,
    uninstall_local,
)

AUTHOR_NAME = "Ibrahim Khan"
GITHUB_URL = "https://github.com/Zenin-tojii"
INSTAGRAM_URL = "https://instagram.com/__zenin_.toji__"
PORTFOLIO_URL = "https://zenintoji.vercel.app"

COLORS = {
    "main_bg": "#EBE2CC",
    "elem_bg": "#DED6C1",
    "least_bg": "#B7B09E",
    "ink": "#000000",
    "accent": "#2C2923",
    "accent_fg": "#EBE2CC",
    "clean": "#165B33",
    "flagged": "#9E1B24",
}

MODE_LABELS = {
    "super_optimize": "Super Optimize (Manual)",
    "optimized": "Optimized (1 hr)",
    "normal": "Normal (30 min)",
}
LABEL_TO_MODE = {v: k for k, v in MODE_LABELS.items()}

INTERVAL_LABELS = {
    "manual": "Manual Touch",
    "10s": "Every 10s",
    "60s": "Every 60s",
}
LABEL_TO_INTERVAL = {v: k for k, v in INTERVAL_LABELS.items()}

LOG_REFRESH_LABELS = {
    "manual": "Manual",
    "10s": "Every 10s",
    "60s": "Every 60s",
    "custom": "Custom Seconds",
}
LABEL_TO_LOG_REFRESH = {v: k for k, v in LOG_REFRESH_LABELS.items()}


def make_tray_icon_image(paused: bool = False) -> Image.Image:
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    bg = (44, 41, 35, 255) if not paused else (183, 176, 158, 255)
    draw.rounded_rectangle([6, 6, 58, 58], radius=12, fill=bg)
    draw.polygon([(32, 14), (48, 21), (45, 41), (32, 51), (19, 41), (16, 21)], fill=(235, 226, 204, 255))
    inner = (22, 91, 51, 255) if not paused else (158, 27, 36, 255)
    draw.polygon([(32, 19), (43, 24), (41, 38), (32, 46), (23, 38), (21, 24)], fill=inner)
    return img


def describe_finding(item: dict) -> str:
    if item.get("status") == "error":
        return f"Error: {item.get('error', 'unknown error')}"
    if not item.get("flagged"):
        return "Clean image (kept as-is)"
    reasons = []
    for f in item.get("flags", []):
        if f.startswith("trailing_eof:"):
            size = f.split(":", 1)[1]
            reasons.append(f"trailing data after end of file ({size})")
        elif f.startswith("metadata:"):
            size = f.split(":", 1)[1]
            reasons.append(f"oversized metadata ({size})")
        elif f.startswith("lsb_anomaly:"):
            reasons.append("pixel bit anomaly")
        else:
            reasons.append(f)
    return f"Sanitized & rebuilt ({', '.join(reasons)})"


def read_recent_logs(log_path: Path, limit: int = 35) -> list[dict]:
    if not log_path.exists():
        return []
    lines = log_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    out = []
    for line in lines[-limit:]:
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except Exception:
            pass
    return list(reversed(out))


class StegoGuardWindow:
    def __init__(self, base_dir: Path | None = None, on_state_change=None, hide_to_tray: bool = False) -> None:
        self.base_dir = base_dir or default_base_dir()
        self.on_state_change = on_state_change
        self.hide_to_tray = hide_to_tray
        self.root = tk.Tk()
        self.root.title("StegoGuard v2.0")
        self.root.geometry("840x540")
        self.root.minsize(720, 480)
        self.root.configure(bg=COLORS["main_bg"])
        self.root.protocol("WM_DELETE_WINDOW", self._on_close_request)

        self.nav_buttons: dict[str, tk.Button] = {}
        self.pages: dict[str, tk.Frame] = {}
        self.active_page = "folders"
        self._log_timer = None

        self._build_ui()
        self.show_page("folders")
        self.refresh_all()
        self._reschedule_log_timer()

    def _on_close_request(self) -> None:
        if self._log_timer is not None:
            try:
                self.root.after_cancel(self._log_timer)
            except Exception:
                pass
            self._log_timer = None
        if self.hide_to_tray:
            self.root.withdraw()
        else:
            self.root.destroy()

    def reveal_window(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        self.refresh_all()
        self._reschedule_log_timer()

    def _build_ui(self) -> None:
        top = tk.Frame(self.root, bg=COLORS["elem_bg"], padx=16, pady=10)
        top.pack(fill="x")

        tk.Label(top, text="StegoGuard v2.0", bg=COLORS["elem_bg"], fg=COLORS["ink"], font=("Segoe UI Bold", 12)).pack(side="left")

        self.status_lbl = tk.Label(top, text="ACTIVE", bg=COLORS["least_bg"], fg=COLORS["clean"], font=("Segoe UI Bold", 8), padx=8, pady=2)
        self.status_lbl.pack(side="left", padx=(12, 0))

        self.summary_lbl = tk.Label(top, text="", bg=COLORS["elem_bg"], fg=COLORS["ink"], font=("Segoe UI", 9))
        self.summary_lbl.pack(side="left", padx=(12, 0))

        self.pause_btn = tk.Button(
            top,
            text="Pause",
            bg=COLORS["least_bg"],
            fg=COLORS["ink"],
            activebackground=COLORS["accent"],
            activeforeground=COLORS["accent_fg"],
            relief="flat",
            padx=12,
            pady=4,
            font=("Segoe UI Semibold", 9),
            cursor="hand2",
            command=self.toggle_pause,
        )
        self.pause_btn.pack(side="right", padx=(8, 0))

        tk.Button(
            top,
            text="Refresh",
            bg=COLORS["accent"],
            fg=COLORS["accent_fg"],
            activebackground=COLORS["least_bg"],
            activeforeground=COLORS["ink"],
            relief="flat",
            padx=12,
            pady=4,
            font=("Segoe UI Semibold", 9),
            cursor="hand2",
            command=self.manual_refresh,
        ).pack(side="right")

        body = tk.Frame(self.root, bg=COLORS["main_bg"])
        body.pack(fill="both", expand=True)

        nav = tk.Frame(body, bg=COLORS["least_bg"], width=170)
        nav.pack(side="left", fill="y")
        nav.pack_propagate(False)

        for key, label in [
            ("folders", "Watch Folders"),
            ("logs", "Activity Log"),
            ("settings", "Settings"),
            ("credits", "Credits"),
        ]:
            btn = tk.Button(
                nav,
                text=label,
                anchor="w",
                bg=COLORS["least_bg"],
                fg=COLORS["ink"],
                activebackground=COLORS["elem_bg"],
                activeforeground=COLORS["ink"],
                relief="flat",
                padx=14,
                pady=10,
                font=("Segoe UI Semibold", 9),
                cursor="hand2",
                command=lambda k=key: self.show_page(k),
            )
            btn.pack(fill="x", padx=6, pady=(6, 0))
            self.nav_buttons[key] = btn

        self.stage = tk.Frame(body, bg=COLORS["main_bg"], padx=18, pady=14)
        self.stage.pack(side="left", fill="both", expand=True)

        self._build_folders_page()
        self._build_logs_page()
        self._build_settings_page()
        self._build_credits_page()

    def _build_folders_page(self) -> None:
        page = tk.Frame(self.stage, bg=COLORS["main_bg"])
        self.pages["folders"] = page

        tk.Label(page, text="Watched Folders", bg=COLORS["main_bg"], fg=COLORS["ink"], font=("Segoe UI Bold", 13)).pack(anchor="w")
        tk.Label(
            page,
            text="Folders only. Clean files stay untouched; flagged files are sanitized in place.",
            bg=COLORS["main_bg"],
            fg=COLORS["ink"],
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(2, 10))

        self.folder_list = tk.Listbox(
            page,
            bg=COLORS["elem_bg"],
            fg=COLORS["ink"],
            selectbackground=COLORS["accent"],
            selectforeground=COLORS["accent_fg"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=COLORS["least_bg"],
            font=("Consolas", 9),
            activestyle="none",
        )
        self.folder_list.pack(fill="both", expand=True)

        row = tk.Frame(page, bg=COLORS["main_bg"])
        row.pack(fill="x", pady=(10, 0))
        tk.Button(
            row,
            text="Add Folder",
            bg=COLORS["accent"],
            fg=COLORS["accent_fg"],
            relief="flat",
            padx=14,
            pady=6,
            font=("Segoe UI Semibold", 9),
            cursor="hand2",
            command=self.add_folder_dialog,
        ).pack(side="left")
        tk.Button(
            row,
            text="Remove Folder",
            bg=COLORS["elem_bg"],
            fg=COLORS["ink"],
            relief="flat",
            padx=14,
            pady=6,
            font=("Segoe UI Semibold", 9),
            cursor="hand2",
            command=self.remove_selected_folder,
        ).pack(side="left", padx=(8, 0))

    def _build_logs_page(self) -> None:
        page = tk.Frame(self.stage, bg=COLORS["main_bg"])
        self.pages["logs"] = page

        hdr = tk.Frame(page, bg=COLORS["main_bg"])
        hdr.pack(fill="x", pady=(0, 8))
        tk.Label(hdr, text="Activity Log", bg=COLORS["main_bg"], fg=COLORS["ink"], font=("Segoe UI Bold", 13)).pack(side="left")
        tk.Button(
            hdr,
            text="Refresh Log",
            bg=COLORS["elem_bg"],
            fg=COLORS["ink"],
            relief="flat",
            padx=10,
            pady=4,
            font=("Segoe UI Semibold", 9),
            cursor="hand2",
            command=self.refresh_logs,
        ).pack(side="right")

        self.log_box = tk.Text(
            page,
            bg=COLORS["elem_bg"],
            fg=COLORS["ink"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=COLORS["least_bg"],
            wrap="word",
            font=("Segoe UI", 9),
            padx=12,
            pady=10,
        )
        self.log_box.pack(fill="both", expand=True)
        self.log_box.tag_configure("clean_txt", foreground=COLORS["clean"], font=("Segoe UI Semibold", 9))
        self.log_box.tag_configure("flag_txt", foreground=COLORS["flagged"], font=("Segoe UI Semibold", 9))
        self.log_box.tag_configure("sub_txt", foreground=COLORS["ink"], font=("Segoe UI", 8))
        self.log_box.configure(state="disabled")

    def _build_settings_page(self) -> None:
        page = tk.Frame(self.stage, bg=COLORS["main_bg"])
        self.pages["settings"] = page

        tk.Label(page, text="Settings", bg=COLORS["main_bg"], fg=COLORS["ink"], font=("Segoe UI Bold", 13)).pack(anchor="w", pady=(0, 8))

        sec1 = tk.Frame(page, bg=COLORS["elem_bg"], padx=14, pady=12)
        sec1.pack(fill="x", pady=(0, 10))

        tk.Label(sec1, text="Optimization & Refresh", bg=COLORS["elem_bg"], fg=COLORS["ink"], font=("Segoe UI Bold", 10)).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 6))

        tk.Label(sec1, text="Mode", bg=COLORS["elem_bg"], fg=COLORS["ink"], font=("Segoe UI", 9)).grid(row=1, column=0, sticky="w", padx=(0, 12), pady=4)
        self.mode_var = tk.StringVar()
        m_menu = tk.OptionMenu(sec1, self.mode_var, *MODE_LABELS.values())
        m_menu.configure(bg=COLORS["least_bg"], fg=COLORS["ink"], activebackground=COLORS["main_bg"], relief="flat", font=("Segoe UI", 9))
        m_menu["menu"].configure(bg=COLORS["elem_bg"], fg=COLORS["ink"], activebackground=COLORS["least_bg"])
        m_menu.grid(row=1, column=1, sticky="w", pady=4)

        tk.Label(sec1, text="24/7 Sweep", bg=COLORS["elem_bg"], fg=COLORS["ink"], font=("Segoe UI", 9)).grid(row=2, column=0, sticky="w", padx=(0, 12), pady=4)
        self.interval_var = tk.StringVar()
        i_menu = tk.OptionMenu(sec1, self.interval_var, *INTERVAL_LABELS.values())
        i_menu.configure(bg=COLORS["least_bg"], fg=COLORS["ink"], activebackground=COLORS["main_bg"], relief="flat", font=("Segoe UI", 9))
        i_menu["menu"].configure(bg=COLORS["elem_bg"], fg=COLORS["ink"], activebackground=COLORS["least_bg"])
        i_menu.grid(row=2, column=1, sticky="w", pady=4)

        tk.Label(sec1, text="Audit Log Refresh", bg=COLORS["elem_bg"], fg=COLORS["ink"], font=("Segoe UI", 9)).grid(row=3, column=0, sticky="w", padx=(0, 12), pady=4)
        self.log_refresh_var = tk.StringVar()
        l_menu = tk.OptionMenu(sec1, self.log_refresh_var, *LOG_REFRESH_LABELS.values())
        l_menu.configure(bg=COLORS["least_bg"], fg=COLORS["ink"], activebackground=COLORS["main_bg"], relief="flat", font=("Segoe UI", 9))
        l_menu["menu"].configure(bg=COLORS["elem_bg"], fg=COLORS["ink"], activebackground=COLORS["least_bg"])
        l_menu.grid(row=3, column=1, sticky="w", pady=4)

        c_frame = tk.Frame(sec1, bg=COLORS["elem_bg"])
        c_frame.grid(row=3, column=2, sticky="w", padx=(12, 0))
        tk.Label(c_frame, text="Custom (sec)", bg=COLORS["elem_bg"], fg=COLORS["ink"], font=("Segoe UI", 9)).pack(side="left", padx=(0, 6))
        self.custom_sec_entry = tk.Entry(
            c_frame,
            width=8,
            bg=COLORS["main_bg"],
            fg=COLORS["ink"],
            insertbackground=COLORS["ink"],
            relief="flat",
            font=("Consolas", 9),
        )
        self.custom_sec_entry.pack(side="left", ipady=3)

        sec2 = tk.Frame(page, bg=COLORS["least_bg"], padx=14, pady=12)
        sec2.pack(fill="x", pady=(0, 10))

        tk.Label(sec2, text="Startup & Server Handoff", bg=COLORS["least_bg"], fg=COLORS["ink"], font=("Segoe UI Bold", 10)).pack(anchor="w", pady=(0, 4))

        self.startup_var = tk.BooleanVar()
        tk.Checkbutton(
            sec2,
            text="Run at Windows startup",
            variable=self.startup_var,
            bg=COLORS["least_bg"],
            fg=COLORS["ink"],
            selectcolor=COLORS["main_bg"],
            activebackground=COLORS["least_bg"],
            font=("Segoe UI", 9),
        ).pack(anchor="w")

        self.handoff_var = tk.BooleanVar()
        tk.Checkbutton(
            sec2,
            text="Send JSON scan events to server endpoint",
            variable=self.handoff_var,
            bg=COLORS["least_bg"],
            fg=COLORS["ink"],
            selectcolor=COLORS["main_bg"],
            activebackground=COLORS["least_bg"],
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(2, 6))

        ep_row = tk.Frame(sec2, bg=COLORS["least_bg"])
        ep_row.pack(fill="x")
        tk.Label(ep_row, text="Server URL", bg=COLORS["least_bg"], fg=COLORS["ink"], font=("Segoe UI", 9)).pack(side="left", padx=(0, 8))
        self.endpoint_entry = tk.Entry(
            ep_row,
            bg=COLORS["main_bg"],
            fg=COLORS["ink"],
            insertbackground=COLORS["ink"],
            relief="flat",
            font=("Consolas", 9),
        )
        self.endpoint_entry.pack(side="left", fill="x", expand=True, ipady=4)

        btns = tk.Frame(page, bg=COLORS["main_bg"])
        btns.pack(fill="x")
        tk.Button(
            btns,
            text="Save Settings",
            bg=COLORS["accent"],
            fg=COLORS["accent_fg"],
            relief="flat",
            padx=14,
            pady=6,
            font=("Segoe UI Semibold", 9),
            cursor="hand2",
            command=self.save_settings,
        ).pack(side="left")
        tk.Button(
            btns,
            text="Reset Defaults",
            bg=COLORS["elem_bg"],
            fg=COLORS["ink"],
            relief="flat",
            padx=14,
            pady=6,
            font=("Segoe UI Semibold", 9),
            cursor="hand2",
            command=self.reset_settings,
        ).pack(side="left", padx=(8, 0))

    def _build_credits_page(self) -> None:
        page = tk.Frame(self.stage, bg=COLORS["main_bg"])
        self.pages["credits"] = page

        tk.Label(page, text=AUTHOR_NAME, bg=COLORS["main_bg"], fg=COLORS["ink"], font=("Segoe UI Bold", 16)).pack(anchor="w")
        tk.Label(page, text="StegoGuard v2.0", bg=COLORS["main_bg"], fg=COLORS["ink"], font=("Segoe UI Semibold", 10)).pack(anchor="w", pady=(2, 14))

        info_block = tk.Frame(page, bg=COLORS["elem_bg"], padx=14, pady=12)
        info_block.pack(fill="x", pady=(0, 12))

        for label_txt, url_val in [
            ("GitHub", GITHUB_URL),
            ("Instagram", INSTAGRAM_URL),
            ("Portfolio", PORTFOLIO_URL),
        ]:
            row = tk.Frame(info_block, bg=COLORS["elem_bg"])
            row.pack(fill="x", pady=3)
            tk.Label(row, text=f"{label_txt}:", width=11, anchor="w", bg=COLORS["elem_bg"], fg=COLORS["ink"], font=("Segoe UI Bold", 9)).pack(side="left")
            tk.Label(row, text=url_val, anchor="w", bg=COLORS["elem_bg"], fg=COLORS["ink"], font=("Consolas", 9)).pack(side="left")

        btn_row = tk.Frame(page, bg=COLORS["main_bg"])
        btn_row.pack(fill="x")
        for label_txt, target_url in [
            ("GitHub", GITHUB_URL),
            ("Instagram", INSTAGRAM_URL),
            ("Portfolio", PORTFOLIO_URL),
        ]:
            tk.Button(
                btn_row,
                text=label_txt,
                bg=COLORS["accent"],
                fg=COLORS["accent_fg"],
                relief="flat",
                padx=14,
                pady=6,
                font=("Segoe UI Semibold", 9),
                cursor="hand2",
                command=lambda u=target_url: webbrowser.open(u),
            ).pack(side="left", padx=(0, 8))

    def show_page(self, key: str) -> None:
        self.active_page = key
        for k, frame in self.pages.items():
            if k == key:
                frame.pack(fill="both", expand=True)
            else:
                frame.pack_forget()
        for k, btn in self.nav_buttons.items():
            if k == key:
                btn.configure(bg=COLORS["main_bg"], fg=COLORS["ink"])
            else:
                btn.configure(bg=COLORS["least_bg"], fg=COLORS["ink"])

    def refresh_all(self) -> None:
        cfg = load_config(self.base_dir)
        paused = bool(cfg.get("paused", False))
        self.status_lbl.configure(
            text="PAUSED" if paused else "ACTIVE",
            fg=COLORS["flagged"] if paused else COLORS["clean"],
        )
        self.pause_btn.configure(text="Resume" if paused else "Pause")

        mode_key = cfg.get("mode", "normal")
        interval_key = cfg.get("refresh_interval", "manual")
        log_mode_key = cfg.get("log_refresh_mode", "manual")
        custom_sec = cfg.get("log_custom_seconds", 15.0)
        log_txt = f"{custom_sec:g}s" if log_mode_key == "custom" else LOG_REFRESH_LABELS.get(log_mode_key, "Manual")

        self.summary_lbl.configure(
            text=f"{MODE_LABELS.get(mode_key, mode_key)}  |  Sweep: {INTERVAL_LABELS.get(interval_key, interval_key)}  |  Log: {log_txt}"
        )

        self.mode_var.set(MODE_LABELS.get(mode_key, MODE_LABELS["normal"]))
        self.interval_var.set(INTERVAL_LABELS.get(interval_key, INTERVAL_LABELS["manual"]))
        self.log_refresh_var.set(LOG_REFRESH_LABELS.get(log_mode_key, LOG_REFRESH_LABELS["manual"]))

        self.custom_sec_entry.delete(0, tk.END)
        self.custom_sec_entry.insert(0, f"{custom_sec:g}")

        self.startup_var.set(bool(cfg.get("startup_enabled", False)))
        self.handoff_var.set(bool(cfg.get("server_handoff_enabled", False)))

        self.endpoint_entry.delete(0, tk.END)
        self.endpoint_entry.insert(0, str(cfg.get("server_endpoint", "")))

        self.folder_list.delete(0, tk.END)
        for folder in cfg.get("watched_folders", []):
            self.folder_list.insert(tk.END, folder)

        self.refresh_logs()
        self._reschedule_log_timer()
        if self.on_state_change:
            self.on_state_change(cfg)

    def refresh_logs(self) -> None:
        cfg = load_config(self.base_dir)
        entries = read_recent_logs(Path(cfg["log_file"]), limit=35)
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", tk.END)
        if not entries:
            self.log_box.insert(tk.END, "No activity yet.\n", "sub_txt")
        else:
            for item in entries:
                ts = item.get("ts", "").replace("T", " ")
                src = Path(item.get("source_file", item.get("file", ""))).name
                flagged = bool(item.get("flagged", False))
                summary = describe_finding(item)
                ms = item.get("elapsed_ms", "")
                self.log_box.insert(tk.END, f"{src} — ", "flag_txt" if flagged else "clean_txt")
                self.log_box.insert(tk.END, f"{summary}\n", "flag_txt" if flagged else "clean_txt")
                self.log_box.insert(tk.END, f"{ts}  ({ms} ms)\n\n", "sub_txt")
        self.log_box.configure(state="disabled")

    def _get_log_delay_ms(self) -> int | None:
        cfg = load_config(self.base_dir)
        mode = cfg.get("log_refresh_mode", "manual")
        if mode == "10s":
            return 10000
        if mode == "60s":
            return 60000
        if mode == "custom":
            try:
                sec = max(1.0, float(cfg.get("log_custom_seconds", 15.0)))
                return int(sec * 1000)
            except Exception:
                return 15000
        return None

    def _reschedule_log_timer(self) -> None:
        if self._log_timer is not None:
            try:
                self.root.after_cancel(self._log_timer)
            except Exception:
                pass
            self._log_timer = None
        delay = self._get_log_delay_ms()
        if delay is not None:
            self._log_timer = self.root.after(delay, self._on_log_tick)

    def _on_log_tick(self) -> None:
        if self.active_page == "logs":
            self.refresh_logs()
        self._reschedule_log_timer()

    def manual_refresh(self) -> None:
        threading.Thread(target=self._sweep_worker, daemon=True).start()

    def _sweep_worker(self) -> None:
        sweep_watched_folders(self.base_dir)
        self.root.after(0, self.refresh_all)

    def toggle_pause(self) -> None:
        cfg = load_config(self.base_dir)
        cfg["paused"] = not bool(cfg.get("paused", False))
        save_config(cfg, self.base_dir)
        self.refresh_all()

    def add_folder_dialog(self) -> None:
        selected = filedialog.askdirectory(title="Select Folder to Watch")
        if not selected:
            return
        try:
            add_watched_folder(selected, self.base_dir)
            self.refresh_all()
        except Exception as exc:
            messagebox.showerror("StegoGuard", str(exc))

    def remove_selected_folder(self) -> None:
        sel = self.folder_list.curselection()
        if not sel:
            return
        folder = self.folder_list.get(sel[0])
        remove_watched_folder(folder, self.base_dir)
        self.refresh_all()

    def save_settings(self) -> None:
        cfg = load_config(self.base_dir)
        cfg["mode"] = LABEL_TO_MODE.get(self.mode_var.get(), "normal")
        cfg["refresh_interval"] = LABEL_TO_INTERVAL.get(self.interval_var.get(), "manual")
        cfg["log_refresh_mode"] = LABEL_TO_LOG_REFRESH.get(self.log_refresh_var.get(), "manual")
        raw_sec = self.custom_sec_entry.get().strip()
        try:
            sec_val = float(raw_sec)
            if sec_val < 1.0:
                raise ValueError
            cfg["log_custom_seconds"] = sec_val
        except ValueError:
            messagebox.showerror("StegoGuard", "Enter a custom refresh value in seconds (1 or higher).")
            return
        startup_val = bool(self.startup_var.get())
        set_windows_startup(startup_val, Path(__file__).resolve())
        cfg["startup_enabled"] = startup_val
        cfg["server_handoff_enabled"] = bool(self.handoff_var.get())
        cfg["server_endpoint"] = self.endpoint_entry.get().strip()
        save_config(cfg, self.base_dir)
        self.refresh_all()

    def reset_settings(self) -> None:
        cfg = load_config(self.base_dir)
        defaults = default_config(self.base_dir)
        for k in (
            "mode",
            "refresh_interval",
            "log_refresh_mode",
            "log_custom_seconds",
            "startup_enabled",
            "server_handoff_enabled",
            "server_endpoint",
        ):
            cfg[k] = defaults[k]
        save_config(cfg, self.base_dir)
        self.refresh_all()

    def run(self) -> None:
        self.root.mainloop()


def run_tray(base_dir: Path | None = None) -> None:
    root_dir = base_dir or default_base_dir()
    cfg = load_config(root_dir)
    save_config(cfg, root_dir)

    watcher_thread = threading.Thread(target=run_watcher, args=(root_dir,), daemon=True)
    watcher_thread.start()

    window_holder: dict[str, StegoGuardWindow | None] = {"win": None}
    icon_holder: dict[str, pystray.Icon | None] = {"icon": None}

    def sync_icon(current_cfg: dict) -> None:
        ic = icon_holder.get("icon")
        if ic is not None:
            paused = bool(current_cfg.get("paused", False))
            ic.icon = make_tray_icon_image(paused=paused)
            ic.title = "StegoGuard v2.0 (Paused)" if paused else "StegoGuard v2.0 (Running)"

    def open_window(_icon=None, _item=None) -> None:
        existing = window_holder["win"]
        if existing is not None:
            try:
                existing.root.after(0, existing.reveal_window)
                return
            except Exception:
                window_holder["win"] = None

        def _launch() -> None:
            win = StegoGuardWindow(base_dir=root_dir, on_state_change=sync_icon, hide_to_tray=True)
            window_holder["win"] = win
            try:
                win.run()
            finally:
                window_holder["win"] = None

        threading.Thread(target=_launch, daemon=True).start()

    def refresh_now_tray(_icon=None, _item=None) -> None:
        sweep_watched_folders(root_dir)

    def toggle_pause_tray(_icon=None, _item=None) -> None:
        c = load_config(root_dir)
        c["paused"] = not bool(c.get("paused", False))
        save_config(c, root_dir)
        sync_icon(c)

    def add_folder_tray(_icon=None, _item=None) -> None:
        temp_root = tk.Tk()
        temp_root.withdraw()
        selected = filedialog.askdirectory(title="Select Folder to Watch")
        temp_root.destroy()
        if selected:
            add_watched_folder(selected, root_dir)

    def quit_tray(icon: pystray.Icon, _item=None) -> None:
        win = window_holder.get("win")
        if win is not None:
            try:
                win.root.after(0, win.root.destroy)
            except Exception:
                pass
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem("Open StegoGuard", open_window, default=True),
        pystray.MenuItem("Refresh Now", refresh_now_tray),
        pystray.MenuItem("Add Watch Folder", add_folder_tray),
        pystray.MenuItem(
            lambda _item: "Resume Watching" if load_config(root_dir).get("paused") else "Pause Watching",
            toggle_pause_tray,
        ),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit", quit_tray),
    )

    icon = pystray.Icon(
        "StegoGuard",
        make_tray_icon_image(paused=bool(cfg.get("paused", False))),
        "StegoGuard v2.0",
        menu,
    )
    icon_holder["icon"] = icon
    icon.run()


def main() -> None:
    parser = argparse.ArgumentParser(prog="main.py")
    parser.add_argument("--tray", action="store_true")
    parser.add_argument("--install-gui", action="store_true")
    parser.add_argument("--window", action="store_true")
    args = parser.parse_args()

    if args.install_gui:
        from installer_gui import InstallerWindow
        win = InstallerWindow()
        win.run()
        return

    if args.window:
        win = StegoGuardWindow(hide_to_tray=False)
        win.run()
        return

    run_tray()


if __name__ == "__main__":
    main()