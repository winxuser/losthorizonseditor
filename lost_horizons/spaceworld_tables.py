"""Dialogs for Space World '97 event, collision, connection, and world-map edits."""

import re
import tkinter as tk
from tkinter import messagebox, ttk

from . import spaceworld_source as src
from .games import _spaceworld97 as game
from .source_io import write_resize
from .theme import modal_grab


def form(parent, title, fields, apply, *, new_window=None):
    window = new_window or tk.Toplevel(parent)
    window.title(title)
    window.transient(parent)
    body = ttk.Frame(window, padding=12)
    body.pack(fill="both", expand=True)
    body.columnconfigure(1, weight=1)
    variables = []
    for index, (label, value, choices) in enumerate(fields):
        var = tk.StringVar(window, value=value)
        variables.append(var)
        ttk.Label(body, text=label).grid(row=index, column=0, sticky="w", padx=(0, 12), pady=2)
        field = (ttk.Combobox(body, textvariable=var, values=choices, width=34)
                 if choices else ttk.Entry(body, textvariable=var, width=36))
        field.grid(row=index, column=1, sticky="ew", pady=2)

    def save():
        try:
            apply([var.get().strip() for var in variables])
        except (OSError, ValueError, KeyError, StopIteration) as exc:
            messagebox.showerror(title, str(exc), parent=window)
            return
        window.destroy()

    ttk.Button(body, text="Save", command=save).grid(row=len(fields), column=1, sticky="e", pady=(10, 0))
    ttk.Button(body, text="Cancel", command=window.destroy).grid(row=len(fields), column=0, sticky="w", pady=(10, 0))
    modal_grab(window)
    return window


def resize(editor):
    entry = editor.maps[editor.loaded]
    if editor.shared:
        raise ValueError("This map shares its layout. Give it a separate layout before resizing.")
    title = f"Resize {editor.loaded}"
    fields = [(edge, "0", ()) for edge in ("West", "East", "North", "South")]
    fields += [("Fill metatile (hex)", f"{editor.brush:02X}", ())]

    def apply(values):
        fill = int(values[4], 16)
        if not 0 <= fill < editor.available:
            raise ValueError("Choose a metatile from this map’s tileset.")
        changes = src.resize_map(editor.root, editor.maps, editor.loaded, *map(src.literal, values[:4]), fill)
        write_resize(changes)
        editor.maps = editor.catalog = game.map_catalog(editor.root)
        editor.load()

    win = form(editor.w, title, fields, apply)
    ttk.Label(win, text=f"Current size {entry.width} × {entry.height}. Enter positive values to add blocks and negative values to crop.",
              padding=10, wraplength=390).pack()


def connections(editor):
    root, name = editor.root, editor.loaded
    window = tk.Toplevel(editor.w)
    window.title(f"Connections | {name}")
    window.transient(editor.w)
    body = ttk.Frame(window, padding=12)
    body.pack(fill="both", expand=True)
    targets = sorted(editor.maps)

    def redraw():
        for widget in body.winfo_children():
            widget.destroy()
        raw = src.map_script(root, name).read_bytes()
        current = {row.values[0]: row.values for row in src.rows(raw, {"connection": 4})}
        for i, direction in enumerate(src.DIRECTIONS):
            fields = current.get(direction, (direction, "", "", "0"))
            target, offset = fields[1], fields[3]
            ttk.Label(body, text=direction.title()).grid(row=i, column=0, sticky="w", padx=8, pady=3)
            ttk.Label(body, text=f"{target} ({offset})" if target else "—").grid(row=i, column=1, sticky="w")
            ttk.Button(body, text="Edit…", command=lambda d=direction,t=target,o=offset: edit(d,t,o)).grid(row=i, column=2, padx=8)
            if target:
                ttk.Button(body, text="Remove", command=lambda d=direction: remove(d)).grid(row=i, column=3)
        ttk.Button(body, text="Close", command=window.destroy).grid(row=4, column=3, pady=(8, 0))

    def edit(direction, target, offset):
        def apply(values):
            write_resize(src.connection_changes(root, editor.maps, name, direction, values[0], src.literal(values[1])))
            redraw()
        form(window, f"{direction.title()} connection",
             [("Destination map", target, targets), ("Relative offset (blocks)", offset, ())], apply)

    def remove(direction):
        try:
            write_resize(src.connection_changes(root, editor.maps, name, direction, "", 0))
            redraw()
        except (OSError, ValueError, KeyError) as exc:
            messagebox.showerror("Remove connection", str(exc), parent=window)

    redraw()


