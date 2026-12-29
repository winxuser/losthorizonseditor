"""Application preferences, Tk styling, and shared window handling."""

import json
import os
import sys
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk


BG = "#202631"


PANEL = "#2d3543"


INK = "#e6eaf0"


ACCENT = "#55c7ad"


# Application preferences are separate from the disassembly.
def settings_path():
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData/Roaming")
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "lost-horizons-studio" / "settings.json"


def load_settings(path=None):
    path = path or settings_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {**data, "theme": data.get("theme") if data.get("theme") in ("light", "dark") else "dark"}
    except (OSError, ValueError):
        pass
    return {"theme": "dark"}


def save_settings(data, path=None):
    path = path or settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + "." + str(time.time_ns()) + ".tmp")
    try:
        tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


THEMES = {
    "dark": ("#202631", "#2d3543", "#e6eaf0", "#55c7ad", "#435065", "#303b4a", "#9aa8ba"),
    "light": ("#f5f6f8", "#e5e8ed", "#202631", "#16786a", "#c0d4e8", "#ffffff", "#697586"),
}


preferences = {"theme": "dark"}


def apply_theme(root, theme):
    global BG, PANEL, INK, ACCENT
    old_panel = PANEL
    BG, PANEL, INK, ACCENT, selection, field, muted = THEMES[theme]
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", background=PANEL, foreground=INK, fieldbackground=field,
                    selectbackground=selection, selectforeground=INK,
                    bordercolor=muted, lightcolor=PANEL, darkcolor=PANEL,
                    troughcolor=BG, insertcolor=INK)
    style.configure("TButton", padding=5)
    style.map("TButton", background=[("active", selection)],
              foreground=[("disabled", muted), ("!disabled", INK)])
    for name in ("TCombobox", "TEntry", "TSpinbox"):
        style.configure(name, foreground=INK, fieldbackground=field, arrowcolor=INK)
        style.map(name, foreground=[("disabled", muted), ("readonly", INK), ("!disabled", INK)],
                  fieldbackground=[("disabled", PANEL), ("readonly", field), ("!disabled", field)])
    for name in ("TCheckbutton", "TRadiobutton"):
        style.map(name, background=[("active", PANEL)], foreground=[("disabled", muted)])
    style.configure("Treeview", background=field, fieldbackground=field, foreground=INK)
    style.map("Treeview", background=[("selected", selection)], foreground=[("selected", INK)])
    style.configure("Treeview.Heading", background=PANEL, foreground=INK)
    style.map("Treeview.Heading", background=[("active", selection)])
    for klass, options in {
        "Toplevel": {"background": BG},
        "Frame": {"background": PANEL},
        "Canvas": {"background": BG},
        "Listbox": {"background": field, "foreground": INK, "selectBackground": selection, "selectForeground": INK},
        "Text": {"background": field, "foreground": INK, "insertBackground": INK, "selectBackground": selection, "selectForeground": INK},
        "Entry": {"background": field, "foreground": INK, "insertBackground": INK},
        "Label": {"background": PANEL, "foreground": INK},
        "Button": {"background": PANEL, "foreground": INK, "activeBackground": selection, "activeForeground": INK},
        "Menu": {"background": PANEL, "foreground": INK, "activeBackground": selection, "activeForeground": INK},
    }.items():
        for key, value in options.items():
            root.option_add("*" + klass + "." + key, value)
    for key, val in (("foreground", INK), ("background", field),
                     ("selectForeground", INK), ("selectBackground", selection)):
        root.option_add("*TCombobox*Listbox." + key, val)

    def update(widget):
        klass = widget.winfo_class()
        if isinstance(widget, (tk.Tk, tk.Toplevel)):
            widget.configure(background=BG)
        elif klass == "Canvas":
            if widget.cget("background") == old_panel:
                widget.configure(background=PANEL)
            else:
                widget.configure(background=BG)
            for item in widget.find_withtag("theme_text"):
                widget.itemconfigure(item, fill=INK)
            for item in widget.find_withtag("theme_accent"):
                widget.itemconfigure(item, outline=ACCENT)
        elif klass in ("Listbox", "Text", "Entry"):
            opts = dict(background=field, foreground=INK, selectbackground=selection, selectforeground=INK)
            if klass != "Listbox":
                opts["insertbackground"] = INK
            widget.configure(**opts)
        elif klass in ("Frame", "Label", "Menu"):
            widget.configure(background=PANEL)
            if klass != "Frame":
                widget.configure(foreground=INK)
            if klass == "Menu":
                widget.configure(activebackground=selection, activeforeground=INK)
        elif klass == "Button" and widget.cget("image"):
            # Image buttons use the UI theme; colour swatch buttons retain their RGB.
            widget.configure(background=PANEL, foreground=INK, activebackground=selection, activeforeground=INK)
        for child in widget.winfo_children():
            update(child)
    update(root)


