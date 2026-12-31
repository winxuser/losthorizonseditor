"""Choose and preview one front and one back picture without changing the ROM options."""

import tkinter as tk
from tkinter import messagebox, ttk

from ...graphics import read_sprite
from ...map_palettes import DMG
from ...theme import modal_grab
from .artwork import POSES, artwork_catalog, artwork_palette


def show_artwork_picker(editor):
    root = editor.root
    try:
        catalog = artwork_catalog(root, editor.paths)
    except (OSError, ValueError) as exc:
        messagebox.showerror("Pokémon artwork", str(exc), parent=editor.w)
        return
    if not catalog:
        messagebox.showinfo("Pokémon artwork", "No recognised Pokémon pictures found.", parent=editor.w)
        return

    win = tk.Toplevel(editor.w)
    win.title("Choose Pokémon artwork")
    win.transient(editor.w)
    win.minsize(640, 410)
    frame = ttk.Frame(win, padding=12)
    frame.pack(fill="both", expand=True)
    frame.columnconfigure(0, weight=1, uniform="pose")
    frame.columnconfigure(1, weight=1, uniform="pose")
    selected = next((name for name, poses in catalog.items()
                     if any(editor.path in choices.values() for choices in poses.values())), next(iter(catalog)))
    species = tk.StringVar(win, value=selected)
    active_palette = editor.palette.get()
    shiny = tk.BooleanVar(win, value=active_palette == "Native SGB shiny" or active_palette.endswith("(shiny)"))
    remembered = {}
    widgets = {}
    ttk.Label(frame, text="Pokémon").grid(row=0, column=0, sticky="w")
    pokemon = ttk.Combobox(frame, textvariable=species, values=list(catalog), state="readonly")
    pokemon.grid(row=1, column=0, sticky="ew", padx=(0, 8), pady=(2, 8))
    ttk.Checkbutton(frame, text="Shiny preview", variable=shiny,
                    command=lambda: refresh_previews()).grid(row=1, column=1, sticky="w")

    def edit(pose):
        path = catalog[species.get()][pose].get(widgets[pose]["choice"].get())
        if path is None:
            return
        # Close before the existing unsaved-change prompt, so it stays accessible.
        use_shiny = shiny.get()
        win.destroy()
        editor.focus_artwork(path, shiny=use_shiny)

    def refresh_previews():
        for pose, controls in widgets.items():
            path = catalog[species.get()][pose].get(controls["choice"].get())
            preview = controls["preview"]
            preview.image = None
            preview.configure(image="", text="")
            controls["path"].configure(text=str(path.relative_to(root)) if path else "")
            controls["edit"].configure(state="disabled")
            if path is None:
                preview.configure(text="No source artwork available")
                controls["palette"].configure(text="")
                continue
            try:
                width, height, pixels = ((editor.width, editor.height, editor.pixels)
                                         if path == editor.path else read_sprite(path.read_bytes()))
            except (OSError, ValueError) as exc:
                preview.configure(text=str(exc))
                controls["palette"].configure(text="")
                continue
            try:
                palette, colors = artwork_palette(root, path, shiny.get(), editor.native_rgb)
            except (OSError, ValueError, KeyError) as exc:
                palette, colors = f"Palette unavailable: {exc}", DMG
            preview.image = editor.preview_image(width, height, pixels, colors,
                                                 max(1, min(4, 224 // max(width, height))))
            preview.configure(image=preview.image)
            controls["palette"].configure(text=palette)
            controls["edit"].configure(state="normal")

    def update_choices():
        for pose, controls in widgets.items():
            choices = catalog[species.get()][pose]
            combo = controls["combo"]
            preferred = remembered.get(pose, controls["choice"].get())
            selected_choice = next((label for label, path in choices.items() if path == editor.path), None)
            combo.configure(values=list(choices), state="readonly" if choices else "disabled")
            controls["choice"].set(preferred if preferred in choices else
                                   selected_choice or next(iter(choices), ""))
        refresh_previews()

    def change_set(pose):
        remembered[pose] = widgets[pose]["choice"].get()
        refresh_previews()

    for column, pose in enumerate(POSES):
        panel = ttk.LabelFrame(frame, text=f"{pose} sprite", padding=8)
        panel.grid(row=2, column=column, sticky="nsew", padx=4)
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(2, weight=1)
        choice = tk.StringVar(win)
        combo = ttk.Combobox(panel, textvariable=choice, state="readonly")
        combo.grid(row=0, column=0, sticky="ew")
        combo.bind("<<ComboboxSelected>>", lambda _, pose=pose: change_set(pose))
        path_label = ttk.Label(panel, wraplength=290)
        path_label.grid(row=1, column=0, sticky="ew", pady=4)
        preview = ttk.Label(panel, anchor="center", justify="center", wraplength=290)
        preview.grid(row=2, column=0, sticky="nsew", pady=8)
        palette_label = ttk.Label(panel, wraplength=290)
        palette_label.grid(row=3, column=0, sticky="ew", pady=4)
        button = ttk.Button(panel, text=f"Edit {pose.lower()} sprite", command=lambda pose=pose: edit(pose))
        button.grid(row=4, column=0, sticky="ew")
        widgets[pose] = {"choice": choice, "combo": combo, "preview": preview,
                         "path": path_label, "palette": palette_label, "edit": button}

    frame.rowconfigure(2, weight=1)
    ttk.Label(frame, text="Select artwork independently. Editing opens the exact PNG; game options are unchanged.",
              wraplength=600).grid(row=3, column=0, columnspan=2, sticky="w", pady=8)
    ttk.Button(frame, text="Close", command=win.destroy).grid(row=4, column=1, sticky="e")
    pokemon.bind("<<ComboboxSelected>>", lambda _: update_choices())
    update_choices()
    modal_grab(win)
