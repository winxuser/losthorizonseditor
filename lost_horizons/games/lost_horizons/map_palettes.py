"""Lost Horizons map palette library and hardware-slot assignments."""

import re
import tkinter as tk
from tkinter import messagebox, ttk

from PIL import ImageTk

from ...map_data import map_ids
from ...map_palettes import OUTDOOR
from ...palette_data import RGBPaletteSource
from ...source_io import asm_lines, source_path, write_resize
from ...theme import modal_grab
from ...tilesets import NAMES, TILESET_IDS


STAGES = ("Day", "Midday", "Late Day", "Afternoon", "Sunset", "Dusk", "Night",
          "Midnight", "Late Night", "Dawn", "Sunrise", "Morning")


def stage_suffix(stage):
    return "" if stage == "Day" else "_" + stage.lower().replace(" ", "_")


def stage_label(stage):
    return "" if stage == "Day" else stage.replace(" ", "")


def map_stages(root, entries=None, *, context_preview=False):
    return [stage for stage in STAGES
            if (root / "color/data" / ("map_palettes" + stage_suffix(stage) + ".asm")).is_file()] or ["Day"]


def stage_for_tileset(root, tileset, stage):
    actual = "Night" if tileset == "forest" else stage if tileset in OUTDOOR else "Day"
    return actual if actual in map_stages(root) else "Day"


def number(token):
    return int(token[1:], 16) if token.startswith("$") else int(token, 10)