def events(editor):
    root, name = editor.root, editor.loaded
    path = src.map_script(root, name)
    limits = src.event_limits(root)
    window = tk.Toplevel(editor.w)
    window.title(f"Map events | {name}")
    window.transient(editor.w)
    window.geometry("790x460")
    items = ttk.Treeview(window, columns=("type", "x", "y", "properties"), show="headings", selectmode="browse")
    for column, label, width in (("type", "Type", 100), ("x", "X", 48), ("y", "Y", 48), ("properties", "Properties", 540)):
        items.heading(column, text=label)
        items.column(column, width=width)
    items.pack(fill="both", expand=True, padx=10, pady=8)
    buttons = ttk.Frame(window, padding=8)
    buttons.pack(fill="x")
    raw = b""
    entries = []

    def refresh():
        nonlocal raw, entries
        raw = path.read_bytes()
        entries = src.event_rows(raw)
        items.delete(*items.get_children())
        for i, row in enumerate(entries):
            items.insert("", "end", iid=str(i), values=(row.command.removesuffix("_event"),
                                                        *row.values[:2], ", ".join(row.values[2:])))

    def edit(kind=None):
        selected = items.selection()
        row = entries[int(selected[0])] if selected and kind is None else None
        if row is None and kind is None:
            return
        if row:
            kind = row.command
            values = row.values
        elif kind == "warp_event":
            values = ("0", "0", editor.maps[name].constant, "1", "0")
        elif kind == "bg_event":
            values = ("0", "0", "1")
        else:
            values = ("0", "0", "SPRITE_YOUNGSTER", "SPRITEMOVEFN_TURN_DOWN",
                      "0", "0", "-1", "-1", "0", "0", "0", "0", "0", "0")
        choices = {}
        if kind == "warp_event":
            choices[2] = sorted(item.constant for item in editor.maps.values())
        elif kind == "object_event":
            constants = (root / "constants/sprite_constants.asm").read_text()
            movement = (root / "constants/map_object_constants.asm").read_text()
            choices[2] = sorted(set(re.findall(r"\bSPRITE_[A-Z0-9_]+\b", constants)))
            choices[3] = sorted(set(re.findall(r"\bSPRITEMOVEFN_[A-Z0-9_]+\b", movement)))
        fields = [(label, value, choices.get(i, ()))
                  for i, (label, value) in enumerate(zip(src.EVENT_FIELDS[kind], values))]
        original = raw

        def apply(new):
            src.validate_event(new, kind, editor.maps[name], root, editor.maps, original, row.values if row else None)
            updated = src.replace_row(original, row, new) if row else src.append_event(original, kind, new, limits[kind])
            changes = src.with_bank_growth(root, {path: (original, updated)},
                                           {src.map_section(root, name): src.event_growth(original, updated)})
            write_resize(changes)
            refresh()

        form(window, kind.replace("_", " ").title(), fields, apply)

    def remove():
        selected = items.selection()
        if not selected:
            return
        row = entries[int(selected[0])]
        if not messagebox.askyesno("Remove event", f"Remove this {row.command}?", parent=window):
            return
        try:
            updated = src.remove_event(root, editor.maps, name, raw, row)
            write_resize({path: (raw, updated)})
            refresh()
        except (OSError, ValueError, KeyError) as exc:
            messagebox.showerror("Remove event", str(exc), parent=window)

    refresh()
    items.bind("<Double-1>", lambda _: edit())
    for title, action in (("Edit…", edit), ("Add warp…", lambda: edit("warp_event")),
                          ("Add sign…", lambda: edit("bg_event")), ("Add object…", lambda: edit("object_event")),
                          ("Remove", remove), ("Close", window.destroy)):
        ttk.Button(buttons, text=title, command=action).pack(side="left", padx=3)


