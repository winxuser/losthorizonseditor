"""Lost Horizons' dynamic party icon source and editor."""

import re
import tkinter as tk
from pathlib import Path
from tkinter import colorchooser, messagebox, ttk

from ...backup_dialog import clean_backups
from ...graphics import read_sprite, sprite_png
from ...source_io import asm_lines, incbin_labels, source_path, write_resize
from ...theme import settings_menu, WrappingToolbar
from .adapter import LHPortraitPaletteSource, lh_presets


def constants(path):
    values = {}
    index = 0
    for line in asm_lines(path):
        if line.startswith("const_def"):
            args = line.split()
            index = int(args[1].replace("$", "0x"), 0) if len(args) > 1 else 0
        elif line.startswith("const "):
            values[line.split()[1]] = index
            index += 1
        elif line.startswith("const_skip"):
            args = line.split()
            index += int(args[1]) if len(args) > 1 else 1
        elif line.startswith("const_next"):
            index = int(line.split()[1].replace("$", "0x"), 0)
    return values


def rgb_hex(rgb):
    return "#" + "".join(f"{(v * 255 + 15) // 31:02x}" for v in rgb)


class PartyIconSource:
    def __init__(self, root):
        self.root = Path(root).resolve()
        path = lambda name: source_path(self.root, name)
        flags = asm_lines(path("constants/icon_constants.asm"))
        if not any(re.fullmatch(r"DEF\s+USE_CUSTOM_PARTY_ICONS\s+EQU\s+1", line) for line in flags):
            raise ValueError("This project does not enable dynamic party icons.")
        species = constants(path("constants/pokemon_constants.asm"))
        dex = constants(path("constants/pokedex_constants.asm"))
        order = []
        for line in asm_lines(path("data/pokemon/dex_order.asm")):
            if line.startswith("db "):
                for token in line[3:].split(","):
                    token = token.strip()
                    if token not in dex and token not in ("0", "$00"):
                        raise ValueError(f"Unknown Pokédex entry: {token}")
                    order.append(dex.get(token, 0))
        if len(order) != max(species.values()):
            raise ValueError("Species constants and Pokédex order have different lengths.")
        self.species = {name: order[index - 1] for name, index in species.items()
                        if index and order[index - 1]}
        if not self.species:
            raise ValueError("No party species found.")
        categories = [line.split()[1] for line in asm_lines(path("data/pokemon/menu_icons.asm"))
                      if line.startswith("nybble ")]
        icon_ids = constants(path("constants/icon_constants.asm"))
        pointers = [line.split()[1] for line in asm_lines(path("data/pokemon/fallback_icon_pointers.asm"))
                    if line.startswith(("dw ", "mbc5_farptr "))]
        labels = incbin_labels(self.root, "gfx/icons/fallback_icons.asm")
        self.fallback = {}
        for name, number in self.species.items():
            if number > len(categories):
                raise ValueError(f"No fallback category for {name}.")
            category = icon_ids.get(categories[number - 1], -1)
            if not 0 <= category < len(pointers) or pointers[category] not in labels:
                raise ValueError(f"No fallback graphics pointer for {name}.")
            self.fallback[name] = source_path(self.root, labels[pointers[category]].with_suffix(".png"))
        self.directory = path("gfx/icons/custom")
        self.can_create = path("tools/generate_custom_icons.py").is_file() and self.directory.is_dir()
        self.custom = {}
        for png in self.directory.glob("*.png"):
            name = png.stem.upper()
            if name in self.species:
                if name in self.custom:
                    raise ValueError(f"Duplicate icon files for {name}.")
                self.custom[name] = source_path(self.root, png)
        self.presets = lh_presets(self.root)
        self.palettes = {
            mode: LHPortraitPaletteSource(path(f"data/pokemon/{mode.lower()}_palettes.asm"), self.presets)
            for mode in ("Normal", "Shiny")
        }
        self.original = {}
        self.pixels = {}

    def icon(self, species):
        return self.custom.get(species, self.fallback[species])

    def load(self, path):
        if path not in self.pixels:
            raw = path.read_bytes()
            width, height, pixels = read_sprite(raw)
            if (width, height) != (16, 32):
                raise ValueError(f"{path.name}: expected a 16 × 32 two-frame PNG.")
            self.original[path] = raw
            self.pixels[path] = pixels
        return self.pixels[path]

    def create(self, species):
        if not self.can_create or species in self.custom:
            raise ValueError("Cannot register a new custom icon in this project.")
        path = source_path(self.root, self.directory / (species.lower() + ".png"))
        if path.exists():
            raise ValueError(f"Icon already exists: {path.name}")
        # The project's generator allows at most 128 icons in each bank.
        count = len(list(self.directory.glob("*.png"))) + sum(
            raw is None for raw in self.original.values())
        if count >= 256:
            raise ValueError("The custom icon banks are full.")
        pixels = self.load(self.fallback[species])
        self.original[path] = None
        self.pixels[path] = pixels
        self.custom[species] = path
        return path

    def colors(self, species, mode):
        doc = self.palettes[mode]
        start = self.species[species] * 4
        return tuple(doc.colors[start:start + 4])

    def set_colors(self, species, mode, colors):
        start = self.species[species] * 4
        self.palettes[mode].colors[start:start + 4] = colors

    def changes(self):
        result = {}
        for path, pixels in self.pixels.items():
            original = self.original[path]
            if original is None or pixels != read_sprite(original)[2]:
                result[path] = (original, sprite_png(16, 32, pixels))
        for doc in self.palettes.values():
            updated = doc.replacement()
            if updated != doc.raw:
                result[doc.path] = (doc.raw, updated)
        return result

    def save(self):
        changes = self.changes()
        write_resize(changes)
        for path, (_, updated) in changes.items():
            if path in self.original:
                self.original[path] = updated
        for doc in self.palettes.values():
            if doc.path in changes:
                # RGB rows can change length, so reload their byte spans.
                replacement = LHPortraitPaletteSource(doc.path, self.presets)
                doc.__dict__.update(replacement.__dict__)
        return len(changes)


