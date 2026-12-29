"""Toolkit launcher and editor selection."""

import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from .metatile_editor import App, TilesetEditor
from .palette_editor import PaletteEditor
from .profiles import PROFILES, detect_profile, get_game
from .project_dialog import project_dialog
from .sprite_editor import SpriteEditor
from .theme import (
    apply_theme,
    load_settings,
    modal_grab,
    preferences,
    settings_dialog,
    settings_menu,
)
from .town_map import TownMapEditor


def editor_dialog(w, root, profile):
    win = tk.Toplevel(w)
    win.title("Lost Horizons Studio v0.0.29")
    win.transient(w)
    result = []
    ttk.Label(win, text="What would you like to edit?", font=("TkDefaultFont", 16, "bold")).pack(padx=24, pady=14)
    ttk.Label(win, text="Step 3 of 3 — " + PROFILES[profile]).pack()
    ttk.Label(win, text=str(root)).pack(padx=24, pady=6)

    def select(name):
        result.append(name)
        win.destroy()

    game = get_game(profile)
    features = game.FEATURES
    supported = getattr(game, "SUPPORTED_EDITORS", None)
    for name, label, enabled in (
        ("map", "Map Editor", True),
        ("tileset", "Tileset Editor", True),
        ("sprites", "Sprite Editor", True),
        ("palette", "Palette Editor" if features.edit_rgb else "Palette Editor (read-only colours)", True),
        ("town", "Town Map Editor (Nihon)" if features.raw_town_map else "Town Map Editor", True),
        *((name, label, True) for name, label in getattr(game, "EXTRA_EDITORS", ())),
        ("encounters", "Wild Encounters", features.wild_encounters and ((root / "data/wild/grass_water.asm").is_file() or profile == "spaceworld_97")),
        ("capacity", "Engine Capacity", True),
        ("project", "Back to game selection", True)
    ):
        if name == "encounters" and not enabled:
            continue
        if supported is not None and name not in supported and name not in ("project", "capacity"):
            continue
        ttk.Button(win, text=label, command=lambda name=name: select(name),
                   state="normal" if enabled else "disabled").pack(fill="x", padx=24, pady=5)
    ttk.Button(win, text="Settings", command=lambda: settings_dialog(win)).pack(pady=5)
    ttk.Button(win, text="Exit", command=win.destroy).pack(pady=12)
    modal_grab(win)
    w.wait_window(win)
    return result[0] if result else None


def launch_studio():
    w = tk.Tk()
    preferences.update(load_settings())
    apply_theme(w, preferences["theme"])
    settings_menu(w)
    w.title("Lost Horizons Studio")
    w.geometry("420x110")
    ttk.Label(w, text="Lost Horizons Studio v0.0.29", font=("TkDefaultFont", 16, "bold")).pack(pady=20)
    root = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
    choice = project_dialog(w, root)
    while choice:
        root, profile = choice
        selected = editor_dialog(w, root, profile)
        if not selected:
            break
        if selected == "project":
            choice = project_dialog(w, root) or (root, profile)
            continue
        window = tk.Toplevel(w)
        w.withdraw()
        game = get_game(profile)
        custom_editor = getattr(game, "open_project_editor", None)
        extra_names = {name for name, _ in getattr(game, "EXTRA_EDITORS", ())}
        try:
            editor = (custom_editor(selected, window, root)
                      if custom_editor and selected in ({"map", "tileset", "sprites", "palette", "town"} | extra_names)
                      else None)
        except (OSError, ValueError, KeyError) as exc:
            messagebox.showerror("Open editor", str(exc), parent=window)
            window.destroy()
            w.deiconify()
            continue
        if editor is not None:
            w.wait_window(window)
        elif selected == "map":
            window.withdraw()
            editor = App(window, root)
            map_editor = editor.map_editor(standalone=True)
            if map_editor:
                w.wait_window(map_editor.win)
            window.destroy()
        elif selected == "tileset":
            editor = TilesetEditor(window, root)
        elif selected == "palette":
            editor = PaletteEditor(window, root)
        elif selected == "town":
            try:
                editor = TownMapEditor(window, root)
            except (OSError, ValueError) as exc:
                messagebox.showerror("Town Map Editor", str(exc), parent=window)
                window.destroy()
                w.deiconify()
                continue
        elif selected == "capacity":
            from .capacity_dialog import CapacityWindow
            editor = CapacityWindow(window, root)
        elif selected == "encounters":
            from .encounters import EncounterEditor
            try:
                editor = EncounterEditor(window, root)
            except (OSError, ValueError) as exc:
                messagebox.showerror("Wild Encounters", str(exc), parent=window)
                window.destroy()
                w.deiconify()
                continue
        elif selected == "sprites":
            editor = SpriteEditor(window, root)
        else:
            messagebox.showerror("Open editor", "This editor is unavailable for the selected game.", parent=window)
            window.destroy()
            w.deiconify()
            continue
        if window.winfo_exists():
            w.wait_window(window)
        choice = (editor.root, detect_profile(editor.root))
        w.deiconify()
    w.destroy()