def settings_dialog(parent):
    root = parent._root()
    previous = parent.grab_current()
    win = tk.Toplevel(parent)
    win.title("Settings")
    win.transient(parent)
    win.resizable(False, False)
    panel = ttk.Frame(win, padding=20)
    panel.pack(fill="both", expand=True)
    ttk.Label(panel, text="Appearance", font=("TkDefaultFont", 14, "bold")).pack(anchor="w", pady=(0, 8))
    choice = tk.StringVar(win, value=preferences["theme"])

    def change():
        updated = dict(preferences, theme=choice.get())
        try:
            save_settings(updated)
        except OSError as exc:
            choice.set(preferences["theme"])
            messagebox.showerror("Settings", str(exc), parent=win)
            return
        preferences.update(updated)
        apply_theme(root, choice.get())

    for label, value in (("Light mode", "light"), ("Dark mode", "dark")):
        ttk.Radiobutton(panel, text=label, value=value, variable=choice, command=change).pack(anchor="w", pady=4)
    ttk.Label(panel, text="Applies to all editors. Game graphics and palettes are unchanged.").pack(pady=8)
    ttk.Button(panel, text="Done", command=win.destroy).pack(anchor="e")
    modal_grab(win)
    parent.wait_window(win)
    if previous is not None and previous.winfo_exists():
        previous.grab_set()


def settings_menu(window, root=None):
    menu = tk.Menu(window, tearoff=False)
    menu.add_command(label="Settings", command=lambda: settings_dialog(window))
    if root is not None:
        from .capacity_dialog import open_capacity
        menu.add_command(label="Engine Capacity", command=lambda: open_capacity(window, root() if callable(root) else root))
    window.configure(menu=menu)
    window.bind("<Control-comma>", lambda _: settings_dialog(window))


def modal_grab(win):
    # X11/Wayland may not map a newly created Toplevel immediately.
    try:
        win.update_idletasks()
        if not win.winfo_viewable():
            win.wait_visibility()
        if win.winfo_exists() and win.winfo_viewable():
            win.grab_set()
    except tk.TclError:
        # The window may have been closed while waiting for visibility.
        if win.winfo_exists():
            raise


class WrappingToolbar(ttk.Frame):
    """Keep toolbar controls visible when the window is narrower than one row."""

    def __init__(self, parent):
        super().__init__(parent)
        self._row_height = 0
        self.bind("<Configure>", self.reflow, add="+")
        self.bind("<<ThemeChanged>>", self.reflow, add="+")
        self.after_idle(self.reflow)

    def reflow(self, event=None):
        available = self.winfo_width()
        if available <= 1:
            return
        gap = 6
        x = y = gap
        height = 0
        for widget in self.winfo_children():
            width, required_height = widget.winfo_reqwidth(), widget.winfo_reqheight()
            if x > gap and x + width + gap > available:
                x = gap
                y += height + gap
                height = 0
            widget.place(x=x, y=y, width=max(1, min(width, available - 2 * gap)))
            x += width + gap
            height = max(height, required_height)
        required = y + height + gap
        if required != self._row_height:
            self._row_height = required
            self.configure(height=required)