class PaletteLibrary:
    def __init__(self, root):
        self.root = root
        self.folder = root / "color/data"
        path = source_path(root, self.folder / "map_palette_constants.asm")
        self.symbols = {}
        self.names = {}
        index = 0
        started = False
        aliases = []
        for line in path.read_text().splitlines():
            code, _, comment = line.partition(";")
            code = code.strip()
            if match := re.fullmatch(r"const_def(?:\s+(\S+))?", code):
                if started:
                    break
                index = number(match[1]) if match[1] else 0
                started = True
            elif started and (match := re.fullmatch(r"const\s+(\w+)", code)):
                name = match[1]
                self.symbols[name] = index
                self.names[index] = name
                # The expanded table gives the reserved IDs descriptive aliases.
                label = re.search(r"\b[0-9A-Fa-f]{2}:\s*([A-Z][A-Z0-9_]+)", comment)
                if name.startswith("MAP_PALETTE_") and label:
                    self.names[index] = label[1]
                index += 1
            elif started and (match := re.fullmatch(r"DEF\s+(\w+)\s+EQU\s+(\w+)", code)):
                aliases.append(match.groups())
            elif started and code.startswith("const_skip"):
                args = code.split()
                index += number(args[1]) if len(args) > 1 else 1
        for symbol, target in aliases:
            if target in self.symbols:
                self.symbols[symbol] = self.symbols[target]
                if target.startswith("MAP_PALETTE_"):
                    self.names[self.symbols[target]] = symbol
        if not self.names or set(self.names) != set(range(len(self.names))):
            raise ValueError("Expected consecutive map palette IDs.")
        # Only the game defines how many source entries can be selected.
        self.count = len(self.names)

    def resolve(self, token):
        value = self.symbols[token] if token in self.symbols else number(token)
        if not 0 <= value < self.count:
            raise ValueError(f"Map palette ID out of range: {token}")
        return value

    def operand(self, index):
        name = self.names[index]
        if self.symbols.get(name) == index:
            return name
        return next(key for key, value in self.symbols.items() if value == index)

    def label(self, index):
        return f"${index:02X} | {self.names[index]}"

    def document(self, stage):
        path = source_path(self.root, self.folder / ("map_palettes" + stage_suffix(stage) + ".asm"))
        doc = RGBPaletteSource(path, "map")
        if len(doc.groups) != self.count:
            raise ValueError(f"{path.name}: expected {self.count} map palettes, found {len(doc.groups)}.")
        doc.names = [self.names[i] for i in range(self.count)]
        doc.map_palette_source = True
        return doc

    def colors(self, stage):
        doc = self.document(stage)
        return [[tuple(v * 255 // 31 for v in doc.colors[i]) for i in group] for group in doc.groups]


def tileset_constant(root, tileset, map_name=None):
    if map_name:
        path = source_path(root, root / "data/maps/headers" / (map_name + ".asm"))
        for line in asm_lines(path):
            if match := re.match(r"map_header\s+\w+\s*,\s*\w+\s*,\s*(\w+)", line):
                if match[1] in TILESET_IDS:
                    return match[1]
    return TILESET_IDS[NAMES.index(tileset)]


def section(text, label):
    head = re.search(r"(?m)^" + re.escape(label) + r"::?[ \t]*(?:;[^\r\n]*)?\r?$", text)
    if not head:
        raise ValueError("Missing palette table: " + label)
    tail = re.search(r"(?m)^\w+::?", text[head.end():])
    end = head.end() + tail.start() if tail else len(text)
    return head.end(), text[head.end():end]


def row_section(text, label):
    """Legacy palette sets may use consecutive labels for the same eight bytes."""
    while True:
        start, body = section(text, label)
        if re.search(r"(?m)^[ \t]*db[ \t]", body):
            return label, start, body
        if any(line.split(";", 1)[0].strip() for line in body.splitlines()):
            raise ValueError("Invalid palette row: " + label)
        following = re.match(r"(\w+)::?", text[start + len(body):])
        if not following:
            raise ValueError("Empty palette row: " + label)
        label = following[1]


class PaletteSlots:
    def __init__(self, library, tileset, map_name=None, constant=None):
        self.library = library
        self.tileset = tileset
        self.constant = constant or tileset_constant(library.root, tileset, map_name)
        file = source_path(library.root, library.folder / "map_palette_sets.asm")
        raw = file.read_bytes()
        text = raw.decode()
        _, body = section(text, "MapPaletteSets")
        pointers = []
        for line in body.splitlines():
            code = line.split(";", 1)[0].strip()
            if code.startswith("dw "):
                pointers.extend(token.strip() for token in code[3:].split(","))
        index = TILESET_IDS.index(self.constant)
        if index >= len(pointers):
            raise ValueError(f"No palette set for {self.constant}")
        self.label = pointers[index]
        self.shared = [TILESET_IDS[i] for i, label in enumerate(pointers)
                       if label == self.label and i < len(TILESET_IDS)]
        if not re.search(r"(?m)^" + re.escape(self.label) + r"::?", text):
            file = source_path(library.root, library.folder / "overworld_palette_profiles.asm")
            raw = file.read_bytes()
            text = raw.decode()
        self.path, self.raw, self.text = file, raw, text
        canonical, start, body = row_section(text, self.label)
        self.shared = []
        for i, label in enumerate(pointers):
            if i >= len(TILESET_IDS):
                break
            try:
                same = row_section(text, label)[0] == canonical
            except ValueError:
                same = False
            if same:
                self.shared.append(TILESET_IDS[i])
        self.spans, self.ids = [], []
        for line in re.finditer(r"(?m)^[ \t]*db[ \t]+([^;\r\n]+)", body):
            if not re.fullmatch(r"\s*(?:\w+|\$[0-9a-fA-F]+)(?:\s*,\s*(?:\w+|\$[0-9a-fA-F]+))*\s*", line[1]):
                raise ValueError("Unsupported palette slot operand.")
            for match in re.finditer(r"\w+|\$[0-9a-fA-F]+", line[1]):
                if len(self.ids) == 8:
                    if "ASSERT" in body:
                        raise ValueError(f"{self.label}: unexpected additional hardware palette slot.")
                    break
                token = match[0]
                self.ids.append(library.resolve(token))
                self.spans.append((start + line.start(1) + match.start(),
                                   start + line.start(1) + match.end()))
        if len(self.ids) != 8:
            raise ValueError(f"{self.label}: expected eight hardware slots, found {len(self.ids)}.")

    def replacement(self, ids):
        if len(ids) != 8 or any(not isinstance(i, int) or not 0 <= i < self.library.count for i in ids):
            raise ValueError("Expected eight valid source palette IDs.")
        result = self.text
        for (a, b), old, new in reversed(list(zip(self.spans, self.ids, ids))):
            if old != new:
                result = result[:a] + self.library.operand(new) + result[b:]
        return result.encode()

    def save(self, ids):
        updated = self.replacement(ids)
        if updated != self.raw:
            write_resize({self.path: (self.raw, updated)})


def roof_colors(root, map_name, stage):
    path = source_path(root, root / "data/maps/headers" / (map_name + ".asm"))
    constant = next((m[1] for line in asm_lines(path)
                     if (m := re.match(r"map_header\s+\w+\s*,\s*(\w+)\s*,", line))), None)
    group, index = map_ids(root)[constant]
    if group not in ("MAPGROUP_NIHON", "MAPGROUP_REGION_2"):
        raise ValueError("No town roof table for this map group")
    path = source_path(root, root / "color/data" / ("roofpalettes" + stage_suffix(stage) + ".asm"))
    prefix = "Region2" if group == "MAPGROUP_REGION_2" else ""
    text = path.read_text()
    _, body = section(text, prefix + "RoofPalettes" + stage_label(stage))
    pointers = [token.strip() for line in body.splitlines()
                if (code := line.split(";", 1)[0].strip()).startswith("dw ")
                for token in code[3:].split(",")]
    if index >= len(pointers):
        raise ValueError("Map has no town roof entry")
    label = pointers[index]
    _, body = section(text, label)
    colors = []
    for line in body.splitlines():
        code = line.split(";", 1)[0].strip()
        if code.startswith("RGB "):
            colors.append(tuple(number(v.strip()) * 255 // 31 for v in code[4:].split(",")))
    if len(colors) != 2 or any(len(c) != 3 or any(not 0 <= v <= 255 for v in c) for c in colors):
        raise ValueError("Invalid roof RGB values")
    return colors, label


def resolve_colors(library, slots, stage, map_name=None, ids=None, library_colors=None):
    ids = slots.ids if ids is None else ids
    actual = stage_for_tileset(library.root, slots.tileset, stage)
    library_colors = library.colors(actual) if library_colors is None else library_colors
    result = [list(library_colors[i]) for i in ids]
    source = actual + " source palettes"
    # The current ROM only applies town-specific roof colours when slot 6
    # still references OUTDOOR_ROOF. A custom source palette must stay intact.
    if map_name and slots.tileset in OUTDOOR and ids[6] == library.symbols.get("OUTDOOR_ROOF"):
        try:
            roof, label = roof_colors(library.root, map_name, actual)
            result[6][1:3] = roof
            source += " | " + label
        except (OSError, ValueError, KeyError, IndexError):
            pass
    return result, source


def map_colors(root, name, stage, map_name=None, *, context_preview=False, entries=None):
    library = PaletteLibrary(root)
    slots = PaletteSlots(library, name, map_name)
    return resolve_colors(library, slots, stage, map_name)


def map_slot_labels(root, tileset, map_name=None):
    library = PaletteLibrary(root)
    return [f"${i:02X}" for i in PaletteSlots(library, tileset, map_name).ids]


def map_palette_document(root, path):
    suffix = path.stem.removeprefix("map_palettes")
    stage = suffix[1:].replace("_", " ").title() if suffix else "Day"
    return PaletteLibrary(root).document(stage)


def palette_documents(root):
    folder = root / "color/data"
    if not (folder / "map_palette_constants.asm").is_file():
        return [], []
    library = PaletteLibrary(root)
    docs, errors = [], []
    for stage in map_stages(root):
        try:
            doc = library.document(stage)
            docs.append((doc, [library.label(i) for i in range(library.count)]))
        except (OSError, ValueError) as exc:
            errors.append(str(exc))
    return docs, errors


def edit_map_palette_slots(parent, root, tileset, stage, map_name, on_saved, sample=None):
    library = PaletteLibrary(root)
    slots = PaletteSlots(library, tileset, map_name)
    win = tk.Toplevel(parent)
    win.title("Lost Horizons | Tileset palette slots")
    win.transient(parent)
    ttk.Label(win, text=f"{slots.constant} — {slots.label}", font=("TkDefaultFont", 13, "bold")).pack(padx=12, pady=8)
    ttk.Label(win, text=f"{library.count} source palettes • 8 hardware BG slots\n"
              "Each tile selects a slot. Changing its source affects every map using this palette set.",
              wraplength=700).pack(padx=12)
    lighting = tk.StringVar(win, value=stage if stage in map_stages(root) else "Day")
    ctl = ttk.Frame(win, padding=8)
    ctl.pack(fill="x")
    ttk.Label(ctl, text="Lighting preview").pack(side="left")
    combo = ttk.Combobox(ctl, values=map_stages(root), textvariable=lighting, state="readonly", width=14)
    combo.pack(side="left", padx=5)
    table = ttk.Frame(win, padding=8)
    table.pack(fill="x")
    options = [library.label(i) for i in range(library.count)]
    boxes, swatches = [], []

    def ids():
        return [box.current() for box in boxes]

    for i, current in enumerate(slots.ids):
        ttk.Label(table, text=f"BG {i}" + (" (roof)" if i == 6 else " (text)" if i == 7 else "")).grid(row=i, column=0, sticky="w", padx=5, pady=3)
        box = ttk.Combobox(table, state="readonly", values=options, width=36)
        box.grid(row=i, column=1, sticky="ew", pady=3)
        box.current(current)
        boxes.append(box)
        canvas = tk.Canvas(table, width=128, height=24, highlightthickness=0)
        canvas.grid(row=i, column=2, padx=8)
        swatches.append(canvas)
    table.columnconfigure(1, weight=1)
    preview = ttk.Label(win)
    preview.pack(pady=4)
    status = tk.StringVar(win)
    ttk.Label(win, textvariable=status, wraplength=700).pack(padx=12, pady=4)

    def redraw(event=None):
        try:
            colors, source = resolve_colors(library, slots, lighting.get(), map_name, ids())
            for canvas, palette in zip(swatches, colors):
                canvas.delete("all")
                for i, color in enumerate(palette):
                    canvas.create_rectangle(i*32, 0, (i+1)*32, 24, fill="#%02x%02x%02x" % color, outline="")
            if sample:
                preview.photo = ImageTk.PhotoImage(sample(colors), master=win)
                preview.configure(image=preview.photo)
            status.set(source + (" | Unsaved assignments" if ids() != slots.ids else " | Saved assignments"))
        except (OSError, ValueError, KeyError, IndexError) as exc:
            status.set(str(exc))

    def close():
        if ids() != slots.ids and not messagebox.askyesno("Discard assignments?", "Discard unsaved palette slot assignments?", parent=win):
            return
        win.destroy()

    def save():
        if ids() != slots.ids:
            shared = ", ".join(slots.shared)
            if not messagebox.askyesno("Save palette slots", "Save source palette assignments for " + shared +
                                       "? All maps using this set will be affected. A backup will be made.", parent=win):
                return
        try:
            slots.save(ids())
            win.destroy()
            on_saved()
        except (OSError, ValueError) as exc:
            messagebox.showerror("Save palette slots", str(exc), parent=win)

    for box in [combo, *boxes]:
        box.bind("<<ComboboxSelected>>", redraw)
    buttons = ttk.Frame(win, padding=8)
    buttons.pack(fill="x")
    ttk.Button(buttons, text="Save assignments", command=save).pack(side="left")
    ttk.Button(buttons, text="Cancel", command=close).pack(side="right")
    win.protocol("WM_DELETE_WINDOW", close)
    redraw()
    modal_grab(win)
    parent.wait_window(win)
