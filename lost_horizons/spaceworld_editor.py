"""Grid editors for Space World '97 maps, metatiles, and town-map layouts."""

import tkinter as tk
from tkinter import messagebox, ttk

from PIL import Image, ImageTk

from . import theme
from . import spaceworld_source as tables
from . import spaceworld_tables as dialogs
from .games import _spaceworld97 as source
from .graphics import source_tiles
from .source_io import source_path, write_resize


class SpaceWorldEditor:
    def __init__(self, window, root, kind):
        self.w, self.root, self.kind = window, root, kind
        self.undo = []
        self.redo = []
        self.loaded = self.path = None
        self.brush = 0
        self.status = tk.StringVar(window)
        self.selection = tk.StringVar(window)
        self.block = tk.StringVar(window, value="00")
        self.maps = source.map_catalog(root) if kind == "map" else {}
        self.tilesets = {entry.name: entry for entry in source.tileset_catalog(root).values()} if kind == "tileset" else {}
        self.catalog = self.maps or self.tilesets
        mode = {"map": "Map Editor", "tileset": "Tileset Editor", "town": "Town Map Editor"}[kind]
        window.title(f"Space World ’97 | {mode}")
        window.geometry("1000x720")
        window.minsize(700, 450)
        theme.settings_menu(window)

        toolbar = theme.WrappingToolbar(window)
        toolbar.pack(fill="x")
        for label, command in (("Editors", self.close), ("Save", self.save),
                               ("Undo", lambda: self.history(False)), ("Redo", lambda: self.history(True))):
            ttk.Button(toolbar, text=label, command=command)
        if self.catalog:
            picker = ttk.Combobox(toolbar, textvariable=self.selection,
                                  values=sorted(self.catalog), state="readonly", width=25)
            self.map_picker = picker
            picker.bind("<<ComboboxSelected>>", lambda _: self.switch())
        if kind == "tileset":
            ttk.Label(toolbar, text="Metatile")
            self.block_picker = ttk.Combobox(toolbar, textvariable=self.block, width=5, state="readonly")
            self.block_picker.bind("<<ComboboxSelected>>", lambda _: self.draw_grid())
        options = theme.WrappingToolbar(window)
        options.pack(fill="x")
        actions = {
            "map": (("Events…", dialogs.events), ("Connections…", dialogs.connections),
                    ("Resize…", dialogs.resize), ("Separate layout…", dialogs.independent_layout),
                    ("New map…", dialogs.new_map),
                    ("Copy layout…", lambda editor: dialogs.new_map(editor, duplicate=True)),
                    ("Delete map…", dialogs.delete_map), ("Properties…", dialogs.map_properties),
                    ("Validate", dialogs.validate_map), ("Open tileset…", SpaceWorldEditor.open_tileset)),
            "tileset": (("Collision…", dialogs.collision), ("Unused Assets…", dialogs.unused_assets),
                        ("Edit graphics PNG…", SpaceWorldEditor.open_graphics)),
            "town": (("Landmark positions…", dialogs.locations), ("Location names…", dialogs.landmark_names),
                     ("Fly and debug spawns…", lambda editor: dialogs.locations(editor, spawn=True)),
                     ("Edit graphics PNG…", SpaceWorldEditor.open_graphics)),
        }[kind]
        for label, action in actions:
            ttk.Button(options, text=label, command=lambda fn=action: self.open_dialog(fn))
        self.landmark_overlay = tk.BooleanVar(window, value=kind == "town")
        if kind == "town":
            ttk.Checkbutton(options, text="Show landmarks", variable=self.landmark_overlay,
                            command=self.draw_landmarks)
        if kind == "map" and not self.maps:
            raise ValueError("No supported Space World map layouts were found.")

        panes = ttk.Panedwindow(window, orient="horizontal")
        panes.pack(fill="both", expand=True, padx=8)
        palette_title = "Metatiles" if kind == "map" else "Tiles"
        self.palette = self.make_canvas(panes, 315, palette_title)
        self.canvas = self.make_canvas(panes, 650, mode.replace(" Editor", ""))
        self.palette.bind("<Button-1>", self.pick_brush)
        self.canvas.bind("<Button-1>", self.paint)
        self.canvas.bind("<B1-Motion>", self.paint)
        self.canvas.bind("<Button-3>", self.sample)
        ttk.Label(window, textvariable=self.status, padding=8).pack(fill="x")
        window.protocol("WM_DELETE_WINDOW", self.close)
        for key, action in (("<Control-s>", self.save), ("<Control-z>", lambda: self.history(False)),
                            ("<Control-y>", lambda: self.history(True))):
            window.bind(key, lambda _, action=action: action())
        self.selection.set("SilentHill" if "SilentHill" in self.catalog else next(iter(self.catalog), "Town map"))
        self.load()

    def make_canvas(self, panes, width, label):
        panel = ttk.Frame(panes)
        panes.add(panel, weight=1 if width == 315 else 3)
        ttk.Label(panel, text=label, padding=(4, 2)).pack(anchor="w")
        canvas = tk.Canvas(panel, width=width, bg=theme.BG, highlightthickness=0)
        vertical = ttk.Scrollbar(panel, orient="vertical", command=canvas.yview)
        horizontal = ttk.Scrollbar(panel, orient="horizontal", command=canvas.xview)
        canvas.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        vertical.pack(side="right", fill="y")
        horizontal.pack(side="bottom", fill="x")
        canvas.pack(fill="both", expand=True)
        return canvas

    def load(self):
        name = self.selection.get()
        self.shared = False
        if self.kind == "map":
            entry = self.maps[name]
            path, raw = entry.layout, entry.read()
            images = source.metatile_images(entry.tileset.blocks(), entry.tileset.tiles(entry.exterior))
            width, height, cell_size = entry.width, entry.height, 32
            self.shared = sum(item.layout == path for item in self.maps.values()) > 1
        elif self.kind == "tileset":
            tileset = self.tilesets[name]
            path, raw = tileset.metatiles, tileset.blocks()
            images = [source.tile_image(tile) for tile in tileset.tiles(".common" in tileset.graphics.stem)]
            width = height = 4
            cell_size = 48
        else:
            path = self.root / "gfx/trainer_gear/town_map.tilemap.rle"
            raw = path.read_bytes()
            colors = source.pokemon_palette_choices(self.root)["PAL_TOWN_MAP"]
            images = [source.tile_image(tile, colors)
                      for tile in source_tiles(path.with_name("town_map.png"))]
            width, height, cell_size = 20, 13, 24
        self.data = source.town_layout(raw) if self.kind == "town" else bytearray(raw)
        self.path, self.raw, self.saved = path, raw, bytes(self.data)
        self.loaded = name
        self.width, self.height, self.cell_size = width, height, cell_size
        self.first_id = int(self.kind == "town")
        self.available = len(images)
        self.brush = self.first_id
        self.undo.clear()
        self.redo.clear()
        if self.kind == "tileset":
            self.block_picker.configure(values=[f"{i:02X}" for i in range(len(raw) // 16)])
            self.block.set("00")
        self.palette_size = 43 if self.kind == "map" else 35
        self.palette_columns = 6 if self.kind == "map" else 8
        self.photos = self.make_photos(images, self.cell_size)
        self.brush_photos = self.make_photos(images, self.palette_size - 9)
        self.draw_palette()
        self.draw_grid()
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)
        self.palette.yview_moveto(0)

    def make_photos(self, images, size):
        return [ImageTk.PhotoImage(image.resize((size, size), Image.Resampling.NEAREST), master=self.w)
                for image in [*images, Image.new("RGB", (8, 8), "#b03080")]]

    def draw_palette(self):
        canvas = self.palette
        canvas.delete("all")
        size, columns = self.palette_size, self.palette_columns
        for index in range(self.first_id, self.available):
            x, y = index % columns * size, index // columns * (size + 7)
            canvas.create_image(x + 4, y + 2, image=self.brush_photos[index], anchor="nw")
            canvas.create_text(x + size // 2, y + size, text=f"{index:02X}", fill=theme.INK)
            if index == self.brush:
                canvas.create_rectangle(x + 1, y, x + size - 2, y + size - 6, outline=theme.ACCENT, width=2)
        canvas.configure(scrollregion=(0, 0, columns * size, ((self.available + columns - 1) // columns) * (size + 7)))

    def offset(self):
        return int(self.block.get(), 16) * 16 if self.kind == "tileset" else 0

    def draw_grid(self):
        self.canvas.delete("all")
        self.cells = [self.canvas.create_image(i % self.width * self.cell_size, i // self.width * self.cell_size,
                                              image=self.photos[-1], anchor="nw")
                      for i in range(self.width * self.height)]
        self.canvas.configure(scrollregion=(0, 0, self.width * self.cell_size, self.height * self.cell_size))
        self.refresh_grid()
        if self.kind == "town":
            self.draw_landmarks()

    def draw_landmarks(self):
        self.canvas.delete("landmark")
        if not self.landmark_overlay.get():
            return
        path = self.root / "data/maps/landmarks.asm"
        try:
            entries = tables.landmark_rows(path.read_bytes())
            for row in entries:
                x, y = (tables.literal(value) * self.cell_size / 8 for value in row.values)
                self.canvas.create_oval(x-3, y-3, x+3, y+3, fill=theme.ACCENT, outline="black", tags="landmark")
        except (OSError, ValueError) as exc:
            self.status.set(str(exc))

    def edit_in_child(self, create):
        if not self.save():
            return
        brush, block = self.brush, self.block.get()
        window = tk.Toplevel(self.w)
        window.transient(self.w)
        try:
            create(window)
            self.w.wait_window(window)
        finally:
            if window.winfo_exists():
                window.destroy()
        self.load()
        self.set_brush(brush)
        if self.kind == "tileset" and block in self.block_picker.cget("values"):
            self.block.set(block)
            self.draw_grid()

    def open_tileset(self):
        name = self.maps[self.loaded].tileset.name

        def create(window):
            editor = SpaceWorldEditor(window, self.root, "tileset")
            editor.selection.set(name)
            editor.load()
            metatiles = editor.block_picker.cget("values")
            if self.brush < len(metatiles):
                editor.block.set(f"{self.brush:02X}")
                editor.draw_grid()

        self.edit_in_child(create)

    def open_graphics(self):
        from .sprite_editor import SpriteEditor

        if self.kind == "town":
            path = self.path.with_name("town_map.png")
        else:
            path = self.tilesets[self.loaded].graphics
            if ".common" in path.stem and self.brush < 32:
                path = path.with_name("common.png")
        self.edit_in_child(lambda window: SpriteEditor(window, self.root).focus_source(path))

    def open_dialog(self, action):
        if (self.kind == "map" or action is dialogs.unused_assets) and not self.save():
            return
        try:
            action(self)
        except (OSError, ValueError, KeyError, StopIteration) as exc:
            messagebox.showerror("Open source editor", str(exc), parent=self.w)

    def refresh_grid(self):
        start = self.offset()
        for index, cell in enumerate(self.cells):
            item = self.data[start + index]
            self.canvas.itemconfigure(cell, image=self.photos[item] if item < self.available else self.photos[-1])
        self.update_status()

    def update_status(self):
        saved = "Saved" if bytes(self.data) == self.saved else "Unsaved"
        shared = " | Shared layout" if self.shared else ""
        self.status.set(f"{self.path.relative_to(self.root)} | Brush {self.brush:02X} | {saved}{shared}")

    def cell_at(self, event):
        x = int(self.canvas.canvasx(event.x) // self.cell_size)
        y = int(self.canvas.canvasy(event.y) // self.cell_size)
        if 0 <= x < self.width and 0 <= y < self.height:
            return y * self.width + x
        return None

    def set_brush(self, index):
        if self.first_id <= index < self.available:
            self.brush = index
            self.draw_palette()
            self.update_status()

    def pick_brush(self, event):
        x = int(self.palette.canvasx(event.x) // self.palette_size)
        y = int(self.palette.canvasy(event.y) // (self.palette_size + 7))
        if 0 <= x < self.palette_columns:
            self.set_brush(y * self.palette_columns + x)

    def sample(self, event):
        cell = self.cell_at(event)
        if cell is not None:
            self.set_brush(self.data[self.offset() + cell])

    def paint(self, event):
        cell = self.cell_at(event)
        if cell is None:
            return
        index = self.offset() + cell
        old = self.data[index]
        if old != self.brush:
            self.undo.append((index, old))
            self.redo.clear()
            self.data[index] = self.brush
            self.canvas.itemconfigure(self.cells[cell], image=self.photos[self.brush])
            self.update_status()

    def history(self, redo):
        source_history, target = (self.redo, self.undo) if redo else (self.undo, self.redo)
        if not source_history:
            return
        index, value = source_history.pop()
        target.append((index, self.data[index]))
        self.data[index] = value
        if self.kind == "tileset":
            self.block.set(f"{index // 16:02X}")
        self.refresh_grid()

    def save(self):
        data = bytes(self.data)
        if data == self.saved:
            return True
        try:
            path = source_path(self.root, self.path.relative_to(self.root))
            updated = source.encode_town_layout(data, len(self.raw)) if self.kind == "town" else data
            write_resize({path: (self.raw, updated)})
        except (OSError, ValueError) as exc:
            messagebox.showerror("Save failed", str(exc), parent=self.w)
            return False
        self.raw, self.saved = updated, data
        self.update_status()
        return True

    def allow(self):
        if bytes(self.data) == self.saved:
            return True
        choice = messagebox.askyesnocancel("Unsaved edits", "Save edits before leaving?", parent=self.w)
        return choice is not None and (not choice or self.save())

    def switch(self):
        if self.allow():
            try:
                self.load()
                return
            except (OSError, ValueError, KeyError) as exc:
                messagebox.showerror("Open failed", str(exc), parent=self.w)
        self.selection.set(self.loaded)

    def close(self):
        if self.allow():
            self.w.destroy()