def collision(editor):
    tileset = editor.tilesets[editor.loaded]
    path = src.collision_path(tileset)
    raw = path.read_bytes()
    rows = src.rows(raw, {"tilecoll": 4})
    index = int(editor.block.get(), 16)
    if index >= len(rows):
        raise ValueError("This metatile has no collision table entry.")
    row = rows[index]
    options = src.collision_choices(editor.root)

    def apply(values):
        for value in values:
            parts = [part.strip() for part in value.split("|")]
            if parts[0] not in options or parts[1:] not in ([], ["COLLFLAG_ENCOUNTER"]):
                raise ValueError("Choose a collision constant, optionally with COLLFLAG_ENCOUNTER.")
        write_resize({path: (raw, src.replace_row(raw, row, values))})
        editor.update_status()

    form(editor.w, f"Collision | {tileset.name} {index:02X}",
         list(zip(("Top left", "Top right", "Bottom left", "Bottom right"),
                  row.values, [options] * 4)), apply)


def locations(editor, spawn=False):
    window = tk.Toplevel(editor.w)
    title = "Fly and debug spawn points" if spawn else "Town-map landmark positions"
    window.title(title)
    window.transient(editor.w)
    body = ttk.Frame(window, padding=10)
    body.pack(fill="both", expand=True)
    book = ttk.Treeview(body, columns=("name", "x", "y"), show="headings", selectmode="browse", height=14)
    for column, heading, width in (("name", "Location", 240), ("x", "X", 60), ("y", "Y", 60)):
        book.heading(column, text=heading)
        book.column(column, width=width)
    scroll = ttk.Scrollbar(body, command=book.yview)
    book.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    book.pack(fill="both", expand=True)
    path = editor.root / "data/maps" / ("spawn_points.asm" if spawn else "landmarks.asm")
    raw = b""
    entries = []
    maps = {entry.constant: entry for entry in game.map_catalog(editor.root).values()} if spawn else {}

    def refresh():
        nonlocal raw, entries
        raw = path.read_bytes()
        entries = ([row for row in src.rows(raw, {"spawn": 3}) if row.values[0] in maps] if spawn
                   else [row for row in src.landmark_rows(raw) if row.label != "LANDMARK_NONE"])
        book.delete(*book.get_children())
        for index, row in enumerate(entries):
            name = row.values[0] if spawn else row.label.removeprefix("LANDMARK_")
            book.insert("", "end", iid=str(index), values=(name, *row.values[-2:]))

    def edit():
        selected = book.selection()
        if not selected:
            return
        row = entries[int(selected[0])]
        original = raw

        def apply(coords):
            if spawn:
                x, y = map(src.literal, coords)
                entry = maps[row.values[0]]
                if not (0 <= x < entry.width * 2 and 0 <= y < entry.height * 2):
                    raise ValueError("The spawn coordinates must be inside the destination map.")
                coords = [row.values[0], *coords]
            else:
                src.check_landmark(coords)
            write_resize({path: (original, src.replace_row(original, row, coords))})
            refresh()
            if not spawn:
                editor.draw_landmarks()

        form(window, row.values[0] if spawn else row.label,
             [("X", row.values[-2], ()), ("Y", row.values[-1], ())], apply)

    refresh()
    book.bind("<Double-1>", lambda _: edit())
    ttk.Button(window, text="Edit coordinates…", command=edit).pack(side="left", padx=10, pady=6)
    ttk.Button(window, text="Close", command=window.destroy).pack(side="right", padx=10, pady=6)


def independent_layout(editor):
    entry = editor.maps[editor.loaded]
    if not editor.shared and len(entry.read()) == entry.width * entry.height:
        messagebox.showinfo("Map layout", "This map already has an independent layout.", parent=editor.w)
        return
    if messagebox.askyesno("Independent layout", "Give this map its own copy of the layout?", parent=editor.w):
        write_resize(src.separate_layout(editor.root, editor.maps, editor.loaded))
        editor.maps = editor.catalog = game.map_catalog(editor.root)
        editor.load()


