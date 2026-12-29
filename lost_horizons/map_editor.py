"""Map layout, events, connections, and warp editing."""

import re
import tkinter as tk
from tkinter import messagebox, ttk

from PIL import Image, ImageTk

from . import theme
from .map_data import (
    ConnectionHeader,
    DIRECTIONS,
    EVENT_FIELDS,
    append_event,
    connection_plan,
    edit_event,
    event_choices,
    map_catalog,
    map_ids,
    map_source_settings,
    outdoor_sprite_choices,
    parse_events,
    reciprocal_warp_plan,
    resize_blocks,
    resize_limits,
    resize_plan,
    validate_event_choices,
)
from .map_render import warp_preview
from .profiles import get_game, map_operation_allowed
from .source_io import write_resize
from .theme import modal_grab, settings_menu
from .tilesets import Doc, browser_index, browser_layout, walk_edge


class MapEditor:

    def __init__(self, app, catalog, *, standalone=False):
        self.app = app
        self.catalog = map_catalog(app.root)
        self.path = None
        self.resize_pending = None
        self.event_raw = self.event_saved = None
        self.script_raw = self.script_saved = None
        self.event_selected = None
        self.undo = []
        self.redo = []
        self.brush = app.block
        self.scale = 2
        self.mode = tk.StringVar(value="Paint")
        self.selection = None
        self.anchor = None
        self.clip = None
        self.stroke = None
        self.last = None
        self.win = tk.Toplevel(app.w)
        self.win.title("Lost Horizons | Map Editor")
        self.win.geometry("1100x760")
        if not standalone:
            self.win.transient(app.w)
        settings_menu(self.win, lambda: self.app.root)
        top = ttk.Frame(self.win)
        top.pack(fill="x")
        self.name = tk.StringVar(value=app.map_preview.get() if app.map_preview.get() in catalog else next((n for n in catalog if catalog[n][3] == app.loaded), next(iter(catalog))))
        c = ttk.Combobox(top, textvariable=self.name, values=sorted(self.catalog), state="readonly")
        c.pack(side="left")
        c.bind("<<ComboboxSelected>>", lambda e: self.open())
        self.map_combo = c
        for title, fn in [
            ("Save map", self.save),
            ("Resize map", self.resize_dialog),
            ("Connections", self.connection_dialog),
            *([("Wild encounters…", self.encounters_dialog)] if app.game.FEATURES.wild_encounters else []),
            ("Undo", lambda: self.history(False)),
            ("Redo", lambda: self.history(True))
        ]:
            ttk.Button(top, text=title, command=fn).pack(side="left")
        self.info = tk.StringVar()
        ttk.Label(top, textvariable=self.info).pack(side="left", padx=8)
        preview = ttk.Frame(self.win)
        preview.pack(fill="x")
        ttk.Button(
            preview,
            text="Duplicate map",
            command=self.duplicate_dialog,
            state="normal" if map_operation_allowed(app.root, "duplicate_map_plan") else "disabled"
        ).pack(side="left", padx=4)
        ttk.Button(preview, text="Delete map", command=self.delete_map_dialog,
                   state="normal" if map_operation_allowed(app.root, "delete_map_plan") else "disabled"
                   ).pack(side="left", padx=4)
        self.stage = tk.StringVar(value=app.stage.get())
        self.weather = tk.StringVar(value=app.weather.get())
        ttk.Label(preview, text="Preview palette" if not app.game.FEATURES.edit_rgb else "Time of day").pack(side="left", padx=4)
        st = ttk.Combobox(
            preview,
            textvariable=self.stage,
            values=app.stage_choices(),
            state="readonly",
            width=22
        )
        st.pack(side="left", padx=4)
        st.bind("<<ComboboxSelected>>", lambda e: self.refresh_palette())
        choices = app.weather_options()
        if choices:
            ttk.Label(preview, text="Weather tint").pack(side="left", padx=4)
            weather_box = ttk.Combobox(preview, textvariable=self.weather, values=choices,
                                       state="readonly", width=23)
            weather_box.pack(side="left", padx=4)
            weather_box.bind("<<ComboboxSelected>>", lambda e: self.refresh_palette())
        if app.game.FEATURES.edit_rgb and callable(getattr(app.game, "edit_map_palette_slots", None)):
            ttk.Button(preview, text="Palette slots…", command=self.edit_palette_slots).pack(side="left", padx=4)
        self.palette_info = tk.StringVar()
        if choices:
            ttk.Label(self.win, textvariable=self.palette_info).pack(anchor="w", padx=4)
        else:
            ttk.Label(preview, textvariable=self.palette_info).pack(side="left", padx=4)
        tools = ttk.Frame(self.win)
        tools.pack(fill="x", pady=5)
        for title in ("Paint", "Select", "Paste", "Events"):
            ttk.Radiobutton(
                tools,
                text=title,
                value=title,
                variable=self.mode,
                command=self.draw_events
            ).pack(side="left", padx=4)
        ttk.Button(tools, text="Copy selection", command=self.copy_selection).pack(side="left")
        ttk.Button(tools, text="Paste mode", command=self.paste_mode).pack(side="left")
        ttk.Label(tools, text="Map zoom").pack(side="left", padx=8)
        self.zoom = tk.StringVar(value="2×")
        z = ttk.Combobox(
            tools,
            textvariable=self.zoom,
            values=["1×", "2×", "3×", "4×"],
            width=5,
            state="readonly"
        )
        z.pack(side="left")
        z.bind("<<ComboboxSelected>>", self.change_zoom)
        ttk.Label(tools, text="Block zoom").pack(side="left", padx=8)
        self.block_zoom = tk.StringVar(value="1×")
        bz = ttk.Combobox(
            tools,
            textvariable=self.block_zoom,
            values=["1×", "2×", "3×", "4×"],
            width=5,
            state="readonly"
        )
        bz.pack(side="left")
        bz.bind("<<ComboboxSelected>>", self.change_block_zoom)
        self.collision_mode = tk.StringVar(value="Off")
        cr = ttk.Frame(self.win)
        cr.pack(fill="x")
        ttk.Label(cr, text="Collision").pack(side="left", padx=5)
        cc = ttk.Combobox(
            cr,
            textvariable=self.collision_mode,
            values=["Off", "Tiles", "Walking"],
            state="readonly",
            width=10
        )
        cc.pack(side="left")
        cc.bind("<<ComboboxSelected>>", lambda e: self.refresh_collision())
        ttk.Label(cr, text="Green = allowed | Red = blocked | Gray = unknown edge | base walking only").pack(side="left", padx=6)
        er = ttk.Frame(self.win)
        er.pack(fill="x")
        self.show_events = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            er,
            text="Show events",
            variable=self.show_events,
            command=self.draw_events
        ).pack(side="left", padx=5)
        ttk.Button(er, text="Edit selected event", command=self.event_properties).pack(side="left", padx=4)
        ttk.Button(er, text="Event list", command=self.event_list).pack(side="left", padx=4)
        ttk.Button(er, text="Add event", command=self.add_event).pack(side="left", padx=4)
        ttk.Button(er, text="Link warps", command=self.warp_dialog).pack(side="left", padx=4)
        self.event_info = tk.StringVar(value="Warp = blue | Sign = amber | NPC / trainer / item = purple")
        ttk.Label(er, textvariable=self.event_info).pack(side="left", padx=4)
        self.grid = tk.BooleanVar(value=False)
        ttk.Checkbutton(tools, text="Grid", variable=self.grid, command=self.draw_map).pack(side="left")
        ttk.Label(self.win, text="Paint: drag to draw | Select: drag rectangle, then Copy | Paste: click destination | Right-click: sample block").pack(anchor="w")
        body = ttk.Frame(self.win)
        body.pack(fill="both", expand=True)

        def canvas(parent, width):
            f = ttk.Frame(parent)
            f.pack(side="left", fill="both", expand=width > 300)
            c = tk.Canvas(f, bg=theme.BG, width=width)
            y = ttk.Scrollbar(f, command=c.yview)
            x = ttk.Scrollbar(f, orient="horizontal", command=c.xview)
            c.configure(yscrollcommand=y.set, xscrollcommand=x.set)
            y.pack(side="right", fill="y")
            x.pack(side="bottom", fill="x")
            c.pack(fill="both", expand=True)
            c.bind("<Button-4>", lambda e: c.yview_scroll(- 3, "units"))
            c.bind("<Button-5>", lambda e: c.yview_scroll(3, "units"))
            return c
        self.blocks = canvas(body, 280)
        self.map = canvas(body, 700)
        self.blocks.bind("<Configure>", self.resize_blocks)
        self.blocks.bind("<Button-1>", self.pick)
        self.map.bind("<Button-1>", self.press)
        self.map.bind("<B1-Motion>", self.drag)
        self.map.bind("<ButtonRelease-1>", self.release)
        self.map.bind("<Button-3>", self.sample)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        for key, fn in [
            ("<Control-z>", lambda: self.history(False)),
            ("<Control-y>", lambda: self.history(True)),
            ("<Control-s>", self.save),
            ("<Control-c>", self.copy_selection),
            ("<Control-v>", self.paste_mode)
        ]:
            self.win.bind(key, lambda e, fn=fn: (fn(), "break")[1])
        self.open()
        modal_grab(self.win)

    def duplicate_dialog(self):
        if not map_operation_allowed(self.app.root, "duplicate_map_plan"):
            return
        if not self.save():
            return
        root = self.app.root
        try:
            src = map_source_settings(root, self.loaded)
        except Exception as e:
            messagebox.showerror("Duplicate map", str(e), parent=self.win)
            return
        win = tk.Toplevel(self.win)
        win.title("Duplicate " + self.loaded)
        win.transient(self.win)
        form = ttk.Frame(win, padding=15)
        form.pack(fill="both", expand=True)
        fields = [("New map name", self.loaded + "Copy", None), ("New constant", src["constant"] + "_COPY", None)]
        try:
            if src["outdoor"]:
                self.app.game.region2_outdoor_count(root)
                sets = self.app.game.outdoor_sprite_sets(root)
                fields.extend([
                    ("Display name", "NEW MAP", None),
                    ("Town map X", str(src["x"]), None),
                    ("Town map Y", str(src["y"]), None),
                    ("Sprite set", src["sprites"] if src["sprites"] in sets else sets[0], sets)
                ])
            else:
                loc = list(self.app.game.indoor_locations(root))
                fields.append(("Town map location", loc[0], loc))
        except Exception as e:
            win.destroy()
            messagebox.showerror("Duplicate map", str(e), parent=self.win)
            return
        variables = []
        for row, (label, value, options) in enumerate(fields):
            v = tk.StringVar(value=value)
            variables.append(v)
            ttk.Label(form, text=label).grid(row=row, column=0, sticky="w", padx=4, pady=4)
            widget = ttk.Combobox(
                form,
                textvariable=v,
                values=options,
                state="readonly",
                width=32
            ) if options else ttk.Entry(form, textvariable=v, width=34)
            widget.grid(row=row, column=1, sticky="ew", padx=4, pady=4)
        n = len(fields)
        copy = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            form,
            text="Copy ordinary NPCs and signs with new dummy scripts",
            variable=copy
        ).grid(row=n, columnspan=2, sticky="w", pady=5)
        ttk.Label(
            form,
            text=f"{src['width']} × {src['height']} blocks | {src['tileset']}\nCopies layout, border and music. No active warps, trainers,\nitems, connections or original scripts are copied.\nOutdoor copies require the Region 2 engine.",
            justify="left"
        ).grid(row=n + 1, columnspan=2, sticky="w", pady=8)

        def commit():
            try:
                values = [v.get().strip() for v in variables]
                name, constant = values[:2]
                if src["outdoor"]:
                    display, x, y, sprites = values[2:]
                    index, changes = self.app.game.duplicate_map_plan(
                        root,
                        self.loaded,
                        name,
                        constant,
                        None,
                        copy.get(),
                        display,
                        int(x),
                        int(y),
                        sprites
                    )
                else:
                    index, changes = self.app.game.duplicate_map_plan(
                        root,
                        self.loaded,
                        name,
                        constant,
                        values[2],
                        copy.get()
                    )
                write_resize(changes)
                self.catalog[name] = map_catalog(root)[name]
                self.map_combo["values"] = sorted(self.catalog)
                self.name.set(name)
                self.app.update_preview_maps()
                win.destroy()
                self.open()
            except Exception as e:
                messagebox.showerror("Duplicate failed", str(e), parent=win)
        ttk.Button(form, text="Duplicate map", command=commit).grid(row=n + 2, column=1, sticky="e")
        ttk.Button(form, text="Cancel", command=win.destroy).grid(row=n + 2, column=0, sticky="w")
        modal_grab(win)
        self.win.wait_window(win)
        modal_grab(self.win)

    def delete_map_dialog(self):
        if not map_operation_allowed(self.app.root, "delete_map_plan"):
            return
        if not self.save():
            return
        root = self.app.root
        name = self.loaded
        try:
            changes = self.app.game.delete_map_plan(root, name)
        except Exception as e:
            messagebox.showerror("Cannot delete map", str(e), parent=self.win)
            return
        if not messagebox.askyesno(
            "Delete map",
            f"Delete {name}, its source files and registration entries?\n{len(changes)} files affected. Timestamped backups will be retained.\nExisting save files may still reference this map.",
            parent=self.win
        ):
            return
        try:
            write_resize(changes)
            self.catalog.pop(name, None)
            self.path = None
            self.app.update_preview_maps()
            if not self.catalog:
                self.win.destroy()
                return
            self.map_combo["values"] = sorted(self.catalog)
            self.name.set(next(iter(self.catalog)))
            self.open()
        except Exception as e:
            messagebox.showerror("Delete failed", str(e), parent=self.win)

    def warp_dialog(self):
        if not self.save():
            return
        root = self.app.root
        catalog = map_catalog(root)
        targets = sorted(n for n in catalog if n != self.loaded)
        if not targets:
            messagebox.showinfo("Link warps", "No other maps found.", parent=self.win)
            return
        win = tk.Toplevel(self.win)
        win.title("Link two maps | " + self.loaded)
        win.transient(self.win)
        win.geometry("1000x670")
        top = ttk.Frame(win, padding=8)
        top.pack(fill="x")
        ttk.Label(top, text="Destination map").pack(side="left")
        target = tk.StringVar(value=targets[0])
        combo = ttk.Combobox(top, textvariable=target, values=targets, state="readonly", width=35)
        combo.pack(side="left", padx=8)
        ttk.Label(top, text="Click an unused doorway on each map.").pack(side="left")
        body = ttk.Frame(win)
        body.pack(fill="both", expand=True)
        panels = []
        coords = []
        pics = [None, None]
        steps = [1, 1]
        for i in range(2):
            panel = ttk.Frame(body, padding=6)
            panel.pack(side="left", fill="both", expand=True)
            label = ttk.Label(
                panel,
                text=self.loaded if i == 0 else target.get(),
                font=("TkDefaultFont", 11, "bold")
            )
            label.pack(anchor="w")
            bar = ttk.Frame(panel)
            bar.pack(fill="x")
            x = tk.StringVar(value="")
            y = tk.StringVar(value="")
            coords.append((x, y))
            for text, var in (("X", x), ("Y", y)):
                ttk.Label(bar, text=text).pack(side="left")
                ttk.Entry(bar, textvariable=var, width=5).pack(side="left", padx=4)
            frame = ttk.Frame(panel)
            frame.pack(fill="both", expand=True)
            canvas = tk.Canvas(frame, bg=theme.BG, width=450, height=450, highlightthickness=0)
            ys = ttk.Scrollbar(frame, command=canvas.yview)
            xs = ttk.Scrollbar(frame, orient="horizontal", command=canvas.xview)
            canvas.configure(xscrollcommand=xs.set, yscrollcommand=ys.set)
            ys.pack(side="right", fill="y")
            xs.pack(side="bottom", fill="x")
            canvas.pack(fill="both", expand=True)
            panels.append((label, canvas))
        status = tk.StringVar(value="Select both warp positions.")
        bottom = ttk.Frame(win, padding=8)
        bottom.pack(fill="x")
        ttk.Label(bottom, textvariable=status, wraplength=730).pack(side="left", fill="x", expand=True)

        def get_xy(i):
            return tuple(int(v.get()) for v in coords[i])

        def refresh(* _):
            for i, (_, c) in enumerate(panels):
                c.delete("selected")
                try:
                    x, y = get_xy(i)
                except ValueError:
                    continue
                st = steps[i]
                c.create_rectangle(
                    x * st,
                    y * st,
                    (x + 1) * st,
                    (y + 1) * st,
                    outline="#55f7cb",
                    width=3,
                    tags="selected"
                )
            try:
                changes, a, b = reciprocal_warp_plan(root, self.loaded, get_xy(0), target.get(), get_xy(1))
                status.set(f"{self.loaded} W{a} ↔ {target.get()} W{b} | Ready to save both files.")
                create.configure(state="normal")
            except(OSError, ValueError, KeyError) as e:
                status.set(str(e) if all(v.get() for pair in coords for v in pair) else "Select both warp positions.")
                create.configure(state="disabled")

        def draw(i):
            name = self.loaded if i == 0 else target.get()
            label, c = panels[i]
            label.configure(text=name)
            c.delete("all")
            try:
                im = warp_preview(root, name, catalog[name], self.app.profile, self.stage.get(), weather=self.weather.get())
                st = 16 if max(im.size) <= 640 else 8
                steps[i] = st
                im = im.resize((im.width * st // 16, im.height * st // 16), Image.Resampling.NEAREST)
                pics[i] = ImageTk.PhotoImage(im, master=win)
                c.create_image(0, 0, anchor="nw", image=pics[i])
                c.configure(scrollregion=(0, 0, * im.size))
                for _, kind, n, args, x, y in parse_events((root / "data/maps/objects" / (name + ".asm")).read_bytes()):
                    col = "#287ed7" if kind == "warp_event" else "#bc7c19" if kind == "bg_event" else "#8e50c4"
                    c.create_rectangle(
                        x * st,
                        y * st,
                        (x + 1) * st,
                        (y + 1) * st,
                        outline=col,
                        fill=col,
                        stipple="gray50"
                    )
                    if kind == "warp_event":
                        c.create_text(
                            (x + .5) * st,
                            (y + .5) * st,
                            text=str(n),
                            fill="white",
                            font=("TkDefaultFont", 8)
                        )
                c.xview_moveto(0)
                c.yview_moveto(0)
            except(OSError, ValueError, KeyError, IndexError) as e:
                c.create_text(10, 10, anchor="nw", text=str(e), fill=theme.INK, tags=("theme_text",), width=380)
            refresh()

        def pick(event, i):
            c = panels[i][1]
            st = steps[i]
            coords[i][0].set(str(int(c.canvasx(event.x) // st)))
            coords[i][1].set(str(int(c.canvasy(event.y) // st)))

        def change_target(event=None):
            for v in coords[1]:
                v.set("")
            draw(1)

        def commit():
            try:
                changes, a, b = reciprocal_warp_plan(root, self.loaded, get_xy(0), target.get(), get_xy(1))
                if not messagebox.askyesno(
                    "Create linked warps",
                    f"Append W{a} and W{b}? Both object files will be saved with backups.",
                    parent=win
                ):
                    return
                write_resize(changes)
                self.event_raw = self.event_saved = self.event_path.read_bytes()
                self.undo.clear()
                self.redo.clear()
                self.event_selected = None
                self.show_events.set(True)
                self.draw()
                win.destroy()
            except(OSError, ValueError, KeyError) as e:
                messagebox.showerror("Link warps", str(e), parent=win)
        create = ttk.Button(bottom, text="Create linked warps", command=commit, state="disabled")
        create.pack(side="right")
        ttk.Button(bottom, text="Cancel", command=win.destroy).pack(side="right", padx=4)
        for i, (_, c) in enumerate(panels):
            c.bind("<Button-1>", lambda e, i=i: pick(e, i))
            for v in coords[i]:
                v.trace_add("write", refresh)
        combo.bind("<<ComboboxSelected>>", change_target)
        draw(0)
        draw(1)
        modal_grab(win)
        self.win.wait_window(win)
        modal_grab(self.win)

    def connection_dialog(self):
        if not self.save():
            return
        root = self.app.root
        try:
            catalog = map_catalog(root)
            header = ConnectionHeader(root / "data/maps/headers" / (self.loaded + ".asm"))
            ids = map_ids(root)
        except(OSError, ValueError, KeyError) as exc:
            messagebox.showerror("Connections", str(exc), parent=self.win)
            return
        win = tk.Toplevel(self.win)
        win.title("Map connections | " + self.loaded)
        win.transient(self.win)
        win.geometry("850x680")
        direction = tk.StringVar(value="north")
        target = tk.StringVar()
        offset = tk.StringVar(value="0")
        status = tk.StringVar()
        row = ttk.Frame(win)
        row.pack(fill="x", padx=8, pady=8)
        ttk.Label(row, text="Direction").pack(side="left")
        d = ttk.Combobox(row, textvariable=direction, values=DIRECTIONS, state="readonly", width=8)
        d.pack(side="left", padx=4)
        candidates = []
        for name in catalog:
            if name == self.loaded:
                continue
            try:
                h = ConnectionHeader(root / "data/maps/headers" / (name + ".asm"))
                if h.tileset == header.tileset and ids[h.constant][0] == ids[header.constant][0]:
                    candidates.append(name)
            except(OSError, ValueError, KeyError):
                pass
        ttk.Label(row, text="Neighbour").pack(side="left")
        t = ttk.Combobox(row, textvariable=target, values=sorted(candidates), state="readonly", width=28)
        t.pack(side="left", padx=4)
        ttk.Label(row, text="Offset (blocks)").pack(side="left")
        ttk.Spinbox(row, textvariable=offset, from_=- 63, to=63, width=6).pack(side="left")
        canvas = tk.Canvas(win, bg=theme.BG, height=500, width=820, highlightthickness=0)
        canvas.pack(fill="both", expand=True, padx=8)
        ttk.Label(win, textvariable=status, wraplength=810).pack(fill="x", padx=8, pady=5)
        refs = []

        def draw(* _):
            canvas.delete("all")
            refs.clear()
            if target.get() not in catalog:
                status.set("Choose a compatible neighbour.")
                return
            try:
                off = int(offset.get())
                a = catalog[self.loaded]
                b = catalog[target.get()]
                aw, ah = a[1:3]
                bw, bh = b[1:3]
                dx, dy = {
                    "north": (off, - bh),
                    "south": (off, ah),
                    "west": (- bw, off),
                    "east": (aw, off)
                }[direction.get()]
                left = min(0, dx)
                top = min(0, dy)
                right = max(aw, dx + bw)
                bottom = max(ah, dy + bh)
                width = max(canvas.winfo_width(), 700)
                height = max(canvas.winfo_height(), 400)
                size = max(1, min(
                    32,
                    (width - 32) // max(1, right - left),
                    (height - 40) // max(1, bottom - top)
                ))
                for name, entry, xx, yy, color in ((self.loaded, a, 0, 0, theme.ACCENT), (target.get(), b, dx, dy, "#e5b967")):
                    path, w, h, _ = entry
                    raw = path.read_bytes()
                    im = Image.new("RGB", (w * size, h * size))
                    cache = {}
                    for i, block in enumerate(raw):
                        if block not in cache:
                            cache[block] = self.app.block_image(block, 1, colors=self.colors, collision=False).resize((size, size), Image.Resampling.NEAREST) if block < len(self.app.doc.t) // 16 else Image.new("RGB", (size, size), "#b03080")
                        im.paste(cache[block], (i % w * size, i // w * size))
                    x = 16 + (xx - left) * size
                    y = 18 + (yy - top) * size
                    self.app.img(canvas, im, x, y, refs)
                    canvas.create_rectangle(x, y, x + w * size, y + h * size, outline=color, width=2)
                    canvas.create_text(
                        x + 3,
                        y + 3,
                        anchor="nw",
                        text=name,
                        fill=color,
                        font=("TkDefaultFont", 10, "bold")
                    )
                connection_plan(root, self.loaded, direction.get(), target.get(), off)
                status.set("Valid alignment • reciprocal offset: " + str(- off) + " • preview uses current map colours")
            except(OSError, ValueError, KeyError, IndexError) as exc:
                status.set(str(exc))

        def select(* _):
            old = header.connections.get(direction.get())
            if old:
                target.set(old[0])
                offset.set(str(old[2]))
            else:
                target.set("")
                offset.set("0")
            draw()

        def save(remove=False):
            try:
                changes = connection_plan(
                    root,
                    self.loaded,
                    direction.get(),
                    target.get(),
                    int(offset.get()),
                    remove
                )
                if not changes:
                    status.set("No changes.")
                    return
                if not messagebox.askyesno(
                    "Map connections",
                    "Update both map headers? Backups will be created.",
                    parent=win
                ):
                    return
                write_resize(changes)
                win.destroy()
            except(OSError, ValueError, KeyError, IndexError) as exc:
                messagebox.showerror("Connection", str(exc), parent=win)
        d.bind("<<ComboboxSelected>>", select)
        t.bind("<<ComboboxSelected>>", draw)
        offset.trace_add("write", draw)
        canvas.bind("<Configure>", draw)
        bar = ttk.Frame(win)
        bar.pack(fill="x", padx=8, pady=8)
        ttk.Button(bar, text="Save reciprocal connection", command=save).pack(side="left")
        ttk.Button(bar, text="Remove connection", command=lambda: save(True)).pack(side="left", padx=6)
        ttk.Button(bar, text="Close", command=win.destroy).pack(side="right")
        select()
        modal_grab(win)
        self.win.wait_window(win)
        modal_grab(self.win)

    def encounters_dialog(self):
        from .encounters import EncounterEditor
        win = tk.Toplevel(self.win)
        try:
            editor = EncounterEditor(win, self.app.root)
            header = self.app.root / "data/maps/headers" / (self.loaded + ".asm")
            match = re.search(r"(?m)^\s*map_header\s+\w+\s*,\s*(\w+)", header.read_text())
            if match and match[1] in editor.source.maps:
                editor.map.set(match[1])
                editor.select_map()
        except (OSError, ValueError) as exc:
            messagebox.showerror("Wild encounters", str(exc), parent=self.win)
            win.destroy()
            return
        modal_grab(win)
        self.win.wait_window(win)
        modal_grab(self.win)

    def allow(self):
        if self.path and (self.resize_pending or self.event_raw != self.event_saved or self.script_raw != self.script_saved or bytes(self.data) != self.saved):
            a = messagebox.askyesnocancel("Unsaved map", "Save map edits?", parent=self.win)
            return False if a is None else self.save() if a else True
        return True

    def open(self):
        if not self.allow():
            self.name.set(self.loaded)
            return
        target = self.name.get()
        tileset = self.catalog[target][3]
        if tileset != self.app.loaded:
            try:
                if not self.app.save():
                    raise ValueError("Could not save current tileset.")
                doc = Doc(tuple(self.app.root / "gfx/blocksets" / (tileset + ext) for ext in get_game(self.app.profile).FEATURES.blockset_extensions))
                self.app.doc = doc
                self.app.loaded = tileset
                self.app.name.set(tileset)
                self.app.block = self.app.cell = self.app.tile = self.app.bank = 0
                self.app.update_preview_maps()
                self.app.reload()
                self.brush = 0
                self.clip = None
                self.mode.set("Paint")
            except Exception as exc:
                self.name.set(getattr(self, "loaded", target))
                messagebox.showerror("Tileset", str(exc), parent=self.win)
                return
        self.loaded = target
        self.path, self.width, self.height, _ = self.catalog[self.loaded]
        self.shared_layout = sum(path == self.path for path, _, _, _ in self.catalog.values()) > 1
        self.resize_pending = None
        self.saved = self.path.read_bytes()
        self.data = bytearray(self.saved)
        self.undo = []
        self.redo = []
        self.event_path = self.app.root / "data/maps/objects" / (self.loaded + ".asm")
        self.event_selected = None
        self.script_path = self.app.root / "scripts" / (self.loaded + ".asm")
        try:
            self.script_raw = self.script_saved = self.script_path.read_bytes()
        except OSError:
            self.script_raw = self.script_saved = None
        try:
            self.event_saved = self.event_raw = self.event_path.read_bytes()
            parse_events(self.event_raw)
        except(OSError, ValueError) as e:
            self.event_saved = self.event_raw = None
            self.event_info.set("Events unavailable: " + str(e))
        self.load_palette()
        self.rebuild_blocks()
        self.selection = None
        self.anchor = None
        self.stroke = None
        self.last = None
        self.rebuild_zoom()
        self.draw()
        self.map.xview_moveto(0)
        self.map.yview_moveto(0)

    def snapshot(self):
        return bytes(self.data), self.width, self.height, self.resize_pending, self.event_raw, self.script_raw

    def resize_dialog(self):
        if self.shared_layout:
            messagebox.showinfo("Resize", "Give this map its own layout before resizing.", parent=self.win)
            return
        if self.event_raw != self.event_saved or self.script_raw != self.script_saved:
            messagebox.showinfo(
                "Resize",
                "Save or undo pending event edits before resizing.",
                parent=self.win
            )
            return
        if self.resize_pending:
            messagebox.showinfo(
                "Resize",
                "Save or undo the pending resize before resizing again.",
                parent=self.win
            )
            return
        try:
            capacity, border = resize_limits(self.app.root)
        except(OSError, ValueError) as e:
            messagebox.showerror("Resize", str(e), parent=self.win)
            return
        win = tk.Toplevel(self.win)
        win.title("Resize map | " + self.loaded)
        win.transient(self.win)
        form = ttk.Frame(win, padding=8)
        form.pack(fill="x")
        values = [tk.StringVar(value="0") for _ in range(4)]
        for i, (label, var) in enumerate(zip(("West", "East", "North", "South"), values)):
            ttk.Label(form, text=label).grid(row=i // 2, column=(i % 2) * 2, padx=4)
            ttk.Spinbox(form, from_=- 126, to=126, textvariable=var, width=6).grid(row=i // 2, column=(i % 2) * 2 + 1, padx=4, pady=4)
        ttk.Label(form, text="Positive = expand; negative = crop").grid(row=2, columnspan=4)
        fill = tk.StringVar(value=f"{self.brush:02X}")
        ttk.Label(form, text="Fill block (hex)").grid(row=3, column=0)
        ttk.Combobox(form, textvariable=fill, values=[f"{i:02X}" for i in range(len(self.images))], state="readonly", width=6).grid(row=3, column=1)
        info = tk.StringVar()
        ttk.Label(win, textvariable=info, wraplength=580).pack(padx=8)
        cv = tk.Canvas(win, width=580, height=420, bg=theme.BG, highlightthickness=0)
        cv.pack(padx=8, pady=4)
        refs = []
        candidate = []

        def preview(* args):
            candidate.clear()
            cv.delete("all")
            refs.clear()
            apply.configure(state="disabled")
            try:
                west, east, north, south = map(lambda v: int(v.get()), values)
                data, w, h = resize_blocks(
                    self.data,
                    self.width,
                    self.height,
                    west,
                    east,
                    north,
                    south,
                    int(fill.get(), 16),
                    capacity,
                    border
                )
                k = max(1, min(32, 570 // w, 410 // h))
                cache = {}
                for i, b in enumerate(data):
                    x = i % w * k
                    y = i // w * k
                    if b < len(self.images):
                        if b not in cache:
                            cache[b] = ImageTk.PhotoImage(self.app.block_image(b, 1, self.colors, False).resize((k, k), Image.Resampling.NEAREST), master=win)
                        cv.create_image(x, y, image=cache[b], anchor="nw")
                    else:
                        cv.create_rectangle(x, y, x + k, y + k, fill="#dc5096")
                refs.extend(cache.values())
                cv.create_rectangle(
                    max(0, west) * k,
                    max(0, north) * k,
                    min(w, self.width + west) * k,
                    min(h, self.height + north) * k,
                    outline="#ffd35c",
                    width=2
                )
                info.set(f"{self.width} × {self.height} → {w} × {h} | Buffer: {(w+2*border)*(h+2*border)}/{capacity} | Events shift: {west*2}, {north*2}")
                if any((west, east, north, south)):
                    candidate.extend((data, w, h, west, north))
                    apply.configure(state="normal")
            except(ValueError, OverflowError) as e:
                info.set(str(e))

        def close():
            win.destroy()
            modal_grab(self.win)

        def accept():
            if not candidate:
                return
            data, w, h, west, north = candidate
            try:
                plan, warnings = resize_plan(
                    self.app.root,
                    self.loaded,
                    self.width,
                    self.height,
                    w,
                    h,
                    west,
                    north
                )
            except(OSError, ValueError, KeyError) as e:
                messagebox.showerror("Resize refused", str(e), parent=win)
                return
            if not messagebox.askokcancel(
                "Review resize",
                "\n".join(warnings) + "\n\nApply to editor? Source files change only when Save map is clicked.",
                parent=win
            ):
                return
            self.undo.append(self.snapshot())
            self.redo.clear()
            self.data = bytearray(data)
            self.width = w
            self.height = h
            self.resize_pending = (plan, warnings)
            if self.event_path in plan:
                self.event_raw = plan[self.event_path][1]
            self.event_selected = None
            self.selection = None
            self.anchor = None
            self.clip = None
            self.stroke = None
            self.last = None
            close()
            self.draw()
        buttons = ttk.Frame(win)
        buttons.pack(fill="x", padx=8, pady=8)
        apply = ttk.Button(buttons, text="Apply resize", command=accept)
        apply.pack(side="left")
        ttk.Button(buttons, text="Cancel", command=close).pack(side="right")
        win.protocol("WM_DELETE_WINDOW", close)
        for v in values + [fill]:
            v.trace_add("write", preview)
        preview()
        modal_grab(win)

    def events(self):
        return parse_events(self.event_raw) if self.event_raw is not None else []

    def draw_events(self):
        if not hasattr(self, "map"):
            return
        self.map.delete("events")
        if not (self.show_events.get() or self.mode.get() == "Events"):
            return
        step = 16 * self.scale
        for line, kind, n, args, x, y in self.events():
            color = {"warp_event": "#287ed7", "bg_event": "#bc7c19", "object_event": "#8e50c4"}[kind]
            label = {
                "warp_event": "W",
                "bg_event": "S",
                "object_event": "N" if len(args) == 6 else "I" if len(args) == 7 else "T"
            }[kind] + str(n)
            px = x * step
            py = y * step
            self.map.create_rectangle(
                px + 1,
                py + 1,
                px + step - 1,
                py + step - 1,
                fill=color,
                stipple="gray50",
                outline="white" if line == self.event_selected else color,
                width=3 if line == self.event_selected else 2,
                tags="events"
            )
            self.map.create_text(
                px + step / 2,
                py + step / 2,
                text=label,
                fill="white",
                font=("TkDefaultFont", max(8, self.scale * 4), "bold"),
                tags="events"
            )

    def select_event(self, line):
        self.event_selected = line
        ev = next((e for e in self.events() if e[0] == line), None)
        if ev:
            self.event_info.set(f"{ev[1]} #{ev[2]} | ({ev[4]}, {ev[5]}) | " + ev[3][2])
        self.draw_events()

    def event_list(self):
        if self.event_raw is None:
            messagebox.showinfo("Events", "No supported object source.", parent=self.win)
            return
        win = tk.Toplevel(self.win)
        win.title("Events | " + self.loaded)
        win.transient(self.win)
        box = tk.Listbox(win, width=84, height=18, exportselection=False, selectmode="browse")
        box.pack(padx=8, pady=8, fill="both", expand=True)
        rows = self.events()
        for line, kind, n, args, x, y in rows:
            box.insert("end", f"{kind} #{n}  ({x}, {y})  " + ", ".join(args[2:]))

        def close():
            win.destroy()
            modal_grab(self.win)

        def choose(index=None):
            if index is None:
                selected = box.curselection()
                if not selected:
                    return
                index = selected[0]
            if not 0 <= index < len(rows):
                return
            line = rows[index][0]
            close()
            self.mode.set("Events")
            self.select_event(line)
            self.win.after_idle(self.event_properties)

        def double_click(event):
            if not rows:
                return "break"
            index = box.nearest(event.y)
            bounds = box.bbox(index)
            if bounds and bounds[1] <= event.y < bounds[1] + bounds[3]:
                choose(index)
            return "break"
        ttk.Button(win, text="Edit selected", command=choose).pack(pady=4)
        box.bind("<Double-Button-1>", double_click)
        box.bind("<Return>", lambda e: (choose(), "break")[1])
        win.protocol("WM_DELETE_WINDOW", close)
        if rows:
            index = next((i for i, row in enumerate(rows) if row[0] == self.event_selected), 0)
            box.selection_set(index)
            box.activate(index)
            box.see(index)
        modal_grab(win)
        box.focus_set()

    def add_event(self):
        if self.resize_pending or self.event_raw is None:
            messagebox.showinfo(
                "Events",
                "Save pending resize or open a supported map first.",
                parent=self.win
            )
            return
        win = tk.Toplevel(self.win)
        win.title("New event | " + self.loaded)
        win.transient(self.win)
        form = ttk.Frame(win, padding=12)
        form.pack(fill="both", expand=True)
        ev = next((e for e in self.events() if e[0] == self.event_selected), None)
        kind = tk.StringVar(value="NPC")
        x = tk.StringVar(value=str(ev[4] if ev else 0))
        y = tk.StringVar(value=str(ev[5] if ev else 0))
        for i, (label, var) in enumerate((("Type", kind), ("X", x), ("Y", y))):
            ttk.Label(form, text=label).grid(row=i, column=0, sticky="w", pady=4)
            if i == 0:
                ttk.Combobox(
                    form,
                    textvariable=var,
                    values=["NPC", "Sign", "Warp", "Trainer", "Item"],
                    state="readonly"
                ).grid(row=i, column=1)
            else:
                ttk.Entry(form, textvariable=var).grid(row=i, column=1)
        ttk.Label(
            form,
            text="NPC/sign: creates a dummy text script. Trainer/item: inert scripted object until configured. Warp: points to itself until edited. Existing symbolic text IDs may change numeric values.",
            wraplength=370
        ).grid(row=3, columnspan=2, pady=8)

        def close():
            win.destroy()
            modal_grab(self.win)

        def accept():
            try:
                t = kind.get()
                k = {"Sign": "bg_event", "Warp": "warp_event"}.get(t, "object_event")
                lines, pos, args, script = append_event(
                    self.event_raw,
                    self.script_raw,
                    self.loaded,
                    k,
                    int(x.get()),
                    int(y.get()),
                    self.width,
                    self.height,
                    t
                )
                if k == "object_event":
                    allowed = outdoor_sprite_choices(self.app.root, self.loaded)
                    if allowed is not None and args[2] not in allowed:
                        candidates = [v for v in allowed if v.startswith("SPRITE_") and v not in ("SPRITE_POKE_BALL", "SPRITE_SNORLAX", "SPRITE_FOSSIL") and "ASLEEP" not in v and "UNUSED" not in v]
                        if not candidates or t == "Item":
                            raise ValueError("No compatible placeholder sprite in this outdoor set.")
                        args = args[:2] + (candidates[0],) + args[3:]
                if k == "warp_event":
                    header = self.app.root / "data/maps/headers" / (self.loaded + ".asm")
                    m = re.search(r"(?m)^\s*map_header\s+\w+\s*,\s*(\w+)", header.read_text())
                    if not m:
                        raise ValueError("Map constant not found.")
                    args = (args[0], args[1], m[1], args[3])
                lines.insert(pos, "\t" + k + " " + ", ".join(args) + "\n")
                raw = "".join(lines).encode()
                parse_events(raw)
            except(ValueError, OSError, IndexError) as e:
                messagebox.showerror("New event", str(e), parent=win)
                return
            self.undo.append(self.snapshot())
            self.redo.clear()
            self.event_raw = raw
            self.script_raw = script
            close()
            self.mode.set("Events")
            self.select_event(pos)
            self.update_info()
        ttk.Button(form, text="Create placeholder", command=accept).grid(row=4, column=0, pady=6)
        ttk.Button(form, text="Cancel", command=close).grid(row=4, column=1)
        win.protocol("WM_DELETE_WINDOW", close)
        modal_grab(win)

    def event_properties(self):
        if self.resize_pending:
            messagebox.showinfo(
                "Events",
                "Save or undo the pending resize before editing events.",
                parent=self.win
            )
            return
        ev = next((e for e in self.events() if e[0] == self.event_selected), None)
        if not ev:
            messagebox.showinfo("Events", "Select an event marker or use Event list.", parent=self.win)
            return
        line, kind, n, args, x, y = ev
        win = tk.Toplevel(self.win)
        win.title(f"{kind} #{n}")
        win.transient(self.win)
        form = ttk.Frame(win, padding=10)
        form.pack(fill="both", expand=True)
        try:
            choices = event_choices(self.app.root, self.loaded, kind, args)
        except(OSError, ValueError, KeyError) as exc:
            messagebox.showwarning("Event choices", str(exc) + "; sprite selection is locked.", parent=win)
            choices = {
                2: [args[2]],
                3: ["STAY", "WALK"],
                4: ["NONE", "ANY_DIR", "UP", "DOWN", "LEFT", "RIGHT", "UP_DOWN", "LEFT_RIGHT"]
            } if kind == "object_event" else {i: [args[i]] for i in (2, 4) if i < len(args)}
        fields = list(EVENT_FIELDS[kind][:len(args)])
        values = [tk.StringVar(value=v) for v in args]
        for i, (label, var) in enumerate(zip(fields, values)):
            ttk.Label(form, text=label).grid(row=i, column=0, sticky="w", pady=3)
            if i in choices:
                ent = ttk.Combobox(
                    form,
                    textvariable=var,
                    width=36,
                    values=list(dict.fromkeys(choices[i] + [args[i]])),
                    state="readonly"
                )
            else:
                ent = ttk.Entry(form, textvariable=var, width=38)
            ent.grid(row=i, column=1, sticky="ew", pady=3)
            if label == "Text ID":
                ent.configure(state="readonly")
        ttk.Label(
            form,
            text="Existing event IDs and argument counts are preserved. Review scripted movement after moving an event.",
            wraplength=420
        ).grid(row=len(args), columnspan=2, pady=6)

        def close():
            win.destroy()
            modal_grab(self.win)

        def accept():
            try:
                proposed = [v.get().strip() for v in values]
                validate_event_choices(proposed, args, choices)
                new = edit_event(self.event_raw, line, proposed, self.width, self.height)
            except ValueError as e:
                messagebox.showerror("Event", str(e), parent=win)
                return
            if new != self.event_raw:
                self.undo.append(self.snapshot())
                self.redo.clear()
                self.event_raw = new
            close()
            self.select_event(line)
            self.update_info()
        ttk.Button(form, text="Apply", command=accept).grid(row=len(args) + 1, column=0)
        ttk.Button(form, text="Cancel", command=close).grid(row=len(args) + 1, column=1, sticky="e")
        win.protocol("WM_DELETE_WINDOW", close)
        modal_grab(win)

    def event_click(self, e):
        step = 16 * self.scale
        x = int(self.map.canvasx(e.x) // step)
        y = int(self.map.canvasy(e.y) // step)
        if not (0 <= x < self.width * 2 and 0 <= y < self.height * 2):
            return
        matches = [ev for ev in self.events() if ev[4:] == (x, y)]
        if matches:
            ids = [ev[0] for ev in matches]
            i = (ids.index(self.event_selected) + 1) % len(ids) if self.event_selected in ids else 0
            self.select_event(ids[i])
            return
        if self.resize_pending:
            return
        ev = next((ev for ev in self.events() if ev[0] == self.event_selected), None)
        if ev:
            args = (str(x), str(y)) + ev[3][2:]
            try:
                new = edit_event(self.event_raw, ev[0], args, self.width, self.height)
            except ValueError as exc:
                messagebox.showerror("Move event", str(exc), parent=self.win)
                return
            if new != self.event_raw:
                self.undo.append(self.snapshot())
                self.redo.clear()
                self.event_raw = new
            self.select_event(ev[0])
            self.update_info()

    def edit_palette_slots(self):
        if (not self.loaded or not self.app.game.FEATURES.edit_rgb
                or not callable(getattr(self.app.game, "edit_map_palette_slots", None))):
            return
        try:
            def changed():
                self.app.refresh_palette()
                self.refresh_palette()

            self.app.game.edit_map_palette_slots(
                self.win, self.app.root, self.app.loaded, self.stage.get(), self.loaded, changed,
                sample=lambda colors: self.app.block_image(self.brush, 4, colors, collision=False))
        except (OSError, ValueError, KeyError, IndexError) as exc:
            messagebox.showerror("Map palette slots", str(exc), parent=self.win)

    def load_palette(self):
        try:
            self.colors, source = self.app.preview_colors(self.stage.get(), self.loaded, self.weather.get())
        except Exception as e:
            self.colors = self.app.colors
            source = "Fallback: " + str(e)
        self.palette_info.set(source)

    def refresh_palette(self):
        self.load_palette()
        self.rebuild_blocks()
        self.rebuild_zoom()
        self.draw()

    def refresh_collision(self):
        if self.collision_mode.get() != "Off" and not self.app.collision:
            messagebox.showwarning("Collision", "No recognised collision list.", parent=self.win)
            self.collision_mode.set("Off")
        self.rebuild_blocks()
        self.rebuild_zoom()
        self.draw()

    def draw_movement(self):
        self.map.delete("movement")
        if self.collision_mode.get() != "Walking" or not self.app.collision:
            return
        step = 8 * self.scale
        for y in range(1, self.height * 4, 2):
            for x in range(0, self.width * 4, 2):
                cx = (x + 0.5) * step
                cy = (y + 0.5) * step
                for dx, dy in ((1, 0), (- 1, 0), (0, 1), (0, - 1)):
                    allowed = walk_edge(
                        self.data,
                        self.width,
                        self.height,
                        self.app.doc.t,
                        self.app.collision.tiles,
                        x,
                        y,
                        dx,
                        dy
                    )
                    color = "#aaa" if allowed is None else "#2be879" if allowed else "#ff5252"
                    self.map.create_line(
                        cx + dx * step * .15,
                        cy + dy * step * .15,
                        cx + dx * step * .85,
                        cy + dy * step * .85,
                        fill=color,
                        width=max(2, self.scale),
                        arrow="last",
                        tags="movement"
                    )
        self.map.tag_raise("selection")

    def rebuild_zoom(self):
        self.map_images = [ImageTk.PhotoImage(self.app.block_image(
            i,
            self.scale,
            self.colors,
            self.collision_mode.get() == "Tiles"
        ), master=self.win) for i in range(len(self.images))]

    def change_zoom(self, event=None):
        self.scale = int(self.zoom.get()[0])
        self.rebuild_zoom()
        self.draw_map()

    @property
    def size(self):
        return 32 * self.scale

    def rebuild_blocks(self):
        scale = int(self.block_zoom.get()[0])
        self.images = [ImageTk.PhotoImage(self.app.block_image(
            i,
            scale,
            self.colors,
            self.collision_mode.get() == "Tiles"
        ), master=self.win) for i in range(len(self.app.doc.t) // 16)]

    def change_block_zoom(self, event=None):
        self.rebuild_blocks()
        self.draw_blocks()
        _, _, row, cols = self.block_geometry
        self.blocks.yview_moveto((self.brush // cols) / max(1, (len(self.images) + cols - 1) // cols))

    def resize_blocks(self, event=None):
        if hasattr(self, "images") and hasattr(self, "block_geometry") and browser_layout(self.blocks.winfo_width(), int(self.block_zoom.get()[0])) != self.block_geometry:
            self.draw_blocks()

    def draw_blocks(self):
        self.blocks.delete("all")
        size, pitch, row, cols = self.block_geometry = browser_layout(self.blocks.winfo_width() if self.blocks.winfo_width() > 1 else 280, int(self.block_zoom.get()[0]))
        for i, im in enumerate(self.images):
            x = i % cols * pitch + 4
            y = i // cols * row + 4
            self.blocks.create_image(x, y, image=im, anchor="nw")
            self.blocks.create_text(x + size // 2, y + size + 10, text=f"{i:02X}", fill=theme.INK, tags=("theme_text",))
            if i == self.brush:
                self.blocks.create_rectangle(x, y, x + size, y + size, outline=theme.ACCENT, tags=("theme_accent",), width=2)
        self.blocks.configure(scrollregion=(
            0,
            0,
            max(self.blocks.winfo_width(), pitch),
            ((len(self.images) + cols - 1) // cols) * row
        ))

    def draw(self):
        self.draw_blocks()
        self.draw_map()

    def draw_map(self):
        self.map.delete("all")
        sz = self.size
        for i, b in enumerate(self.data):
            x = i % self.width * sz
            y = i // self.width * sz
            if b < len(self.map_images):
                self.map.create_image(x, y, image=self.map_images[b], anchor="nw", tags=f"cell{i}")
            else:
                self.map.create_rectangle(x, y, x + sz, y + sz, fill="#dc5096", tags=f"cell{i}")
        if self.grid.get():
            for x in range(self.width + 1):
                self.map.create_line(x * sz, 0, x * sz, self.height * sz, fill="#777", tags="overlay")
            for y in range(self.height + 1):
                self.map.create_line(0, y * sz, self.width * sz, y * sz, fill="#777", tags="overlay")
        self.map.configure(scrollregion=(0, 0, self.width * sz, self.height * sz))
        self.draw_movement()
        self.draw_selection()
        self.draw_events()
        self.update_info()

    def update_info(self):
        state = ("Unsaved resize" if self.resize_pending else "Unsaved"
                 if bytes(self.data) != self.saved or self.event_raw != self.event_saved or self.script_raw != self.script_saved else "Saved")
        layout_note = " | Shared layout" if self.shared_layout else ""
        self.info.set(f"{self.width} × {self.height} | Brush {self.brush:02X} | {state}{layout_note}")

    def draw_selection(self):
        self.map.delete("selection")
        if self.selection:
            x1, y1, x2, y2 = self.selection
            sz = self.size
            self.map.create_rectangle(
                x1 * sz,
                y1 * sz,
                (x2 + 1) * sz,
                (y2 + 1) * sz,
                outline=theme.ACCENT,
                width=3,
                tags=("selection", "theme_accent")
            )

    def pick(self, e):
        _, pitch, row, cols = self.block_geometry
        i = browser_index(
            self.blocks.canvasx(e.x),
            self.blocks.canvasy(e.y),
            pitch,
            row,
            cols,
            len(self.images)
        )
        if i is not None:
            self.brush = i
            self.mode.set("Paint")
            self.draw_blocks()
            self.update_info()

    def index(self, e):
        x = int(self.map.canvasx(e.x) // self.size)
        y = int(self.map.canvasy(e.y) // self.size)
        return y * self.width + x if 0 <= x < self.width and 0 <= y < self.height else None

    def xy(self, i):
        return i % self.width, i // self.width

    def press(self, e):
        i = self.index(e)
        if i is None:
            return
        mode = self.mode.get()
        if mode == "Events":
            self.event_click(e)
            return
        if mode == "Select":
            self.anchor = self.xy(i)
            self.select_to(i)
        elif mode == "Paste":
            self.paste_at(i)
        else:
            self.selection = None
            self.draw_selection()
            self.stroke = self.snapshot()
            self.last = i
            self.paint_cell(i)

    def paint_cell(self, i):
        if self.data[i] == self.brush:
            return
        self.data[i] = self.brush
        x, y = self.xy(i)
        sz = self.size
        self.map.delete(f"cell{i}")
        self.map.create_image(x * sz, y * sz, image=self.map_images[self.brush], anchor="nw", tags=f"cell{i}")
        self.map.tag_raise("overlay")
        self.map.tag_raise("movement")
        self.map.tag_raise("selection")
        self.map.tag_raise("events")
        self.update_info()

    def drag(self, e):
        i = self.index(e)
        if i is None:
            return
        if self.mode.get() == "Select" and self.anchor is not None:
            self.select_to(i)
        elif self.stroke is not None:
            x, y = self.xy(self.last)
            tx, ty = self.xy(i)
            steps = max(abs(tx - x), abs(ty - y), 1)
            for j in range(steps + 1):
                xx = round(x + (tx - x) * j / steps)
                yy = round(y + (ty - y) * j / steps)
                self.paint_cell(yy * self.width + xx)
            self.last = i

    def release(self, e):
        if self.stroke is not None:
            if self.stroke != self.snapshot():
                self.undo.append(self.stroke)
                self.redo.clear()
            self.stroke = None
            self.last = None
            self.draw_movement()
        self.anchor = None

    def select_to(self, i):
        x, y = self.xy(i)
        ax, ay = self.anchor
        self.selection = (min(x, ax), min(y, ay), max(x, ax), max(y, ay))
        self.draw_selection()

    def copy_selection(self):
        if not self.selection:
            return
        x, y, x2, y2 = self.selection
        self.clip = tuple(bytes(self.data[r * self.width + x:r * self.width + x2 + 1]) for r in range(y, y2 + 1))
        self.info.set(f"Copied {x2-x+1} × {y2-y+1} blocks")

    def paste_mode(self):
        if self.clip:
            self.mode.set("Paste")

    def paste_at(self, i):
        if not self.clip:
            return
        x, y = self.xy(i)
        w = len(self.clip[0])
        h = len(self.clip)
        if x + w > self.width or y + h > self.height:
            messagebox.showwarning("Paste", "Selection would extend beyond map boundaries.", parent=self.win)
            return
        if any(b >= len(self.images) for row in self.clip for b in row):
            messagebox.showwarning("Paste", "Selection contains unavailable blocks.", parent=self.win)
            return
        old = self.snapshot()
        for r, row in enumerate(self.clip):
            self.data[(y + r) * self.width + x:(y + r) * self.width + x + w] = row
        if old != self.snapshot():
            self.undo.append(old)
            self.redo.clear()
        self.selection = (x, y, x + w - 1, y + h - 1)
        self.draw_map()

    def sample(self, e):
        i = self.index(e)
        if i is not None and self.data[i] < len(self.images):
            self.brush = self.data[i]
            self.mode.set("Paint")
            self.draw()

    def history(self, redo):
        src, dst = (self.redo, self.undo) if redo else (self.undo, self.redo)
        if src:
            dst.append(self.snapshot())
            data, self.width, self.height, self.resize_pending, self.event_raw, self.script_raw = src.pop()
            self.data = bytearray(data)
            self.selection = None
            self.anchor = None
            self.stroke = None
            self.last = None
            self.event_selected = None
            self.draw()

    def save(self):
        try:
            if self.path.read_bytes() != self.saved:
                raise ValueError("Map changed externally; reopen it.")
            if self.resize_pending:
                plan, warnings = self.resize_pending
                changes = dict(plan)
                changes[self.path] = (self.saved, bytes(self.data))
                write_resize(changes)
                self.saved = bytes(self.data)
                self.resize_pending = None
                self.event_saved = self.event_raw
                self.catalog[self.loaded] = (self.path, self.width, self.height, self.app.loaded)
                self.undo.clear()
                self.redo.clear()
            elif bytes(self.data) != self.saved or self.event_raw != self.event_saved or self.script_raw != self.script_saved:
                changes = {}
                if bytes(self.data) != self.saved:
                    changes[self.path] = (self.saved, bytes(self.data))
                if self.event_raw != self.event_saved:
                    changes[self.event_path] = (self.event_saved, self.event_raw)
                if self.script_raw != self.script_saved:
                    changes[self.script_path] = (self.script_saved, self.script_raw)
                write_resize(changes)
                self.saved = bytes(self.data)
                self.event_saved = self.event_raw
                self.script_saved = self.script_raw
            self.draw()
            return True
        except Exception as e:
            messagebox.showerror("Save map failed", str(e), parent=self.win)
            return False

    def close(self):
        if self.allow():
            self.win.destroy()
