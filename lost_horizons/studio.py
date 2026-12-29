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
from .workspace import editor_entries, validate_source_folder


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

    for entry in editor_entries(root, profile):
        ttk.Button(win, text=entry.label, command=lambda key=entry.key: select(key)).pack(
            fill="x", padx=24, pady=5)
    ttk.Button(win, text="Back to game selection", command=lambda: select("project")).pack(
        fill="x", padx=24, pady=5)
    ttk.Button(win, text="Settings", command=lambda: settings_dialog(win)).pack(pady=5)
    ttk.Button(win, text="Exit", command=win.destroy).pack(pady=12)
    modal_grab(win)
    w.wait_window(win)
    return result[0] if result else None


def run_editor(w, root, profile, selected):
    """Open one existing editor and wait for its window to close."""
    window = tk.Toplevel(w)
    w.withdraw()
    try:
        game = get_game(profile)
        custom = getattr(game, "open_project_editor", None)
        extra_names = {key for key, _ in getattr(game, "EXTRA_EDITORS", ())}
        editor = (custom(selected, window, root)
                  if custom and selected in ({"map", "tileset", "sprites", "palette", "town"} | extra_names)
                  else None)
        if editor is None:
            if selected == "map":
                window.withdraw()
                editor = App(window, root)
                map_editor = editor.map_editor(standalone=True)
                if map_editor:
                    w.wait_window(map_editor.win)
                if window.winfo_exists():
                    window.destroy()
            elif selected == "tileset":
                editor = TilesetEditor(window, root)
            elif selected == "palette":
                editor = PaletteEditor(window, root)
            elif selected == "town":
                editor = TownMapEditor(window, root)
            elif selected == "capacity":
                from .capacity_dialog import CapacityWindow
                editor = CapacityWindow(window, root)
            elif selected == "encounters":
                from .encounters import EncounterEditor
                editor = EncounterEditor(window, root)
            elif selected == "sprites":
                editor = SpriteEditor(window, root)
            else:
                raise ValueError("This editor is unavailable for the selected game.")
        if window.winfo_exists():
            w.wait_window(window)
        return Path(editor.root)
    except (OSError, ValueError, KeyError) as exc:
        messagebox.showerror("Open editor", str(exc), parent=w)
        return root
    finally:
        if window.winfo_exists():
            window.destroy()


def launch_single_editor(root, profile, selected, theme=None):
    """Separate-process bridge used by the Qt workspace during migration."""
    root = Path(root).resolve()
    validate_source_folder(root, profile)
    if selected not in {entry.key for entry in editor_entries(root, profile)}:
        raise ValueError("This editor is unavailable for the selected game.")
    w = tk.Tk()
    w.withdraw()
    preferences.update(load_settings())
    if theme in ("light", "dark"):
        preferences["theme"] = theme
    apply_theme(w, preferences["theme"])
    try:
        run_editor(w, root, profile, selected)
    finally:
        w.destroy()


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
        root = run_editor(w, root, profile, selected)
        choice = (root, detect_profile(root))
        w.deiconify()
    w.destroy()