def sprite_sets(parent, root):
    path = root / "data/maps/sprite_sets.asm"
    window = tk.Toplevel(parent)
    window.title("Space World ’97 | Outdoor Sprite Sets")
    window.transient(parent)
    toolbar = ttk.Frame(window, padding=12)
    toolbar.pack(fill="x")
    raw = path.read_bytes()
    groups, sets = src.sprite_set_rows(raw)
    group = tk.StringVar(window, value=next(iter(groups)))
    selected = tk.StringVar(window)
    group_select = ttk.Combobox(toolbar, textvariable=group, values=list(groups), state="readonly", width=26)
    group_select.pack(side="left")
    choices = tuple(f"${i:02X}" for i in sets)
    set_select = ttk.Combobox(toolbar, textvariable=selected, values=choices, state="readonly", width=7)
    set_select.pack(side="left", padx=8)
    sprite_options = sorted(set(re.findall(r"\bSPRITE_[A-Z0-9_]+\b", (root / "constants/sprite_constants.asm").read_text())))
    slots = [tk.StringVar(window) for _ in range(10)]
    table = ttk.Frame(window, padding=(12, 0, 12, 8))
    table.pack(fill="both", expand=True)
    for i, slot in enumerate(slots):
        ttk.Label(table, text=f"{i+1:02d}").grid(row=i, column=0, padx=6)
        ttk.Combobox(table, textvariable=slot, values=sprite_options, width=34).grid(row=i, column=1, sticky="ew")

    def refresh_slots(*_):
        for widget, row in zip(slots, sets[src.literal(selected.get())]):
            widget.set(row.values[0])

    def select_group(*_):
        selected.set(f"${src.literal(groups[group.get()].values[0]):02X}")
        refresh_slots()

    def save():
        nonlocal raw, groups, sets
        try:
            names = [slot.get() for slot in slots]
            if any(name not in sprite_options for name in names):
                raise ValueError("Choose a sprite constant for every slot.")
            set_id = src.literal(selected.get())
            updated = src.replace_row(raw, groups[group.get()], (selected.get(),))
            originals = sets[set_id]
            for row, value in zip(originals, names):
                updated = src.replace_row(updated, row, (value,))
            if updated != raw:
                write_resize({path: (raw, updated)})
                raw = updated
                groups, sets = src.sprite_set_rows(raw)
            status.set("Saved. Every map group using this set shares its sprite slots.")
        except (OSError, ValueError, KeyError) as exc:
            messagebox.showerror("Sprite sets", str(exc), parent=window)

    status = tk.StringVar(window, value="Sprite slots are shared by every map group assigned to the set.")
    ttk.Label(window, textvariable=status, padding=8, wraplength=420).pack(fill="x")
    ttk.Button(toolbar, text="Save", command=save).pack(side="left", padx=4)
    ttk.Button(toolbar, text="Close", command=window.destroy).pack(side="left")
    group_select.bind("<<ComboboxSelected>>", select_group)
    set_select.bind("<<ComboboxSelected>>", refresh_slots)
    select_group()


def new_map(editor, duplicate=False):
    entry = editor.maps[editor.loaded]
    fields = [("Map name", "", ()), ("Map constant", "", ())]
    if not duplicate:
        fields += [("Width (blocks)", str(entry.width), ()),
                   ("Height (blocks)", str(entry.height), ()),
                   ("Fill metatile (hex)", f"{editor.brush:02X}", ())]

    def apply(values):
        name, constant = values[:2]
        if duplicate:
            width, height, fill = entry.width, entry.height, editor.brush
        else:
            width, height, fill = src.literal(values[2]), src.literal(values[3]), int(values[4], 16)
        write_resize(src.create_map(editor.root, editor.maps, editor.loaded, name, constant,
                                   width, height, fill, copy_layout=duplicate))
        editor.maps = editor.catalog = game.map_catalog(editor.root)
        editor.map_picker.configure(values=sorted(editor.maps))
        editor.selection.set(name)
        editor.load()

    title = "Duplicate map layout" if duplicate else "New map"
    win = form(editor.w, title, fields, apply)
    ttk.Label(win, text="Appends the map to the selected map’s group. The new map starts with empty event tables.",
              padding=10, wraplength=390).pack()


