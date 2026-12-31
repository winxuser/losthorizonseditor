"""Metatile workspace and tileset pixel editor."""

import re
import time
import tkinter as tk
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox, simpledialog, ttk

from PIL import Image, ImageTk

from . import theme
from .backup_dialog import clean_backups
from .graphics import read_sprite, source_tiles, sprite_png
from .map_data import (
    blockset_name,
    map_catalog,
    map_music_choices,
)
from .map_editor import MapEditor
from .map_palettes import (
    DEFAULT,
    LABELS,
    STAGES,
    render,
)
from .palette_data import RGBPaletteSource, rgb_sources, sgb_palette_entries
from .profiles import PROFILES, detect_profile, get_game, grouped_map_engine, map_operation_allowed
from .project_dialog import project_dialog
from .source_io import asm_lines, write_resize
from .theme import modal_grab, settings_menu
from .tilesets import Collision, Doc, TILESET_IDS, browser_index, browser_layout, collision_tint
from .unused_assets_dialog import open_cleanup
from .validation import validate_project


class App:

    def __init__(self, w, root):
        self.w = w
        self.root = root
        self.profile = detect_profile(root)
        self.doc = None
        self.block = self.cell = self.tile = self.bank = 0
        self.clip = None
        self.collision = None
        self.collision_view = tk.BooleanVar(value=False)
        self.name = tk.StringVar()
        self.map_preview = tk.StringVar(value="Base tileset")
        self.stage = tk.StringVar(value="Day")
        self.weather = tk.StringVar(value="Clear")
        self.pal = tk.IntVar()
        self.flags = [tk.BooleanVar() for _ in range(3)]
        self.mode = tk.StringVar(value="Paint")
        self.status = tk.StringVar()
        self.title = tk.StringVar()
        self.grid = tk.BooleanVar(value=True)
        w.title("Lost Horizons | Metatile Studio v0.0.29")
        w.geometry("1250x800")
        w.minsize(1050, 650)
        settings_menu(w, lambda: self.root)
        top = ttk.Frame(w, padding=8)
        top.pack(fill="x")
        ttk.Label(top, text="TILESET EDITOR" if isinstance(self, TilesetEditor) else "METATILE STUDIO", font=("TkDefaultFont", 16, "bold")).pack(side="left", padx=8)
        for label, fn in [
            ("Editors", self.close),
            ("Project", self.project),
            ("Validate", self.validate_dialog),
            ("Clean backups…", self.clean_backups),
            ("Save", self.save),
            ("Undo", lambda: self.history(False)),
            ("Redo", lambda: self.history(True))
        ]:
            ttk.Button(top, text=label, command=fn).pack(side="left", padx=3)
        self.combo = ttk.Combobox(top, textvariable=self.name, state="readonly", width=24)
        self.combo.pack(side="right")
        self.combo.bind("<<ComboboxSelected>>", self.switch)
        body = ttk.Panedwindow(w, orient="horizontal")
        body.pack(fill="both", expand=True, padx=8, pady=8)
        left, mid, right = [ttk.Frame(body, padding=8) for _ in range(3)]
        for f in (left, mid, right):
            body.add(f, weight=1)
        ttk.Label(left, text="METATILES  /  select a block").pack(anchor="w")
        actions = ttk.Frame(left)
        actions.pack(fill="x")
        self.creation_buttons = {}
        self.expansion_buttons = []
        for i, (label, fn) in enumerate([
            ("Add Block", lambda: self.add_block()),
            ("Delete", self.delete_block),
            ("Map Editor", self.map_editor),
            ("Usage", self.usage),
            ("New Map", self.new_map),
            ("New Outdoor", self.new_outdoor),
            ("Unused Assets…", lambda: open_cleanup(self)),
        ]):
            button = ttk.Button(actions, text=label, command=fn)
            button.grid(row=i // 2, column=i % 2, sticky="ew", padx=2, pady=2)
            if label in ("New Map", "New Outdoor"):
                self.creation_buttons["create_map_plan" if label == "New Map" else "region2_outdoor_plan"] = button
            elif label == "Add Block":
                self.expansion_buttons.append(button)
        for i in range(2):
            actions.columnconfigure(i, weight=1)
        self.capacity = tk.StringVar()
        ttk.Label(left, textvariable=self.capacity).pack(anchor="w")
        self.browser_zoom = tk.StringVar(value="2×")
        bz = ttk.Frame(left)
        bz.pack(fill="x")
        ttk.Label(bz, text="Block zoom").pack(side="left")
        z = ttk.Combobox(
            bz,
            textvariable=self.browser_zoom,
            values=["1×", "2×", "3×", "4×"],
            width=5,
            state="readonly"
        )
        z.pack(side="left", padx=4)
        z.bind("<<ComboboxSelected>>", lambda e: self.zoom_browser())
        wrap = ttk.Frame(left)
        wrap.pack(fill="both", expand=True)
        self.browser = tk.Canvas(wrap, bg=theme.BG, width=324, highlightthickness=0)
        sb = ttk.Scrollbar(wrap, command=self.browser.yview)
        self.browser.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.browser.pack(side="left", fill="both", expand=True)
        self.browser.bind("<Button-1>", self.pick_block)
        self.browser.bind("<Button-4>", lambda e: self.browser.yview_scroll(- 3, "units"))
        self.browser.bind("<Button-5>", lambda e: self.browser.yview_scroll(3, "units"))
        self.browser.bind("<Configure>", lambda e: self.resize_browser())
        ttk.Label(mid, textvariable=self.title, font=("TkDefaultFont", 12, "bold")).pack(anchor="w")
        self.edit = tk.Canvas(mid, width=320, height=320, bg=theme.BG, highlightthickness=0)
        self.edit.pack(pady=8)
        self.edit.bind("<Button-1>", self.paint)
        self.edit.bind("<Button-3>", self.sample)
        modes = ttk.Frame(mid)
        modes.pack(fill="x")
        self.attr_widgets = []
        for m in ("Paint", "Attributes", "Inspect"):
            widget = ttk.Radiobutton(modes, text=m, value=m, variable=self.mode)
            widget.pack(side="left")
            if m == "Attributes":
                self.attr_widgets.append(widget)
        ttk.Checkbutton(mid, text="Grid", variable=self.grid, command=self.draw_edit).pack(anchor="w")
        ttk.Checkbutton(
            mid,
            text="Collision overlay",
            variable=self.collision_view,
            command=self.redraw
        ).pack(anchor="w")
        bar = ttk.Frame(mid)
        bar.pack(fill="x", pady=5)
        for label, fn in [("Copy", self.copy), ("Paste", self.paste), ("Duplicate", self.duplicate)]:
            button = ttk.Button(bar, text=label, command=fn)
            button.pack(side="left", padx=2)
            if label == "Duplicate":
                self.expansion_buttons.append(button)
        ttk.Label(mid, text="PALETTE + ATTRIBUTES").pack(anchor="w")
        self.swatches = tk.Canvas(mid, width=320, height=96, bg=theme.PANEL, highlightthickness=0)
        self.swatches.pack()
        self.swatches.bind("<Button-1>", self.pick_palette)
        flags = ttk.Frame(mid)
        flags.pack(fill="x")
        for label, var in zip(("Flip X", "Flip Y", "Priority"), self.flags):
            widget = ttk.Checkbutton(flags, text=label, variable=var)
            widget.pack(side="left")
            self.attr_widgets.append(widget)
        widget = ttk.Button(mid, text="Apply attributes to selected cell", command=lambda: self.apply(False))
        widget.pack(pady=5, anchor="w")
        self.attr_widgets.append(widget)
        ttk.Label(right, text="GRAPHICS BANKS  /  select a tile").pack(anchor="w")
        self.stage_combo = st = ttk.Combobox(
            right,
            textvariable=self.stage,
            values=list(STAGES),
            state="readonly"
        )
        st.pack(fill="x", pady=5)
        st.bind("<<ComboboxSelected>>", lambda e: self.refresh_palette())
        self.weather_frame = ttk.Frame(right)
        ttk.Label(self.weather_frame, text="Weather tint preview").pack(anchor="w")
        self.weather_combo = ttk.Combobox(self.weather_frame, textvariable=self.weather, state="readonly", width=22)
        self.weather_combo.pack(fill="x")
        self.weather_combo.bind("<<ComboboxSelected>>", lambda e: self.refresh_palette())
        self.roof_label = ttk.Label(right, text="Map roof preview")
        self.roof_label.pack(anchor="w")
        self.preview_combo = ttk.Combobox(right, textvariable=self.map_preview, state="readonly")
        self.preview_combo.pack(fill="x", pady=3)
        self.preview_combo.bind("<<ComboboxSelected>>", lambda e: self.refresh_palette())
        self.banks = []
        self.bank_labels = []
        for b in range(2):
            label = ttk.Label(right, text=f"VRAM BANK {b}   |   96 tiles")
            label.pack(anchor="w")
            self.bank_labels.append(label)
            c = tk.Canvas(right, width=320, height=120, bg=theme.BG, highlightthickness=0)
            c.pack(pady=6)
            c.bind("<Button-1>", lambda e, b=b: self.pick_tile(e, b))
            self.banks.append(c)
        if isinstance(self, TilesetEditor):
            ttk.Button(right, text="Edit selected tile pixels…", command=self.edit_tile_pixels).pack(fill="x", pady=3)
        self.legacy_button = ttk.Button(
            right,
            text="Edit selected tile palette…",
            command=self.edit_legacy_palette
        )
        self.legacy_button.pack(fill="x")
        ttk.Button(right, text="Edit collision permissions…", command=self.edit_collision).pack(fill="x")
        ttk.Button(right, text="Import graphics PNG…", command=self.import_png).pack(fill="x", pady=5)
        ttk.Button(right, text="Reload graphics / palettes", command=self.reload).pack(fill="x")
        self.rgb_button = ttk.Button(right, text="Visual RGB palette editor…", command=self.rgb_editor)
        self.rgb_button.pack(fill="x")
        self.slot_button = ttk.Button(right, text="Assign map palette slots…", command=self.edit_palette_slots)
        ttk.Label(
            right,
            text="Left click: paint or inspect\nRight click: sample tile and attributes\nPink checker: unavailable or reserved tile",
            wraplength=300
        ).pack(anchor="w", pady=12)
        ttk.Label(w, textvariable=self.status, padding=8).pack(fill="x")
        for key, fn in [
            ("<Control-s>", self.save),
            ("<Control-z>", lambda: self.history(False)),
            ("<Control-y>", lambda: self.history(True)),
            ("<Control-c>", self.copy),
            ("<Control-v>", self.paste)
        ]:
            w.bind(key, lambda e, fn=fn: fn())
        w.protocol("WM_DELETE_WINDOW", self.close)
        self.setup()

    def setup(self):
        self.game = get_game(self.profile)
        for operation, button in self.creation_buttons.items():
            button.configure(state="normal" if map_operation_allowed(self.root, operation) else "disabled")
        for button in self.expansion_buttons:
            button.configure(state="normal" if self.game.FEATURES.can_expand_blocksets else "disabled")
        self.sgb_entries = sgb_palette_entries(self.root) if not self.game.FEATURES.edit_rgb else []
        self.legacy_button.configure(state="normal" if self.game.FEATURES.shared_tile_palettes else "disabled")
        self.rgb_button.configure(state="disabled" if not self.game.FEATURES.edit_rgb else "normal")
        self.slot_button.pack_forget()
        if self.game.FEATURES.edit_rgb and callable(getattr(self.game, "edit_map_palette_slots", None)):
            self.slot_button.pack(fill="x", after=self.rgb_button)
        self.stage_combo["values"] = self.stage_choices()
        self.stage.set(self.stage_choices()[0])
        self.weather_frame.pack_forget()
        self.weather.set("Clear")
        choices = self.weather_options()
        if choices:
            self.weather_combo["values"] = choices
            self.weather_frame.pack(fill="x", pady=3, before=self.roof_label)
        self.bank = 0
        self.tile = 0
        self.pal.set(0)
        self.mode.set("Paint")
        self.clip = None
        for widget in self.attr_widgets:
            widget.configure(state="normal" if self.game.FEATURES.tile_attributes else "disabled")
        for v in self.flags:
            v.set(False)
        self.w.title("Lost Horizons | Metatile Studio v0.0.29 | " + PROFILES[self.profile])
        self.bank_labels[1].configure(text="VRAM BANK 1   |   96 tiles" if self.game.FEATURES.tile_attributes else "VRAM BANK 1   |   unavailable")
        names = sorted(p.stem for p in (self.root / "gfx/blocksets").glob("*.bst") if not self.game.FEATURES.tile_attributes or p.with_suffix(".attr").exists())
        self.combo["values"] = names
        if names:
            self.name.set("overworld" if "overworld" in names else names[0])
            self.switch()
        else:
            self.status.set("Choose your red-spaceworld project folder.")

    def allow(self):
        if self.doc and self.doc.state() != self.doc.saved:
            a = messagebox.askyesnocancel("Unsaved edits", "Save edits before leaving?")
            if a is None:
                return False
            if a:
                return self.save()
        return True

    def close(self):
        if self.allow():
            self.w.destroy()

    def clean_backups(self):
        clean_backups(self.root, self.w, self.status)

    def validate_dialog(self):
        win = tk.Toplevel(self.w)
        win.title("Project validation")
        win.transient(self.w)
        win.geometry("1000x650")
        bar = ttk.Frame(win, padding=8)
        bar.pack(fill="x")
        status = tk.StringVar(value="Scanning saved project files...")
        ttk.Label(bar, textvariable=status, font=("TkDefaultFont", 12, "bold")).pack(side="left")
        mode = tk.StringVar(value="All")
        ttk.Combobox(
            bar,
            textvariable=mode,
            values=["All", "Error", "Warning"],
            state="readonly",
            width=10
        ).pack(side="right")
        search = tk.StringVar()
        ttk.Entry(bar, textvariable=search, width=24).pack(side="right", padx=6)
        ttk.Label(win, text="Read-only scan of saved files. Warnings may be intentional; custom assembly and shared files may require manual review.").pack(anchor="w", padx=8, pady=4)
        frame = ttk.Frame(win)
        frame.pack(fill="both", expand=True, padx=8)
        tree = ttk.Treeview(frame, columns=("level", "where", "detail"), show="headings")
        for key, label, width in (
            ("level", "Severity", 85),
            ("where", "Map / file", 190),
            ("detail", "Finding", 660)
        ):
            tree.heading(key, text=label)
            tree.column(key, width=width, stretch=key == "detail")
        tree.tag_configure("Error", foreground="#e15a5a")
        tree.tag_configure("Warning", foreground="#dca84b")
        scroll = ttk.Scrollbar(frame, command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        tree.pack(fill="both", expand=True)
        findings = []
        total = 0

        def filter_rows(* _):
            tree.delete(* tree.get_children())
            for item in findings:
                if mode.get() != "All" and item[0] != mode.get():
                    continue
                if search.get().lower() not in " ".join(item).lower():
                    continue
                tree.insert("", "end", values=item, tags=(item[0],))

        def scan():
            nonlocal findings, total
            status.set("Scanning saved project files...")
            win.update_idletasks()
            try:
                findings, total = validate_project(self.root, self.profile)
            except Exception as e:
                findings = [("Error", "Project", str(e))]
                total = 0
            status.set(f"{total} maps scanned | {sum(i[0]=='Error' for i in findings)} errors | {sum(i[0]=='Warning' for i in findings)} warnings")
            filter_rows()

        def report():
            return status.get() + "\n" + "\n".join(" | ".join(i) for i in findings)

        def copy():
            win.clipboard_clear()
            win.clipboard_append(report())

        def save_report():
            p = filedialog.asksaveasfilename(
                parent=win,
                defaultextension=".txt",
                filetypes=[("Text report", "*.txt")]
            )
            if p:
                try:
                    Path(p).write_text(report() + "\n")
                except OSError as e:
                    messagebox.showerror("Report", str(e), parent=win)

        def detail(event):
            item = tree.identify_row(event.y)
            if item:
                messagebox.showinfo("Finding", "\n".join(tree.item(item, "values")), parent=win)
        tree.bind("<Double-1>", detail)
        mode.trace_add("write", filter_rows)
        search.trace_add("write", filter_rows)
        bottom = ttk.Frame(win, padding=8)
        bottom.pack(fill="x")
        for title, fn in [
            ("Scan again", scan),
            ("Copy report", copy),
            ("Save report", save_report),
            ("Close", win.destroy)
        ]:
            ttk.Button(bottom, text=title, command=fn).pack(side="left", padx=4)
        scan()
        modal_grab(win)

    def project(self):
        if not self.allow():
            return
        choice = project_dialog(self.w, self.root)
        if choice:
            self.root, self.profile = choice
            self.doc = None
            self.setup()

    def switch(self, event=None):
        old = getattr(self, "loaded", "")
        if not self.allow():
            self.name.set(old)
            return
        n = self.name.get()
        try:
            self.doc = Doc(tuple(self.root / "gfx/blocksets" / (n + ext) for ext in self.game.FEATURES.blockset_extensions))
            self.loaded = n
            self.block = self.cell = 0
            self.update_preview_maps()
            self.reload()
        except Exception as e:
            self.name.set(old)
            messagebox.showerror("Open failed", str(e))

    def reload(self):
        if not self.doc:
            return
        try:
            self.tiles = [self.read_graphics_bank(bank) for bank in range(2)]
            try:
                self.collision = Collision(self.root, self.loaded)
            except(OSError, ValueError):
                self.collision = None
            self.refresh_palette()
        except Exception as e:
            messagebox.showerror("Graphics error", str(e))

    def update_preview_maps(self):
        try:
            names = [n for n, v in map_catalog(self.root).items() if v[3] == self.loaded]
        except(OSError, ValueError):
            names = []
        self.preview_combo["values"] = ["Base tileset"] + names
        self.map_preview.set("Base tileset")

    def stage_choices(self):
        return self.game.map_stages(self.root, self.sgb_entries)

    def weather_options(self):
        reader = getattr(self.game, "weather_choices", None)
        if reader:
            try:
                return reader(self.root)
            except (OSError, ValueError) as exc:
                self.status.set("Weather source: " + str(exc))
        return []

    def read_graphics_bank(self, bank):
        if bank not in (0, 1) or (bank == 1 and not self.game.FEATURES.tile_attributes):
            return []
        reader = getattr(self.game, "read_tileset_bank", None)
        if reader:
            return reader(self.root, self.loaded, bank)
        path = self.root / "gfx/tilesets" / (self.loaded + ("_bank1" if bank else "") + ".png")
        return source_tiles(path) if path.is_file() else []

    def preview_colors(self, stage, map_name=None, weather="Clear"):
        colors, source, self.legacy_attrs, self.legacy_ok = self.game.preview_map_colors(
            self.root, self.loaded, stage, map_name, self.sgb_entries
        )
        if weather != "Clear" and hasattr(self.game, "weather_colors"):
            colors, note = self.game.weather_colors(self.root, self.loaded, colors, weather, map_name=map_name)
            if note:
                source += " | " + note
        return colors, source

    def refresh_palette(self):
        if not self.doc:
            return
        try:
            self.colors, self.source = self.preview_colors(self.stage.get(), None if self.map_preview.get() == "Base tileset" else self.map_preview.get(), self.weather.get())
        except Exception as e:
            self.colors = [[tuple(bytes.fromhex(c)) for c in p.split()] for p in DEFAULT]
            self.source = "Illustrative palettes: " + str(e)
            messagebox.showwarning("Palette source", self.source)
        self.slot_labels = LABELS
        if hasattr(self.game, "map_slot_labels"):
            try:
                self.slot_labels = self.game.map_slot_labels(
                    self.root, self.loaded, None if self.map_preview.get() == "Base tileset" else self.map_preview.get())
            except (OSError, ValueError, KeyError, IndexError):
                pass
        self.redraw()

    def edit_palette_slots(self):
        if (not self.doc or not self.game.FEATURES.edit_rgb
                or not callable(getattr(self.game, "edit_map_palette_slots", None))):
            return
        root, name = self.root, self.loaded
        map_name = None if self.map_preview.get() == "Base tileset" else self.map_preview.get()
        try:
            self.game.edit_map_palette_slots(
                self.w, root, name, self.stage.get(), map_name, self.refresh_palette,
                sample=lambda colors: self.block_image(self.block, 4, colors, collision=False))
        except (OSError, ValueError, KeyError, IndexError) as exc:
            messagebox.showerror("Map palette slots", str(exc), parent=self.w)

    def rgb_editor(self):
        if not self.game.FEATURES.edit_rgb or not self.doc:
            return
        if hasattr(self.game, "sprite_palette_previews"):
            from .palette_editor import PaletteEditor
            win = tk.Toplevel(self.w)
            PaletteEditor(win, self.root)
            self.w.wait_window(win)
            self.refresh_palette()
            return
        sources = rgb_sources(self.root, self.profile)
        if not sources:
            messagebox.showinfo("RGB palettes", "No recognised source palette files.")
            return
        win = tk.Toplevel(self.w)
        win.title("Visual RGB palette editor")
        win.transient(self.w)
        win.geometry("720x520")
        ttk.Label(
            win,
            text="Source palettes • shared colours, not tile assignments",
            font=("TkDefaultFont", 13, "bold")
        ).pack(pady=8)
        filevar = tk.StringVar()
        groupvar = tk.StringVar()
        status = tk.StringVar()
        files = ttk.Combobox(win, textvariable=filevar, state="readonly", values=[str(p.relative_to(self.root)) for p, _ in sources])
        files.pack(fill="x", padx=12)
        groups = ttk.Combobox(win, textvariable=groupvar, state="readonly")
        groups.pack(fill="x", padx=12, pady=6)
        sw = tk.Canvas(win, width=640, height=100, bg=theme.BG, highlightthickness=0)
        sw.pack()
        preview = tk.Canvas(win, width=320, height=160, bg=theme.BG, highlightthickness=0)
        preview.pack(pady=5)
        ttk.Label(win, textvariable=status, wraplength=680).pack(padx=10)
        state = {"doc": None, "file": 0, "group": 0}
        refs = []

        def dirty():
            return state["doc"] is not None and state["doc"].colors != state["doc"].original

        def draw():
            sw.delete("all")
            preview.delete("all")
            refs.clear()
            doc = state["doc"]
            if not doc:
                return
            ids = doc.groups[state["group"]]
            cols = [tuple(v * 255 // 31 for v in doc.colors[i]) for i in ids]
            for j, (i, col) in enumerate(zip(ids, cols)):
                x = j * 160
                sw.create_rectangle(x + 6, 5, x + 154, 69, fill="#%02x%02x%02x" % col, outline=theme.INK)
                sw.create_text(x + 80, 83, text="RGB " + ",".join(map(str, doc.colors[i])), fill=theme.INK, tags=("theme_text",))
            pal = cols if len(cols) == 4 else [self.colors[6][0], * cols, self.colors[6][3]]
            for j in range(16):
                k = self.block * 16 + j
                t = self.doc.t[k]
                a = self.display_attr(t, self.doc.a[k]) & 0xf8
                self.img(
                    preview,
                    render(self.tiles, t, a, [pal] * 8, 4),
                    j % 4 * 32 + 96,
                    j // 4 * 32 + 16,
                    refs
                )
            status.set(("Unsaved • " if dirty() else "") + "Click a colour to edit. Sample block uses selected palette only. Changes affect all references to this source palette.")

        def load(i):
            try:
                path, kind = sources[i]
                if hasattr(self.game, "map_palette_document") and path.name.startswith("map_palettes"):
                    doc = self.game.map_palette_document(self.root, path)
                else:
                    doc = RGBPaletteSource(path, kind)
            except(OSError, ValueError) as exc:
                messagebox.showerror("Palette source", str(exc), parent=win)
                files.current(state["file"])
                return
            state.update(doc=doc, file=i, group=0)
            files.current(i)
            groups["values"] = [f"{j:02X} | {name or 'Palette'}" for j, name in enumerate(doc.names)]
            groups.current(0)
            draw()

        def save():
            doc = state["doc"]
            if not dirty():
                return True
            if not messagebox.askyesno(
                "Save shared RGB colours",
                "Save palette changes to " + doc.path.name + "? All uses of these colours will change. A backup will be created.",
                parent=win
            ):
                return False
            try:
                doc.save()
                load(state["file"])
                if not self.game.FEATURES.edit_rgb:
                    self.sgb_entries = sgb_palette_entries(self.root)
                    self.stage_combo["values"] = self.stage_choices()
                self.refresh_palette()
                return True
            except(OSError, ValueError) as exc:
                messagebox.showerror("Save palette", str(exc), parent=win)
                return False

        def allow():
            if not dirty():
                return True
            choice = messagebox.askyesnocancel(
                "Unsaved palette",
                "Save RGB changes before leaving?",
                parent=win
            )
            return False if choice is None else save() if choice else True

        def switch(event):
            i = files.current()
            if allow():
                load(i)
            else:
                files.current(state["file"])

        def group(event):
            state["group"] = groups.current()
            draw()

        def pick(event):
            doc = state["doc"]
            if not doc:
                return
            j = event.x // 160
            ids = doc.groups[state["group"]]
            if not 0 <= j < len(ids):
                return
            i = ids[j]
            initial = tuple(v * 255 // 31 for v in doc.colors[i])
            rgb, _ = colorchooser.askcolor("#%02x%02x%02x" % initial, parent=win)
            if rgb is not None:
                doc.colors[i] = tuple(round(v * 31 / 255) for v in rgb)
                draw()

        def close():
            if allow():
                win.destroy()
        files.bind("<<ComboboxSelected>>", switch)
        groups.bind("<<ComboboxSelected>>", group)
        sw.bind("<Button-1>", pick)
        buttons = ttk.Frame(win)
        buttons.pack(fill="x", padx=12, pady=8)
        ttk.Button(buttons, text="Save RGB changes", command=save).pack(side="left")
        ttk.Button(
            buttons,
            text="Reset unsaved changes",
            command=lambda: (setattr(state["doc"], "colors", state["doc"].original[:]), draw()) if state["doc"] else None
        ).pack(side="left", padx=6)
        ttk.Button(buttons, text="Close", command=close).pack(side="right")
        win.protocol("WM_DELETE_WINDOW", close)
        load(0)
        modal_grab(win)

    def edit_collision(self):
        if not self.doc:
            return
        try:
            doc = Collision(self.root, self.loaded)
        except(OSError, ValueError) as e:
            messagebox.showerror("Collision unavailable", str(e))
            return
        win = tk.Toplevel(self.w)
        win.title("Collision permissions | " + self.loaded)
        win.transient(self.w)
        selected = set(doc.tiles)
        bank = tk.IntVar(value=0)
        refs = []
        ttk.Label(win, text="Shared by: " + ", ".join(doc.aliases)).pack(anchor="w", padx=8)
        ttk.Label(win, text="Click a tile to toggle. Green = walkable, red = solid. Both banks share IDs.").pack(padx=8, pady=4)
        row = ttk.Frame(win)
        row.pack(fill="x")
        canvas = tk.Canvas(win, width=16 * 44, height=6 * 58, bg=theme.BG, highlightthickness=0)
        canvas.pack(padx=8)

        def draw():
            canvas.delete("all")
            refs.clear()
            for i in range(96):
                x = i % 16 * 44
                y = i // 16 * 58
                self.img(
                    canvas,
                    render(self.tiles, i, self.pal.get() | (bank.get() << 3), self.colors, 5),
                    x + 2,
                    y + 2,
                    refs
                )
                c = "#55d889" if i in selected else "#ed6666"
                canvas.create_rectangle(x + 1, y + 1, x + 43, y + 43, outline=c, width=3)
                canvas.create_text(x + 22, y + 51, text=f"{i:02X}", fill=c)

        def toggle(e):
            i = (e.y // 58) * 16 + e.x // 44
            if 0 <= e.x < 16 * 44 and 0 <= e.y < 6 * 58 and 0 <= i < 96:
                selected.symmetric_difference_update({i})
                draw()

        def save():
            try:
                doc.save(selected)
                self.collision = doc
                self.redraw()
                win.destroy()
            except(OSError, ValueError) as e:
                messagebox.showerror("Collision save failed", str(e), parent=win)
        for b in ((0, 1) if self.game.FEATURES.tile_attributes else (0,)):
            ttk.Radiobutton(
                row,
                text=f"Bank {b}",
                variable=bank,
                value=b,
                command=draw
            ).pack(side="left", padx=6)
        buttons = ttk.Frame(win)
        buttons.pack(fill="x", padx=8, pady=8)
        ttk.Button(buttons, text="Save collision list", command=save).pack(side="left")
        ttk.Button(buttons, text="Cancel", command=win.destroy).pack(side="right")
        canvas.bind("<Button-1>", toggle)
        draw()
        modal_grab(win)

    def brush(self):
        return self.pal.get() | (self.bank << 3) | sum(v.get() * b for v, b in zip(self.flags, (32, 64, 128)))

    def img(self, c, im, x, y, refs):
        p = ImageTk.PhotoImage(im)
        refs.append(p)
        c.create_image(x, y, image=p, anchor="nw")

    def display_attr(self, t, a=0):
        if self.game.FEATURES.tile_attributes:
            return a
        if self.game.FEATURES.shared_tile_palettes:
            return self.legacy_attrs[t] if t < len(self.legacy_attrs) else 0
        return 0

    def block_image(self, b, s, colors=None, collision=None):
        im = Image.new("RGB", (32 * s, 32 * s))
        for i in range(16):
            k = b * 16 + i
            im.paste(render(
                self.tiles,
                self.doc.t[k],
                self.display_attr(self.doc.t[k], self.doc.a[k]),
                self.colors if colors is None else colors,
                s
            ), (i % 4 * 8 * s, i // 4 * 8 * s))
        if collision is None:
            collision = self.collision_view.get()
        if collision and self.collision:
            im = collision_tint(im, self.doc.t[b * 16:b * 16 + 16], self.collision.tiles, s)
        return im

    def redraw(self):
        if self.doc:
            self.draw_browser()
            self.draw_edit()
            self.draw_banks()

    def resize_browser(self):
        if self.doc and hasattr(self, "browser_geometry"):
            if browser_layout(self.browser.winfo_width(), int(self.browser_zoom.get()[0])) != self.browser_geometry:
                self.zoom_browser()

    def zoom_browser(self):
        if not self.doc:
            return
        self.draw_browser()
        _, _, row, cols = self.browser_geometry
        n = len(self.doc.t) // 16
        self.browser.yview_moveto((self.block // cols) / max(1, (n + cols - 1) // cols))

    def draw_browser(self):
        c = self.browser
        pos = c.yview()[0]
        c.delete("all")
        self.br = []
        n = len(self.doc.t) // 16
        scale = int(self.browser_zoom.get()[0])
        size, pitch, row, cols = self.browser_geometry = browser_layout(c.winfo_width() if c.winfo_width() > 1 else 324, scale)
        self.capacity.set(f"{n}/256 blocks | {256-n} free")
        for b in range(n):
            x = b % cols * pitch + 4
            y = b // cols * row + 4
            self.img(c, self.block_image(b, scale), x, y, self.br)
            c.create_rectangle(
                x - 2,
                y - 2,
                x + size + 1,
                y + size + 1,
                outline=theme.ACCENT if b == self.block else "#566070",
                tags=("theme_accent",) if b == self.block else (),
                width=2
            )
            c.create_text(x + size // 2, y + size + 10, text=f"{b:02X}", fill=theme.INK, tags=("theme_text",))
        c.configure(scrollregion=(0, 0, max(c.winfo_width(), pitch), ((n + cols - 1) // cols) * row))
        c.yview_moveto(pos)

    def draw_edit(self):
        if not self.doc:
            return
        c = self.edit
        c.delete("all")
        self.er = []
        self.img(c, self.block_image(self.block, 10), 0, 0, self.er)
        if self.grid.get():
            for i in range(1, 4):
                c.create_line(i * 80, 0, i * 80, 320, fill="#777")
                c.create_line(0, i * 80, 320, i * 80, fill="#777")
        x = self.cell % 4 * 80
        y = self.cell // 4 * 80
        c.create_rectangle(x + 1, y + 1, x + 79, y + 79, outline=theme.ACCENT, tags=("theme_accent",), width=3)
        k = self.block * 16 + self.cell
        self.title.set(f"BLOCK {self.block:02X} | CELL {self.cell:X} | TILE {self.doc.t[k]:02X}\nBANK {(self.doc.a[k]>>3)&1} | {getattr(self, 'slot_labels', LABELS)[self.doc.a[k]&7]} | ATTR {self.doc.a[k]:02X}")
        if not self.game.FEATURES.tile_attributes:
            self.title.set(f"BLOCK {self.block:02X} | CELL {self.cell:X} | TILE {self.doc.t[k]:02X}\n" + ("Shared tile palette" if self.game.FEATURES.shared_tile_palettes else "DMG / SGB preview"))
        self.status.set(f"{self.loaded} | {len(self.doc.t)//16}/256 allocated blocks | {'Unsaved' if self.doc.state()!=self.doc.saved else 'Saved'} | {self.source}")

    def draw_banks(self):
        if not self.doc:
            return
        self.gr = []
        p = self.pal.get()
        for b, c in enumerate(self.banks):
            c.delete("all")
            if b and not self.game.FEATURES.tile_attributes:
                continue
            self.bank_labels[b].configure(text=f"VRAM BANK {b}   |   {len(self.tiles[b])}/96 preview tiles")
            for i in range(96):
                x = i % 16 * 20
                y = i // 16 * 20
                self.img(
                    c,
                    render(self.tiles, i, self.display_attr(i, p | (b << 3)), self.colors, 2),
                    x + 2,
                    y + 2,
                    self.gr
                )
                if b == self.bank and i == self.tile:
                    c.create_rectangle(x, y, x + 19, y + 19, outline=theme.ACCENT, tags=("theme_accent",), width=2)
        c = self.swatches
        c.delete("all")
        for i, pal in enumerate(self.colors):
            x = i % 4 * 80
            y = i // 4 * 48
            for j, col in enumerate(pal):
                c.create_rectangle(
                    x + j * 19,
                    y,
                    x + j * 19 + 19,
                    y + 23,
                    fill="#%02x%02x%02x" % col,
                    outline=""
                )
            c.create_text(x + 38, y + 35, text=f"{i} {getattr(self, 'slot_labels', LABELS)[i]}", fill=theme.INK, tags=("theme_text",))
            if i == p:
                c.create_rectangle(x, y, x + 78, y + 47, outline=theme.ACCENT, tags=("theme_accent",), width=2)

    def pick_block(self, e):
        if not self.doc:
            return
        _, pitch, row, cols = self.browser_geometry
        b = browser_index(
            self.browser.canvasx(e.x),
            self.browser.canvasy(e.y),
            pitch,
            row,
            cols,
            len(self.doc.t) // 16
        )
        if b is not None:
            self.block = b
            self.cell = 0
            self.draw_browser()
            self.draw_edit()

    def pick_tile(self, e, b):
        i = e.y // 20 * 16 + e.x // 20
        if self.doc and 0 <= i < 96 and (b == 0 or self.game.FEATURES.tile_attributes):
            self.tile = i
            self.bank = b
            self.draw_banks()

    def edit_legacy_palette(self):
        if not self.doc or not self.game.FEATURES.shared_tile_palettes or not getattr(self, "legacy_ok", False):
            return
        if self.tile >= len(self.legacy_attrs):
            messagebox.showwarning("Palette", "This tile has no explicit palette entry.")
            return
        try:
            path, aliases = self.game.legacy_palette_path(self.root, self.loaded)
            value = simpledialog.askinteger("Shared tile palette", f"Tile {self.tile:02X} | {path.name}\nShared by: {', '.join(aliases)}\n" + " / ".join(f"{i} {label}" for i, label in enumerate(LABELS)), initialvalue=self.legacy_attrs[self.tile], minvalue=0, maxvalue=7, parent=self.w)
            if value is None:
                return
            if not messagebox.askyesno(
                "Shared palette",
                "This updates every use of this tile in the listed tilesets. Save palette change now?",
                parent=self.w
            ):
                return
            self.game.change_legacy_palette(self.root, self.loaded, self.tile, value)
            self.refresh_palette()
        except(OSError, ValueError, KeyError, IndexError) as exc:
            messagebox.showerror("Palette", str(exc), parent=self.w)

    def pick_palette(self, e):
        p = e.y // 48 * 4 + e.x // 80
        if self.doc and self.game.FEATURES.tile_attributes and 0 <= p < 8:
            self.pal.set(p)
            self.draw_banks()

    def select_cell(self, e):
        self.cell = min(3, max(0, e.y // 80)) * 4 + min(3, max(0, e.x // 80))

    def sample(self, e):
        if not self.doc:
            return
        self.select_cell(e)
        k = self.block * 16 + self.cell
        a = self.doc.a[k]
        self.tile = self.doc.t[k]
        self.bank = (a >> 3) & 1
        self.pal.set(a & 7)
        for v, b in zip(self.flags, (32, 64, 128)):
            v.set(bool(a & b))
        self.draw_edit()
        self.draw_banks()

    def paint(self, e):
        if not self.doc:
            return
        self.select_cell(e)
        if self.mode.get() == "Inspect":
            self.sample(e)
        else:
            self.apply(self.mode.get() == "Paint")

    def apply(self, paint):
        if not self.doc:
            return
        if not self.game.FEATURES.tile_attributes and not paint:
            self.status.set("This project has no per-cell attributes.")
            return
        k = self.block * 16 + self.cell
        t = self.tile if paint else self.doc.t[k]
        bank = self.bank if paint else (self.doc.a[k] >> 3) & 1
        if not self.game.FEATURES.tile_attributes:
            bank = 0
        if not 0 <= bank < len(self.tiles) or not 0 <= t < min(96, len(self.tiles[bank])):
            messagebox.showwarning("Unavailable tile", "Select valid graphics first.")
            return

        def fn():
            if paint:
                self.doc.t[k] = t
            if self.game.FEATURES.tile_attributes:
                self.doc.a[k] = (self.doc.a[k] & 16) | (self.brush() & ~8) | (bank << 3)
        self.doc.change(fn)
        self.redraw()

    def copy(self):
        if self.doc:
            k = self.block * 16
            self.clip = (self.loaded, bytes(self.doc.t[k:k + 16]), bytes(self.doc.a[k:k + 16]))
            self.status.set(f"Copied block {self.block:02X}")

    def paste(self):
        if not self.doc or not self.clip:
            return
        if self.clip[0] != self.loaded and not messagebox.askyesno("Different tileset", "Graphics IDs may differ. Paste anyway?"):
            return
        k = self.block * 16

        def fn():
            self.doc.t[k:k + 16] = self.clip[1]
            if self.game.FEATURES.tile_attributes:
                self.doc.a[k:k + 16] = self.clip[2]
        self.doc.change(fn)
        self.redraw()

    def add_block(self, source=None):
        if not self.doc:
            return
        if not self.game.FEATURES.can_expand_blocksets:
            messagebox.showwarning("Block count", "Expansion is not yet validated for this engine.")
            return
        try:
            self.block = self.doc.append(source)
        except ValueError as e:
            messagebox.showwarning("Cannot add block", str(e))
            return
        self.cell = 0
        self.redraw()
        self.browser.yview_moveto(1)

    def duplicate(self):
        if self.doc:
            self.add_block(self.block)

    def history(self, redo):
        if self.doc:
            self.doc.history(redo)
            self.block = min(self.block, len(self.doc.t) // 16 - 1)
            self.redraw()

    def block_references(self, ids):
        ids = set(ids)
        catalog = map_catalog(self.root)
        known = {v[0].resolve(): v[3] for v in catalog.values()}
        refs = []
        # Unknown/shared layout files are conservatively scanned as well.
        for p in sorted((self.root / "maps").glob("*.blk")):
            ts = known.get(p.resolve())
            if ts is not None and ts != self.loaded:
                continue
            data = p.read_bytes()
            for b in sorted(ids):
                count = data.count(b)
                if count:
                    refs.append(f"{p.stem}: {b:02X} ({count})" + (" [unknown tileset]" if ts is None else ""))
        # Inspect borders even for maps without their own .blk file.
        for p in sorted((self.root / "data/maps/headers").glob("*.asm")):
            for line in asm_lines(p):
                m = re.match(r"map_header\s+(\w+)\s*,\s*(\w+)\s*,\s*(\w+)", line)
                if not m:
                    continue
                name, constant, ts = m.groups()
                if ts in TILESET_IDS and blockset_name(self.root, ts) != self.loaded:
                    continue
                obj = self.root / "data/maps/objects" / (name + ".asm")
                if not obj.exists():
                    refs.append(f"{name}: cannot verify border (object file missing)")
                    continue
                lines = asm_lines(obj)
                for i, line in enumerate(lines):
                    if re.fullmatch(re.escape(name) + r"_Object::?", line):
                        value = re.fullmatch(r"db\s+(\$[0-9a-fA-F]+|[0-9]+)", lines[i + 1] if i + 1 < len(lines) else "")
                        if not value:
                            refs.append(f"{name}: cannot verify border expression")
                        elif int(value[1].replace("$", "0x"), 0) in ids:
                            refs.append(f"{name}: border block {int(value[1].replace('$','0x'),0):02X}")
                        break
                else:
                    refs.append(f"{name}: cannot locate border")
        return refs

    def delete_block(self):
        if not self.doc:
            return
        b = self.block
        n = len(self.doc.t) // 16
        try:
            refs = self.block_references([b])
        except Exception as e:
            messagebox.showerror("Usage check failed", str(e))
            return
        if refs:
            messagebox.showwarning("Block in use", "Replace references before deleting or clearing this block:\n" + "\n".join(refs[:20]))
            return
        if b == n - 1 and n > 1 and self.game.FEATURES.resize_blocksets:
            if not messagebox.askyesno("Delete block", f"Remove block {b:02X} from the blockset" + (" and attribute file" if self.game.FEATURES.tile_attributes else "") + "? Other IDs stay unchanged. Script references are not checked."):
                return
            self.doc.delete_last(b)
            self.block = b - 1
        else:
            if not messagebox.askyesno("Clear block", f"Block {b:02X} cannot be physically removed without renumbering later IDs (or leaving an empty blockset). Clear its tiles and attributes instead? The slot remains allocated and can be reused. Script references are not checked."):
                return
            self.doc.clear_block(b)
        self.cell = 0
        self.redraw()

    def usage(self):
        if not self.doc:
            return
        try:
            catalog = map_catalog(self.root)
            lines = self.block_references([self.block])
            messagebox.showinfo("Map usage", f"Block {self.block:02X} in {self.loaded}\n" + "\n".join(lines or ["No occurrences in recognised map files."]) + "\nScript references are not scanned.")
        except Exception as e:
            messagebox.showerror("Usage failed", str(e))

    def new_outdoor(self):
        if not map_operation_allowed(self.root, "region2_outdoor_plan"):
            return
        if not grouped_map_engine(self.root):
            messagebox.showinfo("New outdoor map", "Outdoor creation is not supported for this map engine yet.")
            return
        if not self.doc or not self.save():
            return
        try:
            index = self.game.region2_outdoor_count(self.root)
            music = map_music_choices(self.root)
            sprites = self.game.outdoor_sprite_sets(self.root)
            if not music or not sprites:
                raise ValueError("No music or sprite sets found.")
        except(OSError, ValueError, KeyError) as e:
            messagebox.showerror("New outdoor map", str(e), parent=self.w)
            return
        win = tk.Toplevel(self.w)
        win.title("Create Region 2 outdoor map")
        win.transient(self.w)
        form = ttk.Frame(win, padding=16)
        form.pack(fill="both", expand=True)
        ttk.Label(
            form,
            text=f"NEW REGION 2 OUTDOOR MAP  |  ID ${index:02X}",
            font=("TkDefaultFont", 13, "bold")
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=8)
        choices = [t for t in TILESET_IDS if blockset_name(self.root, t) == self.loaded]
        fields = [
            ("Map name", "RyukaTown", None),
            ("Map constant", "RYUKA_TOWN", None),
            ("Display name", "RYUKA TOWN", None),
            ("Width (blocks)", "10", None),
            ("Height (blocks)", "9", None),
            ("Tileset", choices[0], choices),
            ("Fill block (hex)", f"{self.block:02X}", None),
            ("Border block (hex)", f"{self.block:02X}", None),
            ("Music", music[0], music),
            ("Town map X", "10", None),
            ("Town map Y", "12", None),
            ("Outdoor sprite set", sprites[0], sprites)
        ]
        variables = []
        for row, (label, value, options) in enumerate(fields, 1):
            v = tk.StringVar(value=value)
            variables.append(v)
            ttk.Label(form, text=label).grid(row=row, column=0, sticky="w", padx=4, pady=3)
            widget = ttk.Combobox(
                form,
                textvariable=v,
                values=options,
                state="readonly",
                width=38
            ) if options else ttk.Entry(form, textvariable=v, width=40)
            widget.grid(row=row, column=1, sticky="ew", padx=4, pady=3)
        ttk.Label(
            form,
            text="Adds to Ryuka only. Uses default Pallet roof colours.\nNo wild encounters, connections or fly destinations are created.",
            justify="left"
        ).grid(row=13, column=0, columnspan=2, sticky="w", pady=8)

        def create():
            try:
                n, c, d, w, h, t, f, b, m, x, y, s = [v.get().strip() for v in variables]
                i, changes = self.game.region2_outdoor_plan(
                    self.root,
                    n,
                    c,
                    int(w),
                    int(h),
                    t,
                    int(f, 16),
                    int(b, 16),
                    m,
                    d,
                    int(x),
                    int(y),
                    s
                )
                if not messagebox.askyesno(
                    "Create outdoor map",
                    f"Create {n} in Region 2 (ID ${i:02X}) and update {len(changes)} source files?",
                    parent=win
                ):
                    return
                write_resize(changes)
            except Exception as e:
                messagebox.showerror("Creation failed", str(e), parent=win)
                return
            win.destroy()
            self.update_preview_maps()
            messagebox.showinfo(
                "Map created",
                f"{n} (Region 2 ID ${i:02X}) created. Build and verify before linking.",
                parent=self.w
            )
            catalog = {k: v for k, v in map_catalog(self.root).items() if k == n}
            if catalog:
                MapEditor(self, catalog)
        ttk.Button(form, text="Create map", command=create).grid(row=14, column=1, sticky="e")
        ttk.Button(form, text="Cancel", command=win.destroy).grid(row=14, column=0, sticky="w")
        modal_grab(win)

    def new_map(self):
        if not map_operation_allowed(self.root, "create_map_plan"):
            return
        if not self.doc:
            return
        if not self.save():
            return
        try:
            locations = self.game.indoor_locations(self.root)
            music = map_music_choices(self.root)
            if not locations or not music:
                raise ValueError("No supported location or music entries found.")
        except Exception as e:
            messagebox.showerror("New map", str(e))
            return
        win = tk.Toplevel(self.w)
        win.title("Create interior map")
        win.transient(self.w)
        form = ttk.Frame(win, padding=16)
        form.pack(fill="both", expand=True)
        ttk.Label(
            form,
            text="NEW INTERIOR MAP",
            font=("TkDefaultFont", 15, "bold")
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=8)
        choices = [t for t in TILESET_IDS if blockset_name(self.root, t) == self.loaded]
        fields = [
            ("Map name", "NewInterior", None), ("Map constant", "NEW_INTERIOR", None),
            ("Width (blocks)", "5", None), ("Height (blocks)", "4", None),
            ("Tileset", choices[0], choices), ("Fill block (hex)", f"{self.block:02X}", None),
            ("Border block (hex)", f"{self.block:02X}", None),
            ("Music", music[0], music), ("Town map location", next(iter(locations)), list(locations))]
        variables = []
        for row, (label, value, options) in enumerate(fields, 1):
            v = tk.StringVar(value=value)
            variables.append(v)
            ttk.Label(form, text=label).grid(row=row, column=0, sticky="w", padx=4, pady=4)
            widget = ttk.Combobox(
                form,
                textvariable=v,
                values=options,
                state="readonly",
                width=38
            ) if options else ttk.Entry(form, textvariable=v, width=40)
            widget.grid(row=row, column=1, sticky="ew", padx=4, pady=4)
        ttk.Label(
            form,
            text="Appends a new map ID; existing IDs are preserved.\nNo entrance or exit warps are created. Backups are saved.",
            justify="left"
        ).grid(row=10, column=0, columnspan=2, sticky="w", pady=10)

        def create():
            try:
                n, c, w, h, t, f, b, m, l = [v.get().strip() for v in variables]
                index, changes = self.game.create_map_plan(
                    self.root,
                    n,
                    c,
                    int(w),
                    int(h),
                    t,
                    int(f, 16),
                    int(b, 16),
                    m,
                    l
                )
                if not messagebox.askyesno(
                    "Create map",
                    f"Create {n} (ID ${index:02X}) and update {len(changes)} source files?",
                    parent=win
                ):
                    return
                write_resize(changes)
            except Exception as e:
                messagebox.showerror("Creation failed", str(e), parent=win)
                return
            win.destroy()
            self.update_preview_maps()
            messagebox.showinfo(
                "Map created",
                f"{n} (ID ${index:02X}) created. Build your project to verify it before linking warps.",
                parent=self.w
            )
            catalog = {k: v for k, v in map_catalog(self.root).items() if k == n}
            if catalog:
                MapEditor(self, catalog)
        ttk.Button(form, text="Create map", command=create).grid(row=11, column=1, sticky="e")
        ttk.Button(form, text="Cancel", command=win.destroy).grid(row=11, column=0, sticky="w")
        modal_grab(win)

    def map_editor(self, *, standalone=False):
        if not self.doc:
            return
        if not self.save():
            return
        try:
            catalog = map_catalog(self.root)
        except Exception as e:
            messagebox.showerror("Maps", str(e))
            return
        if not catalog:
            messagebox.showinfo("Maps", "No recognised maps in this project.")
            return
        return MapEditor(self, catalog, standalone=standalone)

    def save(self):
        if not self.doc:
            return True
        try:
            if self.doc.state() != self.doc.saved:
                old = len(self.doc.saved[0]) // 16
                new = len(self.doc.t) // 16
                if new > old and not self.game.FEATURES.can_expand_blocksets:
                    raise ValueError("Blockset expansion is not supported by this engine.")
                if new < old:
                    if not self.game.FEATURES.resize_blocksets:
                        raise ValueError("Blockset shrinking is not supported by this engine.")
                    refs = self.block_references(range(new, old))
                    if refs:
                        raise ValueError("Cannot shrink blockset; map references remain:\n" + "\n".join(refs[:20]))
                self.doc.save()
            self.draw_edit()
            return True
        except Exception as e:
            messagebox.showerror("Save failed", str(e))
            return False

    def import_png(self):
        if not self.doc:
            return
        b = simpledialog.askinteger(
            "Bank",
            "Graphics bank (0 or 1)",
            minvalue=0,
            maxvalue=1
        ) if self.game.FEATURES.tile_attributes else 0
        if b is None:
            return
        f = filedialog.askopenfilename(filetypes=[("PNG", "*.png")])
        if not f:
            return
        target = self.root / "gfx/tilesets" / (self.loaded + ("_bank1" if b else "") + ".png")
        out = target.with_suffix(".2bpp")
        try:
            im = Image.open(f)
            im.load()
            if im.size != (128, 48) or not im.convert("RGB").getcolors(4):
                raise ValueError("Use a 128 × 48 PNG with at most four colours.")
            note = ""
            if resolver := getattr(self.game, "tile_source", None):
                shared, _ = resolver(self.root, self.loaded, b, 3)
                if shared != target:
                    note = "\nTile $03 still uses the shared flower frame."
            if not messagebox.askyesno("Import graphics", f"Replace {target.name}? A backup will be created." + note):
                return
            originals = {p: p.read_bytes() if p.exists() else None for p in (target,)}
            stamp = str(time.time_ns())
            for p, d in originals.items():
                if d is not None:
                    p.with_name(p.name + "." + stamp + ".bak").write_bytes(d)
            try:
                im.save(target)
                source_tiles(target)
            except Exception:
                for p, d in originals.items():
                    if d is None:
                        p.unlink(missing_ok=True)
                    else:
                        p.write_bytes(d)
                raise
            self.reload()
        except Exception as e:
            messagebox.showerror("Import failed", str(e))


class TilesetEditor(App):
    """The existing metatile workspace, with a source PNG pixel editor."""

    def __init__(self, w, root):
        super().__init__(w, root)

    def setup(self):
        super().setup()
        self.w.title("Lost Horizons | Tileset Editor v0.0.29 | " + PROFILES[self.profile])

    def edit_tile_pixels(self):
        if not self.doc:
            return
        bank, tile = self.bank, self.tile
        if bank not in (0, 1) or (bank and not self.game.FEATURES.tile_attributes):
            return
        path = self.root / "gfx/tilesets" / (self.loaded + ("_bank1" if bank else "") + ".png")
        source_tile = tile
        try:
            if resolver := getattr(self.game, "tile_source", None):
                path, source_tile = resolver(self.root, self.loaded, bank, tile)
            if source_tile != tile and not messagebox.askyesno(
                "Shared flower graphics", "This tile uses the shared flower frame. Edit it for every tileset that uses it?",
                parent=self.w
            ):
                return
            if path.is_symlink() or not path.resolve().is_relative_to(self.root.resolve()):
                raise ValueError("Unsafe graphics source path.")
            raw = path.read_bytes()
            width, height, original = read_sprite(raw)
            if not 0 <= source_tile < min(96, width * height // 64):
                raise ValueError("Select a tile that exists in the source PNG.")
        except (OSError, ValueError) as exc:
            messagebox.showerror("Tile graphics", str(exc), parent=self.w)
            return
        win = tk.Toplevel(self.w)
        win.title(f"{path.name} | Tile {tile:02X}")
        win.transient(self.w)
        pixels = bytearray(original)
        columns = width // 8
        x0, y0 = source_tile % columns * 8, source_tile // columns * 8
        offsets = [(y0 + y) * width + x0 + x for y in range(8) for x in range(8)]
        old_tiles = self.tiles[bank][:]
        undo, redo = [], []
        ink = tk.IntVar(win, value=1)
        mode = tk.StringVar(win, value="Pencil")
        pal = self.colors[self.display_attr(tile, self.brush()) & 7]
        canvas = tk.Canvas(win, width=256, height=256, highlightthickness=0)
        canvas.pack(padx=12, pady=8)
        buttons = ttk.Frame(win)
        buttons.pack()
        swatches = []

        def draw():
            canvas.delete("all")
            for i, offset in enumerate(offsets):
                x, y = i % 8 * 32, i // 8 * 32
                canvas.create_rectangle(x, y, x+32, y+32, fill="#%02x%02x%02x" % tuple(pal[pixels[offset]]), outline="#777777")
            for i, b in enumerate(swatches):
                b.configure(relief="sunken" if i == ink.get() else "raised")
            self.tiles[bank][tile] = tuple(pixels[o] for o in offsets)
            self.redraw()

        def choose(i):
            ink.set(i)
            draw()

        for i, col in enumerate(pal):
            b = tk.Button(buttons, text=str(i), bg="#%02x%02x%02x" % tuple(col),
                          fg="black" if sum(col)>380 else "white", width=6,
                          command=lambda i=i: choose(i))
            b.pack(side="left", padx=2)
            swatches.append(b)
        tools = ttk.Frame(win)
        tools.pack(pady=4)
        for label in ("Pencil", "Eraser", "Fill", "Picker"):
            ttk.Radiobutton(tools, text=label, variable=mode, value=label).pack(side="left")

        def change(values):
            before = bytes(pixels[o] for o in offsets)
            if before == bytes(values):
                return
            undo.append(before)
            redo.clear()
            for o, v in zip(offsets, values):
                pixels[o] = v
            draw()

        def paint(event, drag=False):
            x, y = event.x // 32, event.y // 32
            if not (0 <= x < 8 and 0 <= y < 8):
                return
            i = y*8+x
            values = bytearray(pixels[o] for o in offsets)
            if mode.get() == "Picker":
                choose(values[i])
                return
            value = 0 if mode.get() == "Eraser" else ink.get()
            if mode.get() == "Fill":
                if drag or values[i] == value:
                    return
                target = values[i]
                todo = [i]
                while todo:
                    j = todo.pop()
                    if values[j] != target:
                        continue
                    values[j] = value
                    if j%8: todo.append(j-1)
                    if j%8 != 7: todo.append(j+1)
                    if j>=8: todo.append(j-8)
                    if j<56: todo.append(j+8)
            else:
                values[i] = value
            change(values)

        def history(back):
            src, dst = (undo, redo) if back else (redo, undo)
            if src:
                dst.append(bytes(pixels[o] for o in offsets))
                for o, v in zip(offsets, src.pop()):
                    pixels[o] = v
                draw()

        def flip(vertical):
            vals = [pixels[o] for o in offsets]
            change([vals[(7-y if vertical else y)*8+(x if vertical else 7-x)] for y in range(8) for x in range(8)])

        def copy():
            self.pixel_clip = bytes(pixels[o] for o in offsets)

        def paste():
            if getattr(self, "pixel_clip", None) is not None:
                change(self.pixel_clip)

        def close():
            if pixels != original and not messagebox.askyesno("Discard tile edits?", "Discard unsaved pixel changes?", parent=win):
                return
            self.tiles[bank] = old_tiles
            self.redraw()
            win.destroy()

        def save():
            try:
                if pixels != original:
                    write_resize({path: (raw, sprite_png(width, height, pixels))})
                self.tiles[bank] = self.read_graphics_bank(bank)
                self.redraw()
                win.destroy()
            except (OSError, ValueError) as exc:
                messagebox.showerror("Save graphics", str(exc), parent=win)

        canvas.bind("<Button-1>", paint)
        canvas.bind("<B1-Motion>", lambda e: paint(e, True))
        actions = ttk.Frame(win)
        actions.pack(pady=4)
        for label, fn in (("Undo", lambda: history(True)), ("Redo", lambda: history(False)),
                          ("Copy", copy), ("Paste", paste), ("Flip H", lambda: flip(False)),
                          ("Flip V", lambda: flip(True)), ("Clear", lambda: change(bytes(64)))):
            ttk.Button(actions, text=label, command=fn).pack(side="left", padx=1)
        ttk.Label(win, text="All blocks using this tile update in the preview. Save writes the source PNG.").pack(padx=8)
        footer = ttk.Frame(win)
        footer.pack(pady=8)
        ttk.Button(footer, text="Save tile", command=save).pack(side="left", padx=4)
        ttk.Button(footer, text="Cancel", command=close).pack(side="left", padx=4)
        win.protocol("WM_DELETE_WINDOW", close)
        draw()
        modal_grab(win)
