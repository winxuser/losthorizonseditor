"""Sprite editing, assignment controls, and previews."""

import importlib
import tkinter as tk
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox, simpledialog, ttk

from PIL import Image, ImageTk

from . import in_context_preview
from . import theme
from .backup_dialog import clean_backups
from .graphics import flip_sprite, read_sprite, sprite_png, walking_frames
from .map_data import map_catalog
from .map_palettes import DMG, DMG_GREEN
from .map_render import warp_preview
from .palette_data import sgb_palette_entries
from .palette_editor import PaletteEditor
from .retail import trainer_palette_entry
from .profiles import detect_profile, get_game
from .source_io import write_resize
from .sprite_data import (
    SPRITE_CATEGORIES,
    delete_overworld_sprite,
    filter_sprites,
    new_overworld_sprite,
    pokemon_palette_change,
    pokemon_palette_choices,
    pokemon_palette_entry,
    sprite_category,
    sprite_paths,
)
from .sprite_sets import OutdoorSpriteSets
from .theme import modal_grab, settings_menu


class SpriteEditor:
    def __init__(self, w, root):
        self.w = w
        self.root = root
        self.paths = sprite_paths(root)
        self.path = None
        self.raw = None
        self.saved = b""
        self.pixels = bytearray()
        self.width = self.height = 0
        self.undo = []
        self.redo = []
        self.stroke = None
        self.last = None
        self.clipboard = None
        self.preview_window = None
        self.zoom = tk.IntVar(value=8)
        self.grid = tk.BooleanVar(value=True)
        self.tool = tk.StringVar(value="Pencil")
        self.brush = tk.IntVar(value=3)
        self.status = tk.StringVar()
        self.search = tk.StringVar()
        self.category = tk.StringVar(value="All sprites")
        self.show_inactive = tk.BooleanVar(value=False)
        self.sprite_count = tk.StringVar()
        self.assignment = None
        self.assigned = tk.StringVar()
        self.assignment_status = tk.StringVar(value="No in-game assignment available.")
        self.profile = detect_profile(root)
        self.game = get_game(self.profile)
        self.lh_pictures = self.game.lh_picture_index(root) if self.profile == "attributes" else {}
        self.lh_dex = self.game.lh_dex_pictures(root, self.lh_pictures) if self.profile == "attributes" else {}
        self.lh_trainers = self.game.lh_trainer_pictures(root, self.lh_pictures) if self.profile == "attributes" else {}
        self.lh_graphics = tk.StringVar(value="Active GBC / Space World")
        self.custom_graphics = tk.StringVar(value="All graphics")
        self.ow_assign = {}
        self.ow_edits = {}
        self.ow_entries = {}
        self.ow_colors = {}
        self.ow_symbols = {}
        self.ow_context = tk.StringVar(value="Normal")
        self.lh_entries = {}
        self.lh_edits = {}
        self.lh_mode = tk.StringVar()
        self.lh_presets = self.game.lh_presets(root) if self.profile == "attributes" else {}
        self.palette_source_error = ""
        self.native_rgb = None
        battle_reader = self.game.gbc_palette_choices if self.profile == "gbc" else pokemon_palette_choices
        self.battle_choices = self.read_palette_choices(battle_reader)
        self.overworld_choices = (
            self.read_palette_choices(self.game.gbc_overworld_choices) if self.profile == "gbc" else {}
        )
        self.assignment_choices = self.battle_choices
        self.palette = tk.StringVar(value="DMG grayscale")
        self.palettes = {"DMG grayscale": DMG, "DMG green": DMG_GREEN}
        for i, (name, colors) in enumerate(sgb_palette_entries(root) if not self.game.FEATURES.edit_rgb else []):
            self.palettes[f"SGB {i:02X} | {name or 'Palette'}"] = colors
        self.palettes.update(self.assignment_choices)
        self.palettes.update(self.overworld_choices)
        if self.palette_source_error:
            self.assignment_status.set(self.palette_source_error)
        settings_menu(w, root)
        w.title("Lost Horizons | Sprite Editor v0.0.29")
        w.geometry("1100x760")
        w.minsize(700, 480)
        bar = theme.WrappingToolbar(w)
        bar.pack(fill="x")
        sets_available = self.sprite_sets_available()
        for label, action in (
            ("Editors", self.close), ("Save all", self.save),
            ("Undo", lambda: self.history(False)), ("Redo", lambda: self.history(True)),
            ("Import PNG", self.import_png), ("Export PNG", self.export_png), ("In-Context Preview", self.in_context_preview),
            ("Clean backups…", lambda: clean_backups(self.root, self.w, self.status)), ("Sprite Sets", self.sprite_sets)
        ):
            enabled = label != "Sprite Sets" or sets_available
            ttk.Button(bar, text=label, command=action,
                       state="normal" if enabled else "disabled")
        tools = theme.WrappingToolbar(w)
        tools.pack(fill="x")
        for label, action in (
            ("Flip H", lambda: self.flip(True)), ("Flip V", lambda: self.flip(False)),
            ("Copy", self.copy_sprite), ("Paste", self.paste_sprite),
            ("Clear", self.clear_sprite), ("Walking preview", self.walk_preview),
            ("Front / Back", self.pair_preview), ("New Sprite", self.create_sprite), ("Delete Sprite", self.delete_sprite),
        ):
            can_register = self.game.FEATURES.edit_overworld_sprites
            enabled = can_register or label not in ("New Sprite", "Delete Sprite")
            ttk.Button(tools, text=label, command=action, state="normal" if enabled else "disabled")
        body = ttk.Panedwindow(w, orient="horizontal")
        body.pack(fill="both", expand=True, padx=8, pady=8)
        left = ttk.Frame(body, padding=8)
        center = ttk.Frame(body, padding=8)
        body.add(left, weight=1)
        body.add(center, weight=4)
        ttk.Label(left, text="Source sprites").pack(anchor="w")
        category = ttk.Combobox(left, textvariable=self.category,
                                values=SPRITE_CATEGORIES, state="readonly")
        category.pack(fill="x", pady=(5, 0))
        category.bind("<<ComboboxSelected>>", lambda event: self.filter())
        if self.profile == "attributes":
            ttk.Label(left, text="Graphics set").pack(anchor="w", pady=(5, 0))
            graphics = ttk.Combobox(left, textvariable=self.lh_graphics, state="readonly",
                                    values=("Active GBC / Space World", "Unused / older graphics", "All graphics"))
            graphics.pack(fill="x")
            graphics.bind("<<ComboboxSelected>>", lambda _: self.filter())
        if hasattr(self.game, "GRAPHICS_SETS"):
            ttk.Label(left, text="Graphics set").pack(anchor="w", pady=(5, 0))
            graphics = ttk.Combobox(left, textvariable=self.custom_graphics, state="readonly",
                                    values=self.game.GRAPHICS_SETS)
            graphics.pack(fill="x")
            graphics.bind("<<ComboboxSelected>>", lambda _: self.filter())
        if choose_artwork := getattr(self.game, "choose_artwork", None):
            ttk.Button(left, text="Choose Pokémon artwork…",
                       command=lambda: choose_artwork(self)).pack(fill="x", pady=(6, 0))
        if self.profile == "gbc":
            gen2 = self.game.gbc_gen2(root)
            if gen2 is not None:
                ttk.Label(left, text=f"Active graphics: Gen {2 if gen2 else 1}").pack(anchor="w", pady=(5, 0))
                ttk.Checkbutton(left, text="Show inactive graphics", variable=self.show_inactive,
                                command=self.filter).pack(anchor="w")
        ttk.Label(left, text="Search sprites").pack(anchor="w", pady=(5, 0))
        ttk.Entry(left, textvariable=self.search).pack(fill="x", pady=5)
        ttk.Label(left, textvariable=self.sprite_count).pack(anchor="w")
        listing = ttk.Frame(left)
        listing.pack(fill="both", expand=True)
        self.listbox = tk.Listbox(listing, exportselection=False, width=35)
        scroll = ttk.Scrollbar(listing, command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.listbox.pack(side="left", fill="both", expand=True)
        self.listbox.bind("<<ListboxSelect>>", self.select)
        self.search.trace_add("write", lambda *_: self.filter())
        controls = ttk.Frame(center)
        controls.pack(fill="x")
        for name in ("Pencil", "Eraser", "Fill", "Picker"):
            ttk.Radiobutton(controls, text=name, variable=self.tool, value=name).pack(side="left")
        ttk.Checkbutton(controls, text="Grid", variable=self.grid, command=self.draw).pack(side="left", padx=8)
        ttk.Label(controls, text="Zoom").pack(side="left")
        zoom = ttk.Combobox(controls, values=(2, 4, 6, 8, 12, 16), textvariable=self.zoom, state="readonly", width=4)
        zoom.pack(side="left")
        zoom.bind("<<ComboboxSelected>>", lambda _: self.draw())
        palette_row = ttk.Frame(center)
        palette_row.pack(fill="x", pady=8)
        ttk.Label(palette_row, text="Preview palette (CGB default)" if self.profile == "yellow" else "Preview palette").pack(side="left")
        box = ttk.Combobox(palette_row, values=list(self.palettes), textvariable=self.palette, state="readonly", width=30)
        self.preview_box = box
        box.pack(side="left", padx=5)
        box.bind("<<ComboboxSelected>>", lambda _: self.draw())
        self.swatches = tk.Frame(center)
        self.swatches.pack(fill="x")
        self.swatch_buttons = []
        for i in range(4):
            button = tk.Button(self.swatches, command=lambda i=i: self.choose(i), width=9)
            button.pack(side="left", padx=2)
            self.swatch_buttons.append(button)
        assign_row = ttk.Frame(center)
        assign_row.pack(fill="x", pady=5)
        ttk.Label(assign_row, text="Legacy fallback palette" if hasattr(self.game, "sprite_palette_previews") else "In-game palette").pack(side="left")
        self.assignment_box = ttk.Combobox(assign_row, textvariable=self.assigned,
                                            values=list(self.assignment_choices), state="disabled", width=24)
        self.assignment_box.pack(side="left", padx=5)
        self.assignment_box.bind("<<ComboboxSelected>>", self.assignment_changed)
        ttk.Label(center, textvariable=self.assignment_status).pack(anchor="w")
        ttk.Button(center, text="Open Palette Editor…", command=self.open_palette_editor).pack(anchor="w", pady=(3, 0))

        if self.profile == "attributes":
            row = ttk.Frame(center)
            row.pack(fill="x", pady=4)
            self.lh_mode_box = ttk.Combobox(row, textvariable=self.lh_mode, state="disabled", width=24)
            self.lh_mode_box.pack(side="left", padx=4)
            self.lh_mode_box.bind("<<ComboboxSelected>>", lambda _: self.lh_refresh())
            self.lh_color_button = ttk.Button(row, text="Edit selected colour…", command=self.lh_edit_color, state="disabled")
            self.lh_color_button.pack(side="left", padx=4)
            self.ow_context_box = ttk.Combobox(row, textvariable=self.ow_context,
                                              values=("Normal", "Cavern / Night", "Pokémon Center"),
                                              width=18, state="disabled")
            self.ow_context_box.pack(side="left", padx=4)
            self.ow_context_box.bind("<<ComboboxSelected>>", lambda _: self.lh_refresh())
            ttk.Label(center, text="Select a colour index, then edit its RGB. Save all writes to source.").pack(anchor="w")
        elif hasattr(self.game, "sprite_colour_edits"):
            row = ttk.Frame(center)
            row.pack(fill="x", pady=4)
            self.native_edit_button = ttk.Button(row, text="Edit selected colour…", command=self.edit_native_colour, state="disabled")
            self.native_edit_button.pack(side="left")
            self.native_reset_button = ttk.Button(row, text="Reset palette colours", command=self.reset_native_colours, state="disabled")
            self.native_reset_button.pack(side="left", padx=4)
            ttk.Label(center, text="Choose a palette and colour index; Save all writes RGB and pixels to source.").pack(anchor="w")
        else:
            hint = ("Native RGB colours are editable in the Palette Editor." if self.game.FEATURES.edit_rgb
                    else "Existing palette assignments only; RGB colours are not edited.")
            ttk.Label(center, text=hint).pack(anchor="w", pady=5)
        viewport = ttk.Frame(center)
        viewport.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(viewport, bg=theme.BG, highlightthickness=0)
        sy = ttk.Scrollbar(viewport, orient="vertical", command=self.canvas.yview)
        sx = ttk.Scrollbar(viewport, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(xscrollcommand=sx.set, yscrollcommand=sy.set)
        sy.pack(side="right", fill="y")
        sx.pack(side="bottom", fill="x")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Button-1>", self.press)
        self.canvas.bind("<B1-Motion>", self.drag)
        self.canvas.bind("<ButtonRelease-1>", self.release)
        self.canvas.bind("<Button-3>", self.pick)
        ttk.Label(w, textvariable=self.status, wraplength=1000).pack(fill="x", padx=10, pady=5)
        w.bind("<Control-s>", lambda _: self.save())
        w.bind("<Control-z>", lambda _: self.history(False))
        w.bind("<Control-y>", lambda _: self.history(True))
        w.protocol("WM_DELETE_WINDOW", self.close)
        self.filter()
        self.draw()
        if self.paths:
            self.listbox.selection_set(0)
            self.select()
        else:
            self.status.set("No recognised sprite PNGs found in this project.")

    def sprite_sets_available(self):
        if callable(getattr(self.game, "show_sprite_sets", None)):
            return True
        if not self.game.FEATURES.edit_sprite_sets:
            return False
        try:
            OutdoorSpriteSets(self.root)
        except (OSError, ValueError, KeyError, IndexError):
            return False
        return True

    def sprite_sets(self):
        if not self.sprite_sets_available():
            return
        custom_sets = getattr(self.game, "show_sprite_sets", None)
        if custom_sets:
            try:
                custom_sets(self.w, self.root)
            except (OSError, ValueError, KeyError) as exc:
                messagebox.showerror("Sprite Sets", str(exc), parent=self.w)
            return
        try:
            model = OutdoorSpriteSets(self.root)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Sprite Sets", str(exc), parent=self.w)
            return
        win = tk.Toplevel(self.w)
        win.title("Outdoor Sprite Sets")
        win.geometry("780x650")
        win.transient(self.w)
        selected = tk.StringVar(win, value=next(iter(model.maps)))
        key = tk.StringVar(win)
        slot = tk.IntVar(win, value=0)
        replacement = tk.StringVar(win)
        ttk.Label(win, text="Outdoor map").pack(anchor="w", padx=10)
        maps = ttk.Combobox(win, textvariable=selected, values=list(model.maps), state="readonly")
        maps.pack(fill="x", padx=10)
        sets = ttk.Combobox(win, textvariable=key, state="readonly")
        sets.pack(fill="x", padx=10, pady=4)
        info = ttk.Label(win, wraplength=750)
        info.pack(fill="x", padx=10)
        panel = ttk.Frame(win)
        panel.pack(fill="both", expand=True, padx=10)
        choices = ttk.Combobox(win, textvariable=replacement, state="readonly")
        choices.pack(fill="x", padx=10)
        images = []

        def choose_slot():
            count = 12 if slot.get()<9 else 4
            values = [name for name,(size,_) in model.sprites.items()
                      if size==count and name!="SPRITE_RED" and not name.startswith("SPRITE_UNUSED")]
            choices.configure(values=values)
            replacement.set(model.sets[key.get()][slot.get()][0])

        def redraw():
            for child in panel.winfo_children():
                child.destroy()
            images.clear()
            info.configure(text="Shared by: " + ", ".join(model.affected(key.get())))
            for i,(name,_,_) in enumerate(model.sets[key.get()]):
                cell = ttk.Frame(panel, padding=4)
                cell.grid(row=i//3, column=i%3, sticky="w")
                image = None
                path = model.sprites[name][1]
                if path and path.is_file():
                    try:
                        w,h,pixels = read_sprite(path.read_bytes())
                        if w==16 and h>=16:
                            image = self.preview_image(16,16,pixels[:256],DMG,2)
                            images.append(image)
                    except (OSError, ValueError):
                        pass
                button = ttk.Radiobutton(cell, text=f"{i+1}: {name}", variable=slot, value=i,
                                         command=choose_slot, compound="left")
                if image:
                    button.configure(image=image)
                button.pack(anchor="w")
            choose_slot()

        def select_map(event=None):
            options = model.map_sets(selected.get())
            sets.configure(values=options)
            key.set(options[0])
            slot.set(0)
            redraw()

        def save():
            nonlocal model
            try:
                if not messagebox.askyesno("Shared sprite set", "Replace this slot for all maps using the selected set?", parent=win):
                    return
                model.replace(key.get(), slot.get(), replacement.get())
                model = OutdoorSpriteSets(self.root)
                redraw()
            except (OSError, ValueError) as exc:
                messagebox.showerror("Sprite Sets", str(exc), parent=win)

        maps.bind("<<ComboboxSelected>>", select_map)
        sets.bind("<<ComboboxSelected>>", lambda e: redraw())
        ttk.Button(win, text="Save replacement", command=save).pack(pady=8)
        select_map()

    def delete_sprite(self):
        if not self.game.FEATURES.edit_overworld_sprites or self.path is None:
            return
        try:
            remove = getattr(self.game, "delete_sprite", None)
            if remove:
                symbol, changes = remove(self.root, self.path)
            else:
                symbol, changes = delete_overworld_sprite(self.root, self.path)
            if not messagebox.askyesno("Delete sprite",
                    f"Delete {symbol} and its graphics?\nBackups will be created. Unsaved edits to this sprite will be discarded.",
                    parent=self.w):
                return
            write_resize(changes)
            if self.preview_window is not None and self.preview_window.winfo_exists():
                self.preview_window.destroy()
            self.path = self.raw = self.assignment = None
            self.saved = b""
            self.pixels = bytearray()
            self.width = self.height = 0
            self.undo.clear()
            self.redo.clear()
            self.stroke = self.last = None
            self.assigned.set("")
            self.assignment_box.configure(state="disabled")
            self.assignment_status.set("Select a sprite.")
            self.paths = sprite_paths(self.root)
            self.filter()
            self.draw()
            self.status.set(symbol + " deleted. Rebuild the ROM.")
        except (OSError, ValueError) as exc:
            messagebox.showerror("Delete sprite", str(exc), parent=self.w)

    def create_sprite(self):
        if not self.game.FEATURES.edit_overworld_sprites or not self.allow():
            return
        name = simpledialog.askstring("New overworld sprite", "Sprite name (e.g. village_guard):", parent=self.w)
        if not name:
            return
        walking = messagebox.askyesnocancel("Sprite type",
            "Walking NPC (16 × 96)?\nYes = walking, No = stationary (16 × 16).", parent=self.w)
        if walking is None:
            return
        blank = messagebox.askyesnocancel("Sprite graphics", "Start with a blank sprite?\nNo = import PNG.", parent=self.w)
        if blank is None:
            return
        height = 96 if walking else 16
        try:
            if blank:
                pixels = bytes(16 * height)
            else:
                source = filedialog.askopenfilename(parent=self.w, filetypes=[("PNG", "*.png")])
                if not source:
                    return
                width, actual_height, pixels = read_sprite(Path(source).read_bytes())
                if (width, actual_height) != (16, height):
                    raise ValueError(f"Expected a 16 × {height} grayscale PNG.")
            palette = None
            if self.profile == "gbc":
                choices = list(self.overworld_choices)
                if not choices:
                    raise ValueError("No supported GBC sprite palettes found.")
                palette = simpledialog.askstring("Initial sprite palette",
                    "Enter one of:\n" + "\n".join(choices), initialvalue="SPR_PAL_BROWN", parent=self.w)
                if palette is None:
                    return
                palette = palette.strip().upper()
            register = getattr(self.game, "new_sprite", None)
            if register:
                png, symbol, changes = register(self.root, name, walking, pixels)
            else:
                png, symbol, changes = new_overworld_sprite(self.root, name, walking, pixels, palette)
            warning = "This registers the sprite in the disassembly. Rebuild and test the ROM before using it."
            note = getattr(self.game, "sprite_registration_note", lambda _: "")(walking)
            if note:
                warning += "\n" + note
            if walking and self.root / "engine/overworld/map_sprites.asm" in changes:
                warning += "\nThe sprite loader will be updated to use tile counts; existing IDs are preserved."
            if not messagebox.askyesno("Register " + symbol, warning, parent=self.w):
                return
            write_resize(changes)
            self.paths = sprite_paths(self.root)
            self.path = None
            self.saved = bytes(self.pixels)
            self.assignment = None
            self.category.set("Overworld")
            self.search.set("")
            self.filter()
            self.listbox.selection_clear(0, "end")
            index = self.visible.index(png)
            self.listbox.selection_set(index)
            self.listbox.see(index)
            self.select()
            self.status.set(symbol + " registered. Available on indoor maps; outdoor sprite sets must include it.")
        except (OSError, ValueError) as exc:
            messagebox.showerror("New Sprite", str(exc), parent=self.w)

    def replace_pixels(self, pixels):
        if self.path is None or bytes(self.pixels) == bytes(pixels):
            return
        self.release()
        self.undo.append(bytes(self.pixels))
        self.undo = self.undo[-100:]
        self.redo.clear()
        self.pixels = bytearray(pixels)
        self.draw()

    def flip(self, horizontal):
        if self.path is not None:
            self.replace_pixels(flip_sprite(self.width, self.height, self.pixels, horizontal))

    def copy_sprite(self):
        if self.path is not None:
            self.clipboard = self.width, self.height, bytes(self.pixels)
            self.status.set("Copied sprite pixels to the editor clipboard.")

    def paste_sprite(self):
        if self.path is None or self.clipboard is None:
            return
        width, height, pixels = self.clipboard
        if (width, height) != (self.width, self.height):
            messagebox.showwarning("Paste sprite", "Sprite dimensions must match.", parent=self.w)
            return
        self.replace_pixels(pixels)

    def clear_sprite(self):
        if self.path is not None and messagebox.askyesno(
                "Clear sprite", "Clear all pixels to index 0? You can undo this.", parent=self.w):
            self.replace_pixels(bytes(self.width * self.height))

    def new_preview(self, title):
        if self.preview_window is not None and self.preview_window.winfo_exists():
            self.preview_window.destroy()
        self.preview_window = tk.Toplevel(self.w)
        self.preview_window.title(title)
        return self.preview_window

    def preview_image(self, width, height, pixels, colors, zoom=4):
        image = Image.new("RGB", (width, height))
        image.putdata([tuple(colors[p]) for p in pixels])
        return ImageTk.PhotoImage(image.resize((width * zoom, height * zoom), Image.Resampling.NEAREST))

    def walk_preview(self):
        if self.path is None:
            return
        if sprite_category(self.root, self.path) != "Overworld" or (self.width, self.height) != (16, 96):
            messagebox.showinfo("Walking preview", "Select a standard 16 × 96 overworld walking sheet.", parent=self.w)
            return
        win = self.new_preview("Walking preview")
        direction = tk.StringVar(win, value="Down")
        playing = tk.BooleanVar(win, value=True)
        row = ttk.Frame(win, padding=8)
        row.pack()
        ttk.Combobox(row, textvariable=direction, values=("Down", "Up", "Left", "Right"),
                     state="readonly", width=8).pack(side="left")
        ttk.Checkbutton(row, text="Play", variable=playing).pack(side="left", padx=8)
        label = ttk.Label(win, padding=8)
        label.pack()
        source = self.path
        frame = 0
        timer = None

        def tick():
            nonlocal frame, timer
            if self.path != source:
                win.destroy()
                return
            frames = walking_frames(self.width, self.height, self.pixels, direction.get())
            label.image = self.preview_image(16, 16, frames[frame], self.palettes[self.palette.get()], 8)
            label.configure(image=label.image)
            if playing.get():
                frame = (frame + 1) % len(frames)
            else:
                frame = 0
            timer = win.after(180, tick)

        def cleanup(event):
            if event.widget == win and timer is not None:
                win.after_cancel(timer)

        win.bind("<Destroy>", cleanup)
        tick()

    def pair_preview(self):
        if self.path is None or sprite_category(self.root, self.path) not in ("Pokémon front", "Pokémon back"):
            messagebox.showinfo("Front / Back", "Select a Pokémon picture first.", parent=self.w)
            return
        entry = pokemon_palette_entry(self.root, self.path) if self.profile != "attributes" else (
            (None, None, None, None, self.lh_dex[self.path]) if self.path in self.lh_dex else None)
        if entry is None:
            messagebox.showinfo("Front / Back", "Could not identify this Pokémon.", parent=self.w)
            return
        species = entry[4]
        opposite = "Pokémon back" if sprite_category(self.root, self.path) == "Pokémon front" else "Pokémon front"
        matches = []
        for path in self.paths:
            if sprite_category(self.root, path) == opposite:
                if self.profile == "gbc" and path.parent.name != {"gsfront":"gsback", "gsback":"gsfront", "front":"back", "back":"front", "front_rg":"back"}.get(self.path.parent.name):
                    continue
                other = pokemon_palette_entry(self.root, path) if self.profile != "attributes" else (
                    (None, None, None, None, self.lh_dex[path]) if path in self.lh_dex else None)
                if other and other[4] == species:
                    matches.append(path)
        if hasattr(self.game, "paired_picture"):
            matches = self.game.paired_picture(self.root, self.path, matches)
        if len(matches) != 1:
            messagebox.showinfo("Front / Back", "Could not find a unique matching picture.", parent=self.w)
            return
        try:
            ow, oh, other_pixels = read_sprite(matches[0].read_bytes())
        except (OSError, ValueError) as exc:
            messagebox.showerror("Front / Back", str(exc), parent=self.w)
            return
        win = self.new_preview(f"{species} — Front / Back")
        colors = self.palettes[self.palette.get()]
        current = (self.width, self.height, self.pixels)
        other = (ow, oh, other_pixels)
        other_colors = colors
        resolve_pair = getattr(self.game, "paired_preview_palette", None)
        if resolve_pair:
            try:
                other_colors = resolve_pair(self.root, matches[0], self.palette.get(), self.native_rgb) or colors
            except (OSError, ValueError, KeyError) as exc:
                win.destroy()
                messagebox.showerror("Front / Back", str(exc), parent=self.w)
                return
        pictures = ((other, other_colors), (current, colors)) if opposite == "Pokémon front" else ((current, colors), (other, other_colors))
        for i, (name, (picture, preview_colors)) in enumerate(zip(("Front", "Back"), pictures)):
            panel = ttk.Frame(win, padding=12)
            panel.grid(row=0, column=i, sticky="n")
            ttk.Label(panel, text=name).pack()
            label = ttk.Label(panel)
            label.image = self.preview_image(*picture, preview_colors)
            label.configure(image=label.image)
            label.pack()
        ttk.Label(win, text="Preview of current edits and saved matching picture").grid(row=1, columnspan=2, pady=8)

    def filter(self):
        paths = self.paths
        if self.profile == "attributes" and self.lh_pictures:
            active = set(self.lh_pictures.values())
            mode = self.lh_graphics.get()
            def picture(path):
                return sprite_category(self.root, path) in ("Pokémon front", "Pokémon back", "Trainers")
            if mode == "Active GBC / Space World":
                paths = [p for p in paths if not picture(p) or p in active]
            elif mode == "Unused / older graphics":
                paths = [p for p in paths if picture(p) and p not in active]
        if self.profile == "gbc" and not self.show_inactive.get():
            paths = [p for p in paths if self.game.active_sprite_graphics(self.root, p)]
        if hasattr(self.game, "graphics_set") and self.custom_graphics.get() != "All graphics":
            paths = [p for p in paths if self.game.graphics_set(self.root, p) == self.custom_graphics.get()]
        self.visible = filter_sprites(self.root, paths, self.category.get(), self.search.get())
        self.sprite_count.set(f"{len(self.visible)} of {len(self.paths)} sprites")
        self.listbox.delete(0, "end")
        for i, p in enumerate(self.visible):
            label = str(p.relative_to(self.root))
            if self.profile == "gbc" and not self.game.active_sprite_graphics(self.root, p):
                label += " [inactive]"
            self.listbox.insert("end", label)
            if p == self.path:
                self.listbox.selection_set(i)

    def focus_source(self, path):
        if path not in self.paths:
            raise ValueError(f"No editable source PNG found at {path.relative_to(self.root)}.")
        self.custom_graphics.set("All graphics")
        self.search.set("")
        self.category.set("All sprites")
        self.filter()
        index = self.visible.index(path)
        self.listbox.selection_clear(0, "end")
        self.listbox.selection_set(index)
        self.listbox.see(index)
        self.select()

    def select(self, event=None):
        selection = self.listbox.curselection()
        if not selection:
            return
        path = self.visible[selection[0]]
        self.open_source(path)

    def focus_artwork(self, path, *, shiny=False):
        """Open the chosen exact picture and synchronise the source-list filters."""
        if path not in self.paths:
            messagebox.showerror("Open sprite", "The selected source picture is no longer available.", parent=self.w)
            return False
        if not self.open_source(path):
            return False
        self.custom_graphics.set(self.game.graphics_set(self.root, path))
        self.category.set(sprite_category(self.root, path))
        self.search.set("")
        self.filter()
        if path in self.visible:
            self.listbox.see(self.visible.index(path))
        if self.native_rgb:
            for label in self.native_rgb.sources:
                if label.startswith("Native SGB ") and (label == "Native SGB shiny" or label.endswith("(shiny)")) == shiny:
                    self.palette.set(label)
                    self.draw()
                    break
        return True

    def open_source(self, path):
        if path == self.path:
            return True
        if not self.allow():
            self.filter()
            return False
        try:
            raw = path.read_bytes()
            width, height, pixels = read_sprite(raw)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Open sprite", str(exc), parent=self.w)
            self.filter()
            return False
        self.path, self.raw = path, raw
        self.width, self.height, self.saved = width, height, pixels
        self.pixels = bytearray(pixels)
        self.undo.clear()
        self.redo.clear()
        self.stroke = self.last = None
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)
        self.load_assignment()
        self.draw()
        return True

    def ow_key(self):
        symbol = self.ow_edits.get(self.lh_mode.get())
        slot = self.ow_symbols.get(symbol)
        return (self.ow_context.get(), 0 if slot == 8 else slot)

    def lh_refresh(self):
        if self.ow_assign:
            mode = self.lh_mode.get()
            symbol = self.ow_edits.get(mode)
            key = self.ow_key()
            colors = self.ow_colors.get(key)
            if colors is None:
                return
            choices = [name for name, slot in self.ow_symbols.items()
                       if name.startswith("SPR_PAL_") and 0 <= slot <= 8]
            if symbol not in choices:
                choices.append(symbol)
            self.assignment_box.configure(values=choices, state="readonly" if self.ow_assign[mode][0] else "disabled")
            self.assigned.set(symbol)
            self.lh_color_button.configure(state="disabled" if self.ow_symbols.get(symbol)==8 else "normal")
            self.palettes["Current in-game palette"] = [
                tuple(round(v*255/31) for v in colors[i:i+3]) for i in range(0,12,3)]
            self.preview_box.configure(values=list(self.palettes))
            self.palette.set("Current in-game palette")
            note = "Random NPC: example slot 0" if self.ow_symbols.get(symbol)==8 else "Shared RGB palette slot " + str(key[1])
            self.assignment_status.set(note + (" — unsaved changes" if self.assignment_dirty() else ""))
            self.draw()
            return
        mode = self.lh_mode.get()
        colors = self.lh_edits.get(mode)
        if colors is None:
            return
        macro = "vanilla_shiny_palette" if mode == "Shiny" else "vanilla_palette"
        choices = {name: rgb for (kind, name), rgb in self.lh_presets.items() if kind == macro}
        self.assignment_box.configure(values=list(choices) + ["Custom RGB"], state="readonly")
        self.assigned.set(next((name for name, rgb in choices.items() if rgb == colors), "Custom RGB"))
        self.palettes["Current in-game palette"] = [
            tuple(round(v * 255 / 31) for v in colors[i:i+3]) for i in range(0, 12, 3)]
        self.preview_box.configure(values=list(self.palettes))
        self.palette.set("Current in-game palette")
        self.assignment_status.set(f"{mode} palette — " + ("unsaved changes" if self.assignment_dirty() else "saved in source")
                                   + (" (shared player portrait)" if mode == "Player" else ""))
        self.draw()

    def lh_edit_color(self):
        if self.ow_assign:
            key = self.ow_key()
            if self.ow_symbols.get(self.ow_edits.get(self.lh_mode.get())) == 8 or key not in self.ow_colors:
                return
            colors = list(self.ow_colors[key])
            start = self.brush.get()*3
            initial = tuple(round(v*255/31) for v in colors[start:start+3])
            rgb, _ = colorchooser.askcolor("#%02x%02x%02x" % initial, parent=self.w)
            if rgb is not None:
                colors[start:start+3] = [round(v*31/255) for v in rgb]
                self.ow_colors[key] = tuple(colors)
                self.lh_refresh()
            return
        mode = self.lh_mode.get()
        if mode not in self.lh_edits:
            return
        colors = list(self.lh_edits[mode])
        start = self.brush.get() * 3
        initial = tuple(round(v * 255 / 31) for v in colors[start:start+3])
        rgb, _ = colorchooser.askcolor("#%02x%02x%02x" % initial, parent=self.w)
        if rgb is not None:
            colors[start:start+3] = [round(v * 31 / 255) for v in rgb]
            self.lh_edits[mode] = tuple(colors)
            self.lh_refresh()

    def read_palette_choices(self, reader):
        try:
            return reader(self.root)
        except (OSError, ValueError, KeyError, IndexError) as exc:
            self.palette_source_error = f"Palette source unavailable: {exc}"
            return {}

    def load_assignment(self):
        try:
            self.load_source_assignment()
        except (OSError, ValueError, KeyError, IndexError) as exc:
            self.native_rgb = None
            self.assignment = None
            self.ow_assign, self.ow_edits, self.ow_entries, self.ow_colors = {}, {}, {}, {}
            self.lh_entries, self.lh_edits = {}, {}
            self.assigned.set("")
            self.palette.set("DMG grayscale")
            self.assignment_box.configure(state="disabled")
            if self.profile == "attributes":
                self.lh_mode_box.configure(state="disabled")
                self.lh_color_button.configure(state="disabled")
                self.ow_context_box.configure(state="disabled")
            self.assignment_status.set(f"Palette source unavailable: {exc}")

    def load_source_assignment(self):
        if self.profile == "attributes":
            self.ow_assign, self.ow_symbols, self.ow_entries = {}, {}, {}
            self.ow_edits, self.ow_colors = {}, {}
            self.ow_context_box.configure(state="disabled")
            if sprite_category(self.root, self.path) == "Overworld":
                self.ow_assign, self.ow_symbols, self.ow_entries = self.game.lh_overworld_data(self.root, self.path)
                if self.ow_assign and len(self.ow_entries) == 24:
                    self.lh_entries, self.lh_edits = {}, {}
                    self.ow_edits = {name: entry[3] for name, entry in self.ow_assign.items()}
                    self.ow_colors = {key: entry[3] for key, entry in self.ow_entries.items()}
                    names = sorted(self.ow_assign, key=lambda name: "UNUSED" in name)
                    self.lh_mode_box.configure(values=names, state="readonly")
                    self.lh_mode.set(names[0])
                    self.ow_context.set("Normal")
                    self.ow_context_box.configure(state="readonly")
                    self.lh_refresh()
                    return
                self.ow_assign = {}
            self.lh_entries = (self.game.lh_palette_entries(self.root, self.path, self.lh_dex, self.lh_trainers)
                               if self.path in self.lh_pictures.values() else {})
            self.lh_edits = {mode: entry[3] for mode, entry in self.lh_entries.items()}
            self.lh_mode_box.configure(values=list(self.lh_entries), state="readonly" if self.lh_entries else "disabled")
            self.lh_color_button.configure(state="normal" if self.lh_entries else "disabled")
            self.lh_mode.set(next(iter(self.lh_entries), ""))
            self.assignment_box.configure(state="disabled")
            self.assigned.set("")
            self.palette.set("DMG grayscale")
            self.palettes.pop("Current in-game palette", None)
            self.preview_box.configure(values=list(self.palettes))
            self.assignment_status.set("No supported in-game palette for this graphic." if self.path in self.lh_pictures.values() else "Unused / unreferenced graphic: pixel editing only.")
            if self.lh_entries:
                self.lh_refresh()
            return
        self.assignment = pokemon_palette_entry(self.root, self.path)
        category = sprite_category(self.root, self.path)
        if self.profile == "gbc":
            self.assignment_choices = self.overworld_choices if category == "Overworld" else self.battle_choices
            if category == "Overworld":
                self.assignment = self.game.gbc_overworld_entry(self.root, self.path)
        elif category == "Trainers" and not hasattr(self.game, "sprite_palette_previews"):
            read_trainer_palette = getattr(self.game, "trainer_palette_entry", trainer_palette_entry)
            self.assignment = read_trainer_palette(self.root)
        if self.profile == "gbc" and not self.game.active_sprite_graphics(self.root, self.path):
            self.assignment = None
        self.assignment_box.configure(values=list(self.assignment_choices))
        self.assigned.set("")
        self.palette.set("DMG grayscale")
        self.assignment_box.configure(state="disabled")
        self.assignment_status.set(self.palette_source_error or "No supported in-game palette entry for this sprite.")
        if self.profile == "gbc" and not self.game.active_sprite_graphics(self.root, self.path):
            self.assignment_status.set("Inactive graphics: pixel edits only. Select active artwork to change its in-game palette.")
        if self.assignment:
            _, _, _, original, species = self.assignment
            if original in self.assignment_choices:
                self.assigned.set(original)
                self.palette.set(original)
                self.assignment_box.configure(state="readonly")
                if category == "Trainers" and not self.game.FEATURES.edit_rgb:
                    self.assignment_status.set(f"{original}: shared by battle trainers, not individual sprites.")
                else:
                    self.assignment_status.set(f"{species}: saved assignment {original}." + (" (example colour; varies by NPC)" if original == "SPR_PAL_RANDOM" else ""))
        elif self.profile == "yellow" and (fixed := self.game.yellow_fixed_sprite_palette(self.root, self.path)):
            name, status = fixed
            if name in self.palettes:
                self.assigned.set(name)
                self.palette.set(name)
                self.assignment_status.set(status + " — preview only.")
        elif category == "Overworld" and not self.game.FEATURES.edit_rgb:
            self.assigned.set("Map-dependent")
            if "PAL_ROUTE" in self.palettes:
                self.palette.set("PAL_ROUTE")
            self.assignment_status.set("Shared map colours; choose a preview palette to simulate other areas.")

        custom_preview = getattr(self.game, "sprite_palette_previews", None)
        if custom_preview:
            for name in getattr(self, "custom_preview_names", ()):
                self.palettes.pop(name, None)
            custom = custom_preview(self.root, self.path)
            self.custom_preview_names = tuple(custom)
            self.palettes.update(custom)
            if make_edits := getattr(self.game, "sprite_colour_edits", None):
                self.native_rgb = make_edits(self.root, self.path)
                self.refresh_native_colours()
            self.preview_box.configure(values=list(self.palettes))
            if custom:
                self.palette.set(next(iter(custom)))
                self.assignment_status.set("Native SGB colours: select a colour to edit. "
                                           + ("Fallback assignment is independent." if self.assignment else ""))

    def assignment_changed(self, event=None):
        if self.profile == "attributes":
            mode = self.lh_mode.get()
            if self.ow_assign:
                if self.ow_assign[mode][0] and self.assigned.get() in self.ow_symbols:
                    self.ow_edits[mode] = self.assigned.get()
                self.lh_refresh()
                return
            macro = "vanilla_shiny_palette" if mode == "Shiny" else "vanilla_palette"
            rgb = self.lh_presets.get((macro, self.assigned.get()))
            if mode in self.lh_edits and rgb is not None:
                self.lh_edits[mode] = rgb
            self.lh_refresh()
            return
        if self.assignment and self.assigned.get() in self.assignment_choices:
            self.palette.set(self.assigned.get())
            self.draw()

    def assignment_dirty(self):
        if self.profile == "attributes":
            if self.ow_assign:
                return (any(value != self.ow_assign[name][3] for name,value in self.ow_edits.items())
                        or any(value != self.ow_entries[key][3] for key,value in self.ow_colors.items()))
            return any(rgb != self.lh_entries[mode][3] for mode, rgb in self.lh_edits.items())
        return bool((self.native_rgb and self.native_rgb.dirty()) or
                    (self.assignment and self.assigned.get() and self.assigned.get() != self.assignment[3]))

    def refresh_native_colours(self):
        if self.native_rgb:
            previews = self.native_rgb.previews()
            self.palettes.update(previews)
            # Keep fallback assignment choices consistent with staged RGB colours.
            for name in self.assignment_choices:
                if name in previews:
                    self.assignment_choices[name] = previews[name]

    def edit_native_colour(self):
        name = self.palette.get()
        if not self.native_rgb or name not in self.native_rgb.sources:
            return
        index = self.brush.get()
        rgb, _ = colorchooser.askcolor(color="#%02x%02x%02x" % tuple(self.palettes[name][index]),
                                      title="Edit palette colour", parent=self.w)
        if rgb is not None:
            self.native_rgb.set_colour(name, index, tuple(round(v * 31 / 255) for v in rgb))
            self.refresh_native_colours()
            self.draw()

    def reset_native_colours(self):
        name = self.palette.get()
        if self.native_rgb and name in self.native_rgb.sources:
            self.native_rgb.reset(name)
            self.refresh_native_colours()
            self.draw()

    def choose(self, color):
        self.brush.set(color)
        if self.tool.get() in ("Eraser", "Picker"):
            self.tool.set("Pencil")
        self.draw()

    def draw(self):
        colors = self.palettes[self.palette.get()]
        if hasattr(self, "native_edit_button"):
            enabled = bool(self.native_rgb and self.palette.get() in self.native_rgb.sources)
            state = "normal" if enabled else "disabled"
            self.native_edit_button.configure(state=state)
            self.native_reset_button.configure(state=state)
        for i, (button, color) in enumerate(zip(self.swatch_buttons, colors)):
            hex_color = "#%02x%02x%02x" % tuple(color)
            button.configure(text=f"Index {i}", bg=hex_color, activebackground=hex_color,
                             fg="black" if sum(color) > 380 else "white",
                             relief="sunken" if i == self.brush.get() else "raised")
        self.canvas.delete("all")
        if self.path is None:
            return
        zoom = self.zoom.get()
        image = Image.new("RGB", (self.width, self.height))
        image.putdata([tuple(colors[p]) for p in self.pixels])
        image = image.resize((self.width * zoom, self.height * zoom), Image.Resampling.NEAREST)
        self.photo = ImageTk.PhotoImage(image)
        self.canvas.create_image(0, 0, image=self.photo, anchor="nw")
        if self.grid.get() and zoom >= 6:
            for x in range(0, self.width * zoom + 1, zoom):
                self.canvas.create_line(x, 0, x, self.height * zoom, fill="#777777")
            for y in range(0, self.height * zoom + 1, zoom):
                self.canvas.create_line(0, y, self.width * zoom, y, fill="#777777")
        self.canvas.configure(scrollregion=(0, 0, self.width * zoom, self.height * zoom))
        dirty = " • Unsaved" if bytes(self.pixels) != self.saved or self.assignment_dirty() else ""
        self.status.set(f"{self.path.relative_to(self.root)} | {self.width} × {self.height}{dirty}")

    def point(self, event):
        x = int(self.canvas.canvasx(event.x) // self.zoom.get())
        y = int(self.canvas.canvasy(event.y) // self.zoom.get())
        if 0 <= x < self.width and 0 <= y < self.height:
            return x, y
        return None

    def pick(self, event):
        point = self.point(event)
        if point:
            x, y = point
            self.choose(self.pixels[y * self.width + x])

    def paint_color(self):
        return 0 if self.tool.get() == "Eraser" else self.brush.get()

    def press(self, event):
        point = self.point(event)
        if not point:
            return
        if self.tool.get() == "Picker":
            self.pick(event)
            return
        self.stroke = bytes(self.pixels)
        self.last = point
        x, y = point
        if self.tool.get() == "Fill":
            old = self.pixels[y * self.width + x]
            new = self.brush.get()
            if old != new:
                todo = [(x, y)]
                while todo:
                    x, y = todo.pop()
                    if not (0 <= x < self.width and 0 <= y < self.height):
                        continue
                    i = y * self.width + x
                    if self.pixels[i] != old:
                        continue
                    self.pixels[i] = new
                    todo.extend(((x-1,y), (x+1,y), (x,y-1), (x,y+1)))
            self.release()
        else:
            self.pixels[y * self.width + x] = self.paint_color()
        self.draw()

    def drag(self, event):
        point = self.point(event)
        if self.stroke is None or not point or self.tool.get() not in ("Pencil", "Eraser"):
            return
        x, y = self.last
        nx, ny = point
        steps = max(abs(nx-x), abs(ny-y), 1)
        for i in range(steps + 1):
            px = round(x + (nx-x) * i / steps)
            py = round(y + (ny-y) * i / steps)
            self.pixels[py * self.width + px] = self.paint_color()
        self.last = point
        self.draw()

    def release(self, event=None):
        if self.stroke is not None and self.stroke != bytes(self.pixels):
            self.undo.append(self.stroke)
            self.undo = self.undo[-100:]
            self.redo.clear()
        self.stroke = self.last = None

    def history(self, redo):
        source, target = (self.redo, self.undo) if redo else (self.undo, self.redo)
        if source:
            target.append(bytes(self.pixels))
            self.pixels = bytearray(source.pop())
            self.draw()

    def save(self):
        if self.path is None:
            return True
        try:
            changes = {}
            if bytes(self.pixels) != self.saved:
                if self.path.is_symlink() or not self.path.resolve().is_relative_to(self.root.resolve()):
                    raise ValueError("Sprite path changed; reopen the project.")
                new = sprite_png(self.width, self.height, self.pixels)
                changes[self.path] = (self.raw, new)
            if self.profile == "attributes":
                if self.ow_assign:
                    if any(rgb != self.ow_entries[key][3] for key,rgb in self.ow_colors.items()):
                        if not messagebox.askyesno("Shared overworld palettes", "RGB edits affect all sprites using these palette slots. Save shared colours?", parent=self.w):
                            return False
                    palette_changes = self.game.lh_overworld_changes(self.ow_assign,self.ow_edits,self.ow_entries,self.ow_colors)
                else:
                    palette_changes = self.game.lh_palette_changes(self.lh_entries, self.lh_edits)
                for path, change in palette_changes.items():
                    if path.is_symlink() or not path.resolve().is_relative_to(self.root.resolve()):
                        raise ValueError("Palette table path changed; reopen the project.")
                    changes[path] = change
            elif self.assignment and self.assigned.get() and self.assigned.get() != self.assignment[3]:
                if not self.game.FEATURES.edit_rgb and sprite_category(self.root, self.path) == "Trainers":
                    if not messagebox.askyesno("Shared trainer palette",
                            "This changes the shared battle trainer palette for all trainers. Continue?",
                            parent=self.w):
                        return False
                path, change = pokemon_palette_change(self.assignment, self.assigned.get(), self.assignment_choices)
                if path.is_symlink() or not path.resolve().is_relative_to(self.root.resolve()):
                    raise ValueError("Palette table path changed; reopen the project.")
                changes[path] = change
            if self.native_rgb and self.native_rgb.dirty():
                if not messagebox.askyesno("Save source colours",
                        "Save RGB edits? Every sprite or screen using these palette rows will change. Backups will be created.",
                        parent=self.w):
                    return False
                for path, change in self.native_rgb.changes().items():
                    if path.is_symlink() or not path.resolve().is_relative_to(self.root.resolve()):
                        raise ValueError("Palette source path changed; reopen the project.")
                    changes[path] = change
            if changes:
                write_resize(changes)
                if self.path in changes:
                    self.raw, self.saved = changes[self.path][1], bytes(self.pixels)
                selected_palette = self.palette.get()
                self.load_assignment()
                if self.native_rgb and selected_palette in self.palettes:
                    self.palette.set(selected_palette)
                self.draw()
            return True
        except (OSError, ValueError) as exc:
            messagebox.showerror("Save sprite and palette", str(exc), parent=self.w)
            return False

    def allow(self):
        if bytes(self.pixels) == self.saved and not self.assignment_dirty():
            return True
        answer = messagebox.askyesnocancel("Unsaved sprite", "Save sprite and palette changes before leaving?", parent=self.w)
        return answer is not None and (not answer or self.save())

    def import_png(self):
        if self.path is None:
            return
        path = filedialog.askopenfilename(parent=self.w, filetypes=[("PNG", "*.png")])
        if not path:
            return
        try:
            width, height, pixels = read_sprite(Path(path).read_bytes())
            if (width, height) != (self.width, self.height):
                raise ValueError("Imported sprite must match the existing dimensions.")
            self.undo.append(bytes(self.pixels))
            self.redo.clear()
            self.pixels = bytearray(pixels)
            self.draw()
        except (OSError, ValueError) as exc:
            messagebox.showerror("Import sprite", str(exc), parent=self.w)

    def export_png(self):
        if self.path is None:
            return
        path = filedialog.asksaveasfilename(parent=self.w, defaultextension=".png",
                                            initialfile=self.path.name, filetypes=[("PNG", "*.png")])
        if path:
            try:
                target = Path(path).resolve()
                if target.is_relative_to(self.root.resolve()):
                    raise ValueError("Export outside the project; use Save sprite for source edits.")
                target.write_bytes(sprite_png(self.width, self.height, self.pixels))
            except (OSError, ValueError) as exc:
                messagebox.showerror("Export sprite", str(exc), parent=self.w)

    def open_palette_editor(self):
        if bytes(self.pixels) != self.saved or self.assignment_dirty():
            if not messagebox.askyesno("Save sprite first",
                    "Save the current sprite and palette assignment before opening the Palette Editor?",
                    parent=self.w) or not self.save():
                return
        selected = self.path
        palette = self.palette.get() if hasattr(self.game, "sprite_palette_previews") else self.assigned.get()
        window = tk.Toplevel(self.w)
        window.transient(self.w)
        custom = getattr(self.game, "open_project_editor", None)
        editor = custom("palette", window, self.root) if custom else None
        if editor is None:
            editor = PaletteEditor(window, self.root)
        if hasattr(editor, "focus_sprite"):
            editor.focus_sprite(selected, palette)
        modal_grab(window)
        self.w.wait_window(window)
        self.palette_source_error = ""
        if self.profile == "gbc":
            self.battle_choices = self.read_palette_choices(self.game.gbc_palette_choices)
            self.overworld_choices = self.read_palette_choices(self.game.gbc_overworld_choices)
            self.palettes.update(self.battle_choices)
            self.palettes.update(self.overworld_choices)
        elif self.profile == "attributes":
            self.lh_presets = self.game.lh_presets(self.root)
        elif self.game.FEATURES.edit_rgb and hasattr(self.game, "pokemon_palette_choices"):
            self.battle_choices = self.read_palette_choices(self.game.pokemon_palette_choices)
            self.assignment_choices = self.battle_choices
            self.palettes.update(self.battle_choices)
        self.preview_box.configure(values=list(self.palettes))
        if self.path:
            self.load_assignment()
            if palette in self.palettes and hasattr(self.game, "sprite_palette_previews"):
                self.palette.set(palette)
            self.draw()

    def in_context_preview(self):
        importlib.reload(in_context_preview)
        root, game = self.root, self.game
        entries = sgb_palette_entries(root) if not game.FEATURES.edit_rgb else []
        stages = game.map_stages(root, entries, context_preview=True)

        sample = None
        if self.path and sprite_category(root, self.path) == "Overworld":
            sample = (self.path, self.width, self.height, bytes(self.pixels))
        elif default_sprite := getattr(game, "default_context_sprite", None):
            try:
                path = default_sprite(root)
                sample = (path, *read_sprite(path.read_bytes()))
            except (OSError, ValueError):
                pass

        def sprite_palette(path, map_name, entry, stage):
            try:
                return game.sprite_preview_colors(
                    root, path, map_name, entry[3], stage, entries,
                    selected=path == self.path, assigned=self.assigned.get(),
                    overworld_choices=self.overworld_choices,
                    overworld_edits=self.ow_edits, overworld_colors=self.ow_colors,
                )
            except (OSError, ValueError, KeyError, IndexError, StopIteration):
                return DMG, "Sprite palette unavailable; grayscale fallback"

        def context_map(root, name, entry, profile, stage, **weather_options):
            return warp_preview(root, name, entry, profile, stage, context_preview=True, **weather_options)

        weather_choices = []
        weather_steps = 0
        weather_note = None
        if reader := getattr(game, "weather_choices", None):
            try:
                weather_choices = reader(root)
                if weather_choices and (steps_reader := getattr(game, "weather_transition_steps", None)):
                    weather_steps = steps_reader(root)
                if getattr(game, "resolve_weather", None):
                    def weather_note(map_name, entry, **options):
                        # The renderer already applied the tint. Read its label
                        # separately without processing any palette entries.
                        return game.weather_colors(root, entry[3], [], map_name=map_name, **options)[1]
            except (OSError, ValueError) as exc:
                messagebox.showwarning("Weather source", str(exc), parent=self.w)

        in_context_preview.open_preview(
            root, getattr(game, "context_catalog", map_catalog),
            getattr(game, "context_map", context_map), detect_profile, read_sprite,
            walking_frames, getattr(game, "gbc_overworld_choices", None), parent=self.w,
            stages=stages, sample=sample, sprite_palette=sprite_palette, weather_choices=weather_choices,
            weather_steps=weather_steps, weather_note=weather_note
        )

    def close(self):
        if self.allow():
            self.w.destroy()