def delete_map(editor):
    name = editor.loaded
    if not messagebox.askyesno("Remove map", f"Remove {name} from the project? Source backups will be created.",
                               parent=editor.w):
        return
    write_resize(src.delete_map(editor.root, editor.maps, name))
    editor.maps = editor.catalog = game.map_catalog(editor.root)
    editor.map_picker.configure(values=sorted(editor.maps))
    editor.selection.set(next(iter(editor.maps)))
    editor.load()


def unused_assets(editor):
    from .spaceworld_cleanup import plan_cleanup
    from .unused_assets_dialog import format_ids, parse_keep_ids

    window = tk.Toplevel(editor.w)
    window.title(f"Unused assets | {editor.loaded}")
    window.transient(editor.w)
    body = ttk.Frame(window, padding=12)
    body.pack(fill="both", expand=True)
    keep_blocks, keep_tiles = tk.StringVar(window), tk.StringVar(window)
    for i, (label, var) in enumerate((("Keep metatiles (hex)", keep_blocks),
                                     ("Keep PNG tiles (hex)", keep_tiles))):
        ttk.Label(body, text=label).grid(row=i, column=0, sticky="w", padx=4, pady=4)
        ttk.Entry(body, textvariable=var, width=45).grid(row=i, column=1, columnspan=2, sticky="ew")
    report = tk.StringVar(window)
    ttk.Label(body, textvariable=report, wraplength=540, justify="left").grid(row=2, column=0, columnspan=3, pady=8)
    previous = None

    def invalidate(*_):
        nonlocal previous
        previous = None
        apply_button.configure(state="disabled")

    def make_plan():
        return plan_cleanup(editor.root, editor.tilesets[editor.loaded],
                            parse_keep_ids(keep_blocks.get()), parse_keep_ids(keep_tiles.get()))

    def preview():
        nonlocal previous
        invalidate()
        try:
            previous = make_plan()
        except (OSError, ValueError) as exc:
            report.set(str(exc))
            return
        changes, blocks, tiles = previous
        report.set(f"Metatiles to clear: {format_ids(blocks)}\nPNG tiles to mark: {format_ids(tiles)}"
                   "\nTile IDs here are positions in the source PNG. Common exterior tiles are kept.")
        if changes:
            apply_button.configure(state="normal")

    def apply():
        try:
            if not previous or make_plan() != previous:
                raise ValueError("Source changed. Preview cleanup again.")
            if not messagebox.askyesno("Unused assets", "Apply cleanup and create source backups?", parent=window):
                return
            write_resize(previous[0])
            editor.load()
            window.destroy()
        except (OSError, ValueError) as exc:
            report.set(str(exc))

    ttk.Button(body, text="Preview cleanup", command=preview).grid(row=3, column=0, sticky="w")
    apply_button = ttk.Button(body, text="Apply cleanup", command=apply, state="disabled")
    apply_button.grid(row=3, column=1)
    ttk.Button(body, text="Close", command=window.destroy).grid(row=3, column=2, sticky="e")
    keep_blocks.trace_add("write", invalidate)
    keep_tiles.trace_add("write", invalidate)
    preview()


