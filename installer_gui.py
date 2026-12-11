import argparse
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox

from guard import (
    default_base_dir,
    default_config,
    load_config,
    save_config,
    set_windows_startup,
)

COLORS = {
    "main_bg": "#EBE2CC",
    "elem_bg": "#DED6C1",
    "least_bg": "#B7B09E",
    "ink": "#000000",
    "accent": "#2C2923",
    "accent_fg": "#EBE2CC",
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


class InstallerWindow:
    def __init__(self, base_dir: Path | None = None, on_installed=None) -> None:
        self.base_dir = base_dir or default_base_dir()
        self.on_installed = on_installed
        self.root = tk.Tk()
        self.root.title("StegoGuard v2.0 — Setup")
        self.root.geometry("760x580")
        self.root.minsize(680, 520)
        self.root.configure(bg=COLORS["main_bg"])

        self._build_ui()
        self._load_initial_values()

    def _build_ui(self) -> None:
        header = tk.Frame(self.root, bg=COLORS["elem_bg"], padx=18, pady=12)
        header.pack(fill="x")
        tk.Label(
            header,
            text="StegoGuard v2.0 Installer",
            bg=COLORS["elem_bg"],
            fg=COLORS["ink"],
            font=("Segoe UI Bold", 13),
        ).pack(anchor="w")
        tk.Label(
            header,
            text="Select folders to watch before setup and choose your default preferences.",
            bg=COLORS["elem_bg"],
            fg=COLORS["ink"],
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(2, 0))

        body = tk.Frame(self.root, bg=COLORS["main_bg"], padx=18, pady=14)
        body.pack(fill="both", expand=True)

        folders_box = tk.Frame(body, bg=COLORS["elem_bg"], padx=14, pady=12)
        folders_box.pack(fill="x", pady=(0, 12))

        tk.Label(
            folders_box,
            text="Pre-Selected Watch Folders",
            bg=COLORS["elem_bg"],
            fg=COLORS["ink"],
            font=("Segoe UI Bold", 10),
        ).pack(anchor="w")

        self.folder_list = tk.Listbox(
            folders_box,
            height=5,
            bg=COLORS["main_bg"],
            fg=COLORS["ink"],
            selectbackground=COLORS["accent"],
            selectforeground=COLORS["accent_fg"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=COLORS["least_bg"],
            font=("Consolas", 9),
            activestyle="none",
        )
        self.folder_list.pack(fill="x", pady=(8, 8))

        f_btns = tk.Frame(folders_box, bg=COLORS["elem_bg"])
        f_btns.pack(fill="x")
        tk.Button(
            f_btns,
            text="Add Folder",
            bg=COLORS["accent"],
            fg=COLORS["accent_fg"],
            relief="flat",
            padx=12,
            pady=5,
            font=("Segoe UI Semibold", 9),
            cursor="hand2",
            command=self.add_folder,
        ).pack(side="left")
        tk.Button(
            f_btns,
            text="Remove Selected",
            bg=COLORS["least_bg"],
            fg=COLORS["ink"],
            relief="flat",
            padx=12,
            pady=5,
            font=("Segoe UI Semibold", 9),
            cursor="hand2",
            command=self.remove_folder,
        ).pack(side="left", padx=(8, 0))

        prefs_box = tk.Frame(body, bg=COLORS["elem_bg"], padx=14, pady=12)
        prefs_box.pack(fill="x", pady=(0, 12))

        tk.Label(
            prefs_box,
            text="Scan & Refresh Preferences",
            bg=COLORS["elem_bg"],
            fg=COLORS["ink"],
            font=("Segoe UI Bold", 10),
        ).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 6))

        tk.Label(prefs_box, text="Mode", bg=COLORS["elem_bg"], fg=COLORS["ink"], font=("Segoe UI", 9)).grid(row=1, column=0, sticky="w", padx=(0, 12), pady=4)
        self.mode_var = tk.StringVar()
        m_menu = tk.OptionMenu(prefs_box, self.mode_var, *MODE_LABELS.values())
        m_menu.configure(bg=COLORS["least_bg"], fg=COLORS["ink"], activebackground=COLORS["main_bg"], relief="flat", font=("Segoe UI", 9))
        m_menu["menu"].configure(bg=COLORS["elem_bg"], fg=COLORS["ink"], activebackground=COLORS["least_bg"])
        m_menu.grid(row=1, column=1, sticky="w", pady=4)

        tk.Label(prefs_box, text="24/7 Sweep", bg=COLORS["elem_bg"], fg=COLORS["ink"], font=("Segoe UI", 9)).grid(row=2, column=0, sticky="w", padx=(0, 12), pady=4)
        self.interval_var = tk.StringVar()
        i_menu = tk.OptionMenu(prefs_box, self.interval_var, *INTERVAL_LABELS.values())
        i_menu.configure(bg=COLORS["least_bg"], fg=COLORS["ink"], activebackground=COLORS["main_bg"], relief="flat", font=("Segoe UI", 9))
        i_menu["menu"].configure(bg=COLORS["elem_bg"], fg=COLORS["ink"], activebackground=COLORS["least_bg"])
        i_menu.grid(row=2, column=1, sticky="w", pady=4)

        tk.Label(prefs_box, text="Audit Log Refresh", bg=COLORS["elem_bg"], fg=COLORS["ink"], font=("Segoe UI", 9)).grid(row=3, column=0, sticky="w", padx=(0, 12), pady=4)
        self.log_refresh_var = tk.StringVar()
        l_menu = tk.OptionMenu(prefs_box, self.log_refresh_var, *LOG_REFRESH_LABELS.values())
        l_menu.configure(bg=COLORS["least_bg"], fg=COLORS["ink"], activebackground=COLORS["main_bg"], relief="flat", font=("Segoe UI", 9))
        l_menu["menu"].configure(bg=COLORS["elem_bg"], fg=COLORS["ink"], activebackground=COLORS["least_bg"])
        l_menu.grid(row=3, column=1, sticky="w", pady=4)

        c_wrap = tk.Frame(prefs_box, bg=COLORS["elem_bg"])
        c_wrap.grid(row=3, column=2, sticky="w", padx=(12, 0))
        tk.Label(c_wrap, text="Custom (sec)", bg=COLORS["elem_bg"], fg=COLORS["ink"], font=("Segoe UI", 9)).pack(side="left", padx=(0, 6))
        self.custom_sec_entry = tk.Entry(
            c_wrap,
            width=8,
            bg=COLORS["main_bg"],
            fg=COLORS["ink"],
            insertbackground=COLORS["ink"],
            relief="flat",
            font=("Consolas", 9),
        )
        self.custom_sec_entry.pack(side="left", ipady=3)

        sys_box = tk.Frame(body, bg=COLORS["least_bg"], padx=14, pady=12)
        sys_box.pack(fill="x", pady=(0, 14))

        tk.Label(
            sys_box,
            text="System & Server Options",
            bg=COLORS["least_bg"],
            fg=COLORS["ink"],
            font=("Segoe UI Bold", 10),
        ).pack(anchor="w", pady=(0, 4))

        self.startup_var = tk.BooleanVar()
        tk.Checkbutton(
            sys_box,
            text="Start StegoGuard automatically at Windows sign-in",
            variable=self.startup_var,
            bg=COLORS["least_bg"],
            fg=COLORS["ink"],
            selectcolor=COLORS["main_bg"],
            activebackground=COLORS["least_bg"],
            font=("Segoe UI", 9),
        ).pack(anchor="w")

        self.handoff_var = tk.BooleanVar()
        tk.Checkbutton(
            sys_box,
            text="Forward scan JSON events to server endpoint",
            variable=self.handoff_var,
            bg=COLORS["least_bg"],
            fg=COLORS["ink"],
            selectcolor=COLORS["main_bg"],
            activebackground=COLORS["least_bg"],
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(2, 6))

        ep_row = tk.Frame(sys_box, bg=COLORS["least_bg"])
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

        footer = tk.Frame(body, bg=COLORS["main_bg"])
        footer.pack(fill="x")

        tk.Button(
            footer,
            text="Install & Apply",
            bg=COLORS["accent"],
            fg=COLORS["accent_fg"],
            relief="flat",
            padx=18,
            pady=8,
            font=("Segoe UI Bold", 9),
            cursor="hand2",
            command=self.install_now,
        ).pack(side="left")

        tk.Button(
            footer,
            text="Cancel",
            bg=COLORS["elem_bg"],
            fg=COLORS["ink"],
            relief="flat",
            padx=14,
            pady=8,
            font=("Segoe UI Semibold", 9),
            cursor="hand2",
            command=self.root.destroy,
        ).pack(side="left", padx=(10, 0))

    def _load_initial_values(self) -> None:
        cfg_path = self.base_dir / "config.json"
        cfg = load_config(self.base_dir) if cfg_path.exists() else default_config(self.base_dir)

        self.folder_list.delete(0, tk.END)
        for folder in cfg.get("watched_folders", []):
            self.folder_list.insert(tk.END, folder)

        self.mode_var.set(MODE_LABELS.get(cfg.get("mode", "normal"), MODE_LABELS["normal"]))
        self.interval_var.set(INTERVAL_LABELS.get(cfg.get("refresh_interval", "manual"), INTERVAL_LABELS["manual"]))
        log_mode = cfg.get("log_refresh_mode", "manual")
        self.log_refresh_var.set(LOG_REFRESH_LABELS.get(log_mode, LOG_REFRESH_LABELS["manual"]))

        custom_sec = float(cfg.get("log_custom_seconds", 15.0))
        self.custom_sec_entry.delete(0, tk.END)
        self.custom_sec_entry.insert(0, f"{custom_sec:g}")

        self.startup_var.set(bool(cfg.get("startup_enabled", False)))
        self.handoff_var.set(bool(cfg.get("server_handoff_enabled", False)))
        self.endpoint_entry.delete(0, tk.END)
        self.endpoint_entry.insert(0, str(cfg.get("server_endpoint", "")))

    def add_folder(self) -> None:
        selected = filedialog.askdirectory(title="Select Folder to Watch")
        if not selected:
            return
        resolved = str(Path(selected).resolve())
        existing = [str(Path(self.folder_list.get(i)).resolve()) for i in range(self.folder_list.size())]
        if resolved not in existing:
            self.folder_list.insert(tk.END, resolved)

    def remove_folder(self) -> None:
        sel = self.folder_list.curselection()
        if sel:
            self.folder_list.delete(sel[0])

    def install_now(self) -> None:
        raw_sec = self.custom_sec_entry.get().strip()
        try:
            sec_val = float(raw_sec)
            if sec_val < 1.0:
                raise ValueError
        except ValueError:
            messagebox.showerror("StegoGuard Setup", "Custom log refresh must be 1 second or higher.")
            return

        folders = []
        for i in range(self.folder_list.size()):
            p = Path(self.folder_list.get(i))
            if p.exists() and p.is_dir():
                res = str(p.resolve())
                if res not in folders:
                    folders.append(res)

        cfg = default_config(self.base_dir)
        cfg["watched_folders"] = folders
        cfg["mode"] = LABEL_TO_MODE.get(self.mode_var.get(), "normal")
        cfg["refresh_interval"] = LABEL_TO_INTERVAL.get(self.interval_var.get(), "manual")
        cfg["log_refresh_mode"] = LABEL_TO_LOG_REFRESH.get(self.log_refresh_var.get(), "manual")
        cfg["log_custom_seconds"] = sec_val
        startup_val = bool(self.startup_var.get())
        cfg["startup_enabled"] = startup_val
        cfg["server_handoff_enabled"] = bool(self.handoff_var.get())
        cfg["server_endpoint"] = self.endpoint_entry.get().strip()

        save_config(cfg, self.base_dir)
        if startup_val:
            entry_script = Path(__file__).resolve().parent / "main.py"
            set_windows_startup(True, entry_script)

        messagebox.showinfo("StegoGuard Setup", f"StegoGuard v2.0 configured at:\n{self.base_dir}")
        if callable(self.on_installed):
            self.on_installed(cfg)
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


def main() -> None:
    parser = argparse.ArgumentParser(prog="installer_gui.py")
    parser.add_argument("--base-dir", default="")
    args = parser.parse_args()
    target_dir = Path(args.base_dir) if args.base_dir else None
    win = InstallerWindow(base_dir=target_dir)
    win.run()


if __name__ == "__main__":
    main()