class PartyIconEditor:
    def __init__(self, w, root):
        self.w, self.root = w, root
        self.source = PartyIconSource(root)
        self.names = sorted(self.source.species, key=self.source.species.get)
        self.slots = [tk.StringVar(w, value=name) for name in
                      (self.names * 6)[:6]]
        self.modes = [tk.StringVar(w, value="Normal") for _ in range(6)]
        self.active = tk.IntVar(w, value=0)
        self.frame = tk.IntVar(w, value=0)
        self.animate = tk.BooleanVar(w, value=True)
        self.grid = tk.BooleanVar(w, value=True)
        self.tool = tk.StringVar(w, value="Pencil")
        self.brush = tk.IntVar(w, value=3)
        self.status = tk.StringVar(w)
        self.info = tk.StringVar(w)
        self.preset = tk.StringVar(w)
        self.undo, self.redo = [], []
        self.stroke = None
        self.preview_frame = 0
        self.timer = None
        self.zoom = 20

        w.title("Lost Horizons | Party Icon Editor")
        w.geometry("1020x720")
        w.minsize(780, 600)
        settings_menu(w, root)
        bar = WrappingToolbar(w)
        bar.pack(fill="x")
        for title, action in (
            ("Editors", self.close), ("Save all", self.save),
            ("Undo", lambda: self.history(False)), ("Redo", lambda: self.history(True)),
            ("Clean backups…", lambda: clean_backups(root, w, self.status)),
        ):
            ttk.Button(bar, text=title, command=action)
        body = ttk.Panedwindow(w, orient="horizontal")
        body.pack(fill="both", expand=True, padx=12, pady=10)
        party = ttk.Frame(body, padding=8)
        edit = ttk.Frame(body, padding=8)
        body.add(party, weight=2)
        body.add(edit, weight=3)
        ttk.Label(party, text="Party preview", font=("TkDefaultFont", 14, "bold")).pack(anchor="w")
        ttk.Checkbutton(party, text="Animate icons", variable=self.animate,
                        command=self.redraw_party).pack(anchor="w", pady=5)
        self.previews = []
        for i in range(6):
            row = ttk.Frame(party, padding=4)
            row.pack(fill="x", pady=3)
            ttk.Radiobutton(row, variable=self.active, value=i,
                            command=self.refresh).pack(side="left")
            canvas = tk.Canvas(row, width=48, height=48, bg="#ffffff", highlightthickness=1)
            canvas.pack(side="left", padx=5)
            canvas.bind("<Button-1>", lambda _, i=i: self.select(i))
            self.previews.append(canvas)
            fields = ttk.Frame(row)
            fields.pack(side="left", fill="x", expand=True)
            species = ttk.Combobox(fields, textvariable=self.slots[i], values=self.names,
                                   state="readonly", width=19)
            species.pack(fill="x")
            species.bind("<<ComboboxSelected>>", lambda _, i=i: self.select(i))
            mode = ttk.Combobox(fields, textvariable=self.modes[i],
                                values=("Normal", "Shiny"), state="readonly", width=9)
            mode.pack(anchor="w", pady=3)
            mode.bind("<<ComboboxSelected>>", lambda _, i=i: self.select(i))
        ttk.Label(party, text="Preview only — party selection does not change your game.",
                  wraplength=260).pack(anchor="w", pady=8)

        ttk.Label(edit, textvariable=self.info, wraplength=480).pack(anchor="w")
        self.create_button = ttk.Button(edit, text="Create species-specific icon", command=self.create)
        self.create_button.pack(anchor="w", pady=4)
        tools = ttk.Frame(edit)
        tools.pack(fill="x", pady=4)
        for name in ("Pencil", "Eraser", "Fill", "Picker"):
            ttk.Radiobutton(tools, text=name, variable=self.tool, value=name).pack(side="left")
        ttk.Checkbutton(tools, text="Grid", variable=self.grid, command=self.redraw_editor).pack(side="left")
        frames = ttk.Frame(edit)
        frames.pack(fill="x", pady=4)
        for i in range(2):
            ttk.Radiobutton(frames, text=f"Frame {i+1}", variable=self.frame, value=i,
                            command=self.redraw_editor).pack(side="left")
        ttk.Button(frames, text="Copy to other frame", command=self.copy_frame).pack(side="left", padx=8)
        colors = ttk.Frame(edit)
        colors.pack(fill="x", pady=4)
        self.swatches = []
        for i in range(4):
            button = tk.Button(colors, text=str(i), width=6, command=lambda i=i: self.choose_color(i))
            button.pack(side="left", padx=2)
            self.swatches.append(button)
        ttk.Button(colors, text="Edit RGB…", command=self.edit_color).pack(side="left", padx=5)
        palette = ttk.Frame(edit)
        palette.pack(fill="x", pady=4)
        self.presets_box = ttk.Combobox(palette, textvariable=self.preset, state="readonly", width=19)
        self.presets_box.pack(side="left")
        ttk.Button(palette, text="Apply preset", command=self.apply_preset).pack(side="left", padx=4)
        ttk.Label(edit, text="Palette edits also change this species’ battle colours.",
                  wraplength=460).pack(anchor="w", pady=4)
        self.canvas = tk.Canvas(edit, width=320, height=320, bg="#ffffff",
                               highlightthickness=1)
        self.canvas.pack(anchor="w", pady=6)
        self.canvas.bind("<Button-1>", self.begin)
        self.canvas.bind("<B1-Motion>", self.drag)
        self.canvas.bind("<ButtonRelease-1>", self.end)
        ttk.Label(w, textvariable=self.status, padding=6, wraplength=950).pack(fill="x")
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<Control-s>", lambda _: self.save())
        w.bind("<Control-z>", lambda _: self.history(False))
        w.bind("<Control-y>", lambda _: self.history(True))
        self.refresh()
        self.tick()

    @property
    def species(self):
        return self.slots[self.active.get()].get()

    @property
    def mode(self):
        return self.modes[self.active.get()].get()

    def select(self, i):
        self.active.set(i)
        self.refresh()

    def refresh(self):
        path = self.source.icon(self.species)
        custom = self.species in self.source.custom
        kind = "Custom icon" if custom else "Shared fallback (read-only until customised)"
        self.info.set(f"{self.species} — {self.mode}\n{kind}: {path.name}")
        self.create_button.configure(state="normal" if not custom and self.source.can_create else "disabled")
        macro = "vanilla_palette" if self.mode == "Normal" else "vanilla_shiny_palette"
        choices = [name for (kind, name) in self.source.presets if kind == macro]
        self.presets_box.configure(values=choices)
        self.preset.set("")
        self.redraw()

    def draw(self, canvas, pixels, frame, colors, scale, grid=False):
        canvas.delete("all")
        colors = ["#ffffff"] + [rgb_hex(c) for c in colors[1:]]
        for y in range(16):
            for x in range(16):
                index = pixels[frame * 256 + y * 16 + x]
                canvas.create_rectangle(x*scale, y*scale, (x+1)*scale, (y+1)*scale,
                                        fill=colors[index], outline="#aaaaaa" if grid else "",
                                        width=1 if grid else 0)

    def redraw_party(self):
        for i, canvas in enumerate(self.previews):
            name = self.slots[i].get()
            try:
                self.draw(canvas, self.source.load(self.source.icon(name)),
                          self.preview_frame if self.animate.get() else self.frame.get(),
                          self.source.colors(name, self.modes[i].get()), 3)
            except (OSError, ValueError):
                canvas.delete("all")
                canvas.create_text(24, 24, text="?", fill="#000000")

    def redraw_editor(self):
        colors = self.source.colors(self.species, self.mode)
        for i, button in enumerate(self.swatches):
            color = "#ffffff" if i == 0 else rgb_hex(colors[i])
            button.configure(bg=color, fg="#000000" if sum(colors[i]) > 45 or i == 0 else "#ffffff",
                             text=f"{i} {'✓' if self.brush.get() == i else ''}", relief="sunken" if self.brush.get() == i else "raised")
        try:
            self.draw(self.canvas, self.source.load(self.source.icon(self.species)),
                      self.frame.get(), colors, self.zoom, self.grid.get())
        except (OSError, ValueError) as exc:
            self.canvas.delete("all")
            self.status.set(str(exc))

    def redraw(self):
        self.redraw_editor()
        self.redraw_party()

    def tick(self):
        if self.animate.get():
            self.preview_frame ^= 1
            self.redraw_party()
        self.timer = self.w.after(420, self.tick)

    def choose_color(self, i):
        self.brush.set(i)
        self.redraw_editor()

    def create(self):
        try:
            self.source.create(self.species)
            self.status.set("New icon staged. Save all, then rebuild the game to register it.")
            self.refresh()
        except (OSError, ValueError) as exc:
            messagebox.showerror("Create icon", str(exc), parent=self.w)

    def editable(self):
        if self.species not in self.source.custom:
            self.status.set("Create a species-specific icon before editing its pixels.")
            return False
        return True

    def point(self, event):
        x, y = event.x // self.zoom, event.y // self.zoom
        if 0 <= x < 16 and 0 <= y < 16:
            return self.frame.get() * 256 + y * 16 + x
        return None

    def begin(self, event):
        point = self.point(event)
        if point is None:
            return
        try:
            path = self.source.icon(self.species)
            pixels = self.source.load(path)
        except (OSError, ValueError) as exc:
            self.status.set(str(exc))
            return
        if self.tool.get() == "Picker":
            self.choose_color(pixels[point])
            return
        if not self.editable():
            return
        self.stroke = (path, pixels)
        self.drag(event)

    def drag(self, event):
        if self.stroke is None:
            return
        point = self.point(event)
        if point is None:
            return
        path, _ = self.stroke
        pixels = bytearray(self.source.pixels[path])
        color = 0 if self.tool.get() == "Eraser" else self.brush.get()
        if self.tool.get() == "Fill":
            old = pixels[point]
            if old == color:
                return
            stack = [point]
            offset = self.frame.get() * 256
            while stack:
                p = stack.pop()
                if pixels[p] != old:
                    continue
                pixels[p] = color
                x, y = (p-offset) % 16, (p-offset) // 16
                for dx, dy in ((1,0),(-1,0),(0,1),(0,-1)):
                    if 0 <= x+dx < 16 and 0 <= y+dy < 16:
                        stack.append(p + dx + dy*16)
        else:
            pixels[point] = color
        self.source.pixels[path] = bytes(pixels)
        self.redraw()

    def end(self, _=None):
        if self.stroke:
            path, before = self.stroke
            self.record(("icon", path, before, self.source.pixels[path]))
            self.stroke = None

    def copy_frame(self):
        if not self.editable():
            return
        path = self.source.icon(self.species)
        try:
            before = self.source.load(path)
        except (OSError, ValueError) as exc:
            self.status.set(str(exc))
            return
        frame = before[self.frame.get()*256:self.frame.get()*256+256]
        after = frame * 2
        self.source.pixels[path] = after
        self.record(("icon", path, before, after))
        self.redraw()

    def edit_color(self):
        i = self.brush.get()
        if i == 0:
            self.status.set("Index 0 is transparent on party icons; choose index 1, 2 or 3.")
            return
        colors = list(self.source.colors(self.species, self.mode))
        chosen, _ = colorchooser.askcolor(rgb_hex(colors[i]), parent=self.w)
        if chosen is not None:
            colors[i] = tuple(round(v * 31 / 255) for v in chosen)
            self.change_palette(tuple(colors))

    def apply_preset(self):
        macro = "vanilla_palette" if self.mode == "Normal" else "vanilla_shiny_palette"
        values = self.source.presets.get((macro, self.preset.get()))
        if values:
            self.change_palette(tuple(values[i:i+3] for i in range(0, 12, 3)))

    def change_palette(self, colors):
        before = self.source.colors(self.species, self.mode)
        self.source.set_colors(self.species, self.mode, colors)
        self.record(("palette", (self.species, self.mode), before, colors))
        self.redraw()

    def record(self, item):
        if item[2] != item[3]:
            self.undo.append(item)
            self.redo.clear()

    def history(self, redo):
        stack, other = (self.redo, self.undo) if redo else (self.undo, self.redo)
        if not stack:
            return
        item = stack.pop()
        kind, key, before, after = item
        value = after if redo else before
        if kind == "icon":
            self.source.pixels[key] = value
        else:
            self.source.set_colors(*key, value)
        other.append(item)
        self.redraw()

    def save(self):
        try:
            self.end()
            count = self.source.save()
            self.status.set(f"Saved {count} source file(s). Rebuild your ROM to see changes in game.")
            return True
        except (OSError, ValueError) as exc:
            messagebox.showerror("Save party icons", str(exc), parent=self.w)
            return False

    def close(self):
        self.end()
        if self.source.changes():
            answer = messagebox.askyesnocancel("Unsaved party icons", "Save changes before closing?", parent=self.w)
            if answer is None or (answer and not self.save()):
                return
        if self.timer is not None:
            self.w.after_cancel(self.timer)
        self.w.destroy()
