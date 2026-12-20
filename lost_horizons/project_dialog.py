"""Game and source-folder selection."""

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .profiles import PROFILES, detect_profile, get_game, installed_adapters
from .theme import modal_grab, settings_dialog


# Remember the last valid folder for each game during this session.
project_folders = {}


def validate_source_folder(folder, profile):
    if not folder.is_dir():
        raise ValueError("Select an existing disassembly folder.")
    validate = getattr(get_game(profile), "validate_folder", None)
    if validate:
        detected = detect_profile(folder)
        if detected != profile:
            raise ValueError(f"Choose the source folder for {PROFILES[profile]}.")
        validate(folder)
        return
    required = ("constants/map_constants.asm", "gfx/blocksets", "gfx/tilesets",
                "data/maps/headers", "maps")
    missing = [name for name in required if not (folder / name).exists()]
    if missing or not any((folder / "gfx/blocksets").glob("*.bst")):
        raise ValueError("Select the root of a source disassembly, not a ROM file or subfolder.\n"
                         + ("Missing: " + ", ".join(missing) if missing else "No blocksets found."))
    detected = detect_profile(folder)
    if detected != profile:
        raise ValueError(f"Selected game: {PROFILES[profile]}\n"
                         f"Detected project: {PROFILES[detected]}\n"
                         "Choose the correct folder or go back and change the game.")


def project_dialog(parent, root):
    installed_adapters()
    win = tk.Toplevel(parent)
    win.title("Choose game")
    win.transient(parent)
    win.resizable(False, False)
    panel = ttk.Frame(win, padding=24)
    panel.pack(fill="both", expand=True)
    result = []
    path = tk.StringVar()
    selected = None

    def clear():
        for widget in panel.winfo_children():
            widget.destroy()

    def heading(title, subtitle):
        ttk.Label(panel, text=title, font=("TkDefaultFont", 16, "bold")).pack(pady=(0, 6))
        ttk.Label(panel, text=subtitle).pack(pady=(0, 16))

    def choose_game():
        clear()
        win.title("Choose game")
        heading("Choose your game", "Step 1 of 3 — Select a disassembly format")
        if not PROFILES:
            ttk.Label(panel, text="No game modules are installed.").pack()
        for key, label in PROFILES.items():
            ttk.Button(panel, text=label, width=46,
                       command=lambda key=key: choose_folder(key)).pack(fill="x", pady=4)
        ttk.Button(panel, text="Settings", command=lambda: settings_dialog(win)).pack(fill="x", pady=4)
        ttk.Button(panel, text="Cancel", command=win.destroy).pack(pady=(14, 0))

    def choose_folder(profile):
        nonlocal selected
        selected = profile
        clear()
        win.title("Choose source folder")
        heading(PROFILES[profile], "Step 2 of 3 — Select the source disassembly")
        initial = project_folders.get(profile)
        if initial is None and (root / "constants/map_constants.asm").is_file():
            try:
                detected = detect_profile(root)
            except (OSError, ValueError):
                detected = None
            if detected == profile:
                initial = root
        path.set(str(initial or ""))

        def browse():
            current = Path(path.get()).expanduser() if path.get() else root
            if not current.is_dir():
                current = Path.home()
            folder = filedialog.askdirectory(parent=win, initialdir=str(current), mustexist=True)
            if folder:
                path.set(folder)

        row = ttk.Frame(panel)
        row.pack(fill="x", pady=(0, 8))
        entry = ttk.Entry(row, textvariable=path, width=48)
        entry.pack(side="left", expand=True, fill="x")
        ttk.Button(row, text="Browse…", command=browse).pack(side="left", padx=(6, 0))
        ttk.Label(panel, text="Choose the folder containing constants, gfx, data and maps.").pack()
        buttons = ttk.Frame(panel)
        buttons.pack(fill="x", pady=(16, 0))
        ttk.Button(buttons, text="Back", command=choose_game).pack(side="left")
        ttk.Button(buttons, text="Open project", command=accept).pack(side="right")
        entry.bind("<Return>", lambda event: accept())

    def accept():
        try:
            if not path.get().strip():
                raise ValueError("Choose a source disassembly folder first.")
            folder = Path(path.get()).expanduser().resolve()
            validate_source_folder(folder, selected)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Project", str(exc), parent=win)
            return
        project_folders[selected] = folder
        result.append((folder, selected))
        win.destroy()

    choose_game()
    modal_grab(win)
    parent.wait_window(win)
    return result[0] if result else None