def landmark_names(editor):
    path = editor.root / "data/maps/landmark_names.asm"
    raw = path.read_bytes()
    text = raw.decode()
    name_pattern = re.compile(r'(?m)^([ \t]*db[ \t]+")([^"\n]+)@("[ \t]*;[ \t]*)(\w+)')
    entries = list(name_pattern.finditer(text))
    labels = [match[4] for match in entries]
    if not entries or len(set(labels)) != len(labels):
        raise ValueError("Could not read the prototype’s location-name table.")
    charmap = (editor.root / "constants/charmap.asm").read_text()
    chars = sorted(set(re.findall(r'(?m)^\s*charmap\s+"([^"\n]+)"\s*,', charmap)), key=len, reverse=True)
    tokens = re.compile("|".join(map(re.escape, chars)))

    def length(value):
        if any(c in value for c in ('"', '@', '\\', '\n')) or not value:
            raise ValueError("Enter a nonempty name without quotes, @, or escapes.")
        n = offset = 0
        while offset < len(value):
            match = tokens.match(value, offset)
            if not match:
                raise ValueError(f"Character not in the prototype's charmap: {value[offset]!r}.")
            offset = match.end()
            n += 1
        return n

    selector = tk.Toplevel(editor.w)
    selector.title("Location names")
    selector.transient(editor.w)
    body = ttk.Frame(selector, padding=12)
    body.pack(fill="both", expand=True)
    select = ttk.Combobox(body, values=labels, state="readonly", width=35)
    select.pack(side="left", padx=4)
    select.current(0)

    def edit():
        current = path.read_bytes()
        value = current.decode()
        row = next(m for m in name_pattern.finditer(value) if m[4] == select.get())

        def apply(values):
            replacement = values[0]
            delta = length(replacement) - length(row[2])
            updated = value[:row.start(2)] + replacement + value[row.end(2):]
            changes = src.with_bank_growth(editor.root, {path: (current, updated.encode())}, {"Debug": delta})
            write_resize(changes)

        form(selector, row[4], [("Location name", row[2], ())], apply)

    ttk.Button(body, text="Edit…", command=edit).pack(side="left")
    ttk.Button(body, text="Close", command=selector.destroy).pack(side="left", padx=4)


def map_properties(editor):
    path = editor.root / "data/maps/maps.asm"
    table = src.rows(path.read_bytes(), {"map": 4})
    row = next(row for row in table if row.values[0] == editor.loaded)
    tilesets = game.tileset_catalog(editor.root)
    landmarks = sorted(set(re.findall(r"(?m)^\s*const\s+(LANDMARK_\w+)\b",
                                     (editor.root / "constants/landmark_constants.asm").read_text())))
    environments = sorted({r.values[2] for r in table})

    def apply(values):
        write_resize(src.map_properties(editor.root, editor.maps, editor.loaded, values, tilesets))
        editor.maps = editor.catalog = game.map_catalog(editor.root)
        editor.load()

    form(editor.w, f"Map properties | {editor.loaded}",
         list(zip(("Tileset", "Environment", "Landmark"), row.values[1:],
                  (tuple(tilesets), environments, landmarks))), apply)


def validate_map(editor):
    name, root = editor.loaded, editor.root
    entry = editor.maps[name]
    raw = entry.read()
    blocks = entry.tileset.blocks()
    tiles = entry.tileset.tiles(entry.exterior)
    issues = []
    for block in sorted(set(raw[:entry.width * entry.height])):
        if block >= len(blocks) // 16:
            issues.append(f"Metatile {block:02X} is outside the tileset.")
        elif any(tile >= len(tiles) for tile in blocks[block*16:(block+1)*16]):
            issues.append(f"Metatile {block:02X} uses a tile outside the graphics loaded for this map.")
    events = src.map_script(root, name).read_bytes()
    for row in src.event_rows(events):
        try:
            src.validate_event(row.values, row.command, entry, root, editor.maps, events)
        except (ValueError, OSError) as exc:
            issues.append(f"Line {row.line + 1}: {exc}")
    for row in src.rows(events, {"connection": 4}):
        try:
            direction, target, constant, offset = row.values
            src.validate_connection(editor.maps, name, target, direction, src.literal(offset))
            if editor.maps[target].constant != constant:
                issues.append(f"Line {row.line + 1}: connection names a different destination constant.")
        except (ValueError, KeyError) as exc:
            issues.append(f"Line {row.line + 1}: {exc}")
    messagebox.showinfo(f"Validate {name}", "\n".join(issues) if issues else (
        "Layout, metatiles, events and connections passed the source checks."), parent=editor.w)
