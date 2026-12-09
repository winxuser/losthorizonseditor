#!/usr/bin/env python3
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog, colorchooser
from pathlib import Path
from PIL import Image, ImageTk, ImageDraw
from collections import Counter
import os, sys, time, shutil, re, subprocess
import importlib
import json
import in_context_preview
NAMES = "overworld reds_house mart forest reds_house gym pokecenter gym house gate gate underground gate ship ship_port cemetery interior cavern lobby mansion lab club facility plateau trashedhouse old_city west_city_ts birdon_ts font_ts hightech_ts kanto_ts north_city_ts south_city_ts tower traditional_house beach_house".split()
STAGES = {
    "Day": "MapPalettes",
    "Morning": "MapPalettesMorning",
    "Afternoon": "MapPalettesAfternoon",
    "Night": "MapPalettesNight"
}
LABELS = "Gray Red Green Water Yellow Brown Roof Text".split()
DEFAULT = [
    "f4f0dc b8b5aa 626575 292832",
    "ffecd7 eaa182 ad4048 362a32",
    "f4f0dc a2db75 408d45 203b32",
    "f4f0dc 85c9ee 3067bc 22355e",
    "fff1cd e9ca64 b08036 513a28",
    "ffefd0 d7a060 965331 412c27",
    "ffecd7 e5bc65 a06c37 44342c",
    "ffffff b8b8b8 606060 101010"
]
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


def settings_menu(window):
    menu = tk.Menu(window, tearoff=False)
    menu.add_command(label="Settings", command=lambda: settings_dialog(window))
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


def decode(raw):
    if len(raw) % 16:
        raise ValueError("Invalid 2bpp length")
    return [tuple(((raw[i + y * 2] >> (7 - x)) & 1) | (((raw[i + y * 2 + 1] >> (7 - x)) & 1) << 1) for y in range(8) for x in range(8)) for i in range(0, len(raw), 16)]


def asm_lines(path):
    return [line.split(";", 1)[0].strip() for line in path.read_text().splitlines() if line.split(";", 1)[0].strip()]


def source_tiles(path):
    # RGBDS graphics use lightest to darkest colour indices.
    # Preserve absolute grayscale levels, even in single-colour sheets.
    with Image.open(path) as src:
        im = src.convert("RGB")
    w, h = im.size
    if w % 8 or h % 8:
        raise ValueError(f"{path.name}: dimensions must be multiples of 8")
    colors = im.getcolors(4)
    if colors is None:
        raise ValueError(f"{path.name}: more than four colours")
    rgb = [c for _, c in colors]
    if all(r == g == b for r, g, b in rgb):
        levels = {c: round((255 - c[0]) * 3 / 255) for c in rgb}
        if len(set(levels.values())) != len(rgb):
            levels = {c: i for i, c in enumerate(sorted(rgb, reverse=True))}
    else:
        levels = {c: i for i, c in enumerate(sorted(
            rgb,
            key=lambda c: 299 * c[0] + 587 * c[1] + 114 * c[2],
            reverse=True
        ))}
    return [tuple(levels[im.getpixel((x + dx, y + dy))] for dy in range(8) for dx in range(8))
        for y in range(0, h, 8) for x in range(0, w, 8)][:96]
PROFILES = {
    "vanilla": "Pokémon Red / Blue",
    "yellow": "Pokémon Yellow",
    "gbc": "PokéRed-GBC",
    "attributes": "Lost Horizons (tile attributes + bank 1)"
}


def detect_profile(root):
    if any((root / "gfx/blocksets").glob("*.attr")):
        return "attributes"
    if (root / "color").is_dir():
        return "gbc"
    makefile = root / "Makefile"
    if (root / "gfx/pikachu.asm").is_file() or (
        makefile.is_file() and re.search(r"(?m)\bpokeyellow\.gbc\b", makefile.read_text(errors="replace"))
    ):
        return "yellow"
    return "vanilla"


def implicit_connection_flags(root):
    path = root / "macros/scripts/maps.asm"
    return path.is_file() and bool(re.search(r"(?m)^\s*db\s+MAP_CONNECTIONS_", path.read_text()))


def grouped_map_engine(root):
    return any(re.match(r"new_map_group\s+MAPGROUP_REGION_2\b", line) for line in asm_lines(root / "constants/map_constants.asm"))


def map_creation_allowed(root):
    return grouped_map_engine(root) and detect_profile(root) == "attributes"


def require_map_creation(root):
    if not map_creation_allowed(root):
        raise ValueError("Map creation is available only for the Lost Horizons engine.")


# Remember the last valid folder for each game during this session.
project_folders = {}


def validate_source_folder(folder, profile):
    if not folder.is_dir():
        raise ValueError("Select an existing disassembly folder.")
    required = ("constants/map_constants.asm", "gfx/blocksets", "gfx/tilesets",
                "data/maps/headers", "maps")
    missing = [name for name in required if not (folder / name).exists()]
    if missing or not any((folder / "gfx/blocksets").glob("*.bst")):
        raise ValueError("Select the root of a source disassembly, not a ROM file or subfolder.\n"
                         + ("Missing: " + ", ".join(missing) if missing else "No blocksets found."))
    detected = detect_profile(folder)
    if detected != profile:
        raise ValueError(f"Selected game: {PROFILES[profile]}\n"
                         f"Detected project: {PROFILES[detected]}\n"
                         "Choose the correct folder or go back and change the game.")


def project_dialog(parent, root):
    win = tk.Toplevel(parent)
    win.title("Choose game")
    win.transient(parent)
    win.resizable(False, False)
    panel = ttk.Frame(win, padding=24)
    panel.pack(fill="both", expand=True)
    result = []
    path = tk.StringVar()
    selected = None

    def clear():
        for widget in panel.winfo_children():
            widget.destroy()

    def heading(title, subtitle):
        ttk.Label(panel, text=title, font=("TkDefaultFont", 16, "bold")).pack(pady=(0, 6))
        ttk.Label(panel, text=subtitle).pack(pady=(0, 16))

    def choose_game():
        clear()
        win.title("Choose game")
        heading("Choose your game", "Step 1 of 3 — Select a disassembly format")
        for key, label in PROFILES.items():
            ttk.Button(panel, text=label, width=46,
                       command=lambda key=key: choose_folder(key)).pack(fill="x", pady=4)
        ttk.Button(panel, text="Settings", command=lambda: settings_dialog(win)).pack(fill="x", pady=4)
        ttk.Button(panel, text="Cancel", command=win.destroy).pack(pady=(14, 0))

    def choose_folder(profile):
        nonlocal selected
        selected = profile
        clear()
        win.title("Choose source folder")
        heading(PROFILES[profile], "Step 2 of 3 — Select the source disassembly")
        initial = project_folders.get(profile)
        if initial is None and (root / "gfx/blocksets").is_dir() and detect_profile(root) == profile:
            initial = root
        path.set(str(initial or ""))

        def browse():
            current = Path(path.get()).expanduser() if path.get() else root
            if not current.is_dir():
                current = Path.home()
            folder = filedialog.askdirectory(parent=win, initialdir=str(current), mustexist=True)
            if folder:
                path.set(folder)

        row = ttk.Frame(panel)
        row.pack(fill="x", pady=(0, 8))
        entry = ttk.Entry(row, textvariable=path, width=48)
        entry.pack(side="left", expand=True, fill="x")
        ttk.Button(row, text="Browse…", command=browse).pack(side="left", padx=(6, 0))
        ttk.Label(panel, text="Choose the folder containing constants, gfx, data and maps.").pack()
        buttons = ttk.Frame(panel)
        buttons.pack(fill="x", pady=(16, 0))
        ttk.Button(buttons, text="Back", command=choose_game).pack(side="left")
        ttk.Button(buttons, text="Open project", command=accept).pack(side="right")
        entry.bind("<Return>", lambda event: accept())

    def accept():
        try:
            if not path.get().strip():
                raise ValueError("Choose a source disassembly folder first.")
            folder = Path(path.get()).expanduser().resolve()
            validate_source_folder(folder, selected)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Project", str(exc), parent=win)
            return
        project_folders[selected] = folder
        result.append((folder, selected))
        win.destroy()

    choose_game()
    modal_grab(win)
    parent.wait_window(win)
    return result[0] if result else None


class RGBPaletteSource:
    """Edit numeric RGB operands only, with byte-preserving source spans."""

    def __init__(self, path, kind):
        self.path = path
        self.raw = path.read_bytes()
        self.text = self.raw.decode()
        self.groups = []
        self.colors = []
        self.spans = []
        self.names = []
        group = []
        label = ""
        offset = 0
        inside = kind != "sgb"
        size = 2 if kind == "roof" else 4
        for line in self.text.splitlines(keepends=True):
            code, _, comment = line.partition(";")
            m = re.fullmatch(r"\s*(\w+)::?\s*", code)
            if m:
                if kind == "sgb":
                    if m[1] == "SuperPalettes":
                        inside = True
                    elif inside:
                        break
                elif kind == "roof":
                    label = m[1]
            if not inside:
                offset += len(line)
                continue
            cm = re.search(r"\bPAL_[A-Z0-9_]+\b", comment)
            if cm:
                label = cm[0]
            elif not group and kind == "map" and comment.strip() and not code.strip():
                label = comment.strip()
            m = re.fullmatch(
                r"\s*RGB\s+((?:[0-9]+|\$[0-9a-fA-F]+)(?:\s*,\s*(?:[0-9]+|\$[0-9a-fA-F]+))*)\s*",
                code,
                re.I
            )
            if m:
                tokens = list(re.finditer(r"\$[0-9a-fA-F]+|[0-9]+", m[1]))
                if len(tokens) % 3:
                    raise ValueError("Incomplete RGB triple")
                for i in range(0, len(tokens), 3):
                    trip = tokens[i:i + 3]
                    rgb = tuple(int(t[0][1:], 16) if t[0].startswith("$") else int(t[0], 10) for t in trip)
                    if any(v > 31 for v in rgb):
                        raise ValueError("RGB components must be 0–31")
                    self.spans.append(tuple((offset + m.start(1) + t.start(), offset + m.start(1) + t.end()) for t in trip))
                    group.append(len(self.colors))
                    self.colors.append(rgb)
                    if len(group) == size:
                        self.groups.append(group)
                        self.names.append(label or "")
                        group = []
                        label = ""
            elif re.match(r"\s*RGB\b", code, re.I):
                raise ValueError("Unsupported RGB expression")
            offset += len(line)
        if group or not self.groups:
            raise ValueError("Incomplete or empty palette table")
        self.original = self.colors[:]

    def replacement(self):
        out = self.text
        for i in reversed(range(len(self.colors))):
            rgb = self.colors[i]
            if rgb == self.original[i]:
                continue
            if len(rgb) != 3 or any(not isinstance(v, int) or not 0 <= v <= 31 for v in rgb):
                raise ValueError("Invalid RGB")
            for (a, b), v in reversed(list(zip(self.spans[i], rgb))):
                old = self.text[a:b]
                new = ("$" + format(v, "0" + str(len(old) - 1) + "X")) if old.startswith("$") else str(v).zfill(len(old)) if old.startswith("0") else str(v)
                out = out[:a] + new + out[b:]
        return out.encode()

    def save(self):
        new = self.replacement()
        if new != self.raw:
            write_resize({self.path: (self.raw, new)})


def rgb_sources(root, profile):
    if profile in ("vanilla", "yellow"):
        p = root / "data/sgb/sgb_palettes.asm"
        return [(p, "sgb")] if p.is_file() else []
    folder = root / "color/data"
    return [(p, "roof" if p.name.startswith("roofpalettes") else "map") for p in sorted(folder.glob("*.asm")) if p.name.startswith(("map_palettes", "roofpalettes"))]


def sgb_palette_entries(root, table="SuperPalettes"):
    preferred = root / "data/sgb/sgb_palettes.asm"
    candidates = [preferred] + [p for p in sorted((root / "data").rglob("*.asm")) if p != preferred and "sgb" in str(p.relative_to(root)).lower() and "pal" in p.name.lower()]
    for path in candidates:
        if not path.is_file():
            continue
        rows = []
        entries = []
        inside = False
        for line in path.read_text().splitlines():
            code, _, comment = line.partition(";")
            code = code.strip()
            if code.rstrip(":") == table:
                inside = True
                continue
            if not inside:
                continue
            if re.match(r"^\w+::?$", code):
                break
            m = re.fullmatch(r"RGB\s+(.+)", code, re.I)
            if not m:
                continue
            try:
                vals = [int(v.strip().replace("$", "0x"), 16 if v.strip().startswith("$") else 10) for v in m[1].split(",")]
            except ValueError:
                return []
            if len(vals) % 3 or any(not 0 <= v <= 31 for v in vals):
                return []
            rows.extend(tuple(v * 255 // 31 for v in vals[i:i + 3]) for i in range(0, len(vals), 3))
            label = re.search(r"\bPAL_[A-Z0-9_]+\b", comment)
            while len(rows) >= 4:
                entries.append((label[0] if label else "", rows[:4]))
                rows = rows[4:]
        if entries and not rows:
            return entries
    return []


def sgb_palettes(root):
    return [colors for _, colors in sgb_palette_entries(root)]

DMG = [(255, 255, 255), (170, 170, 170), (85, 85, 85), (0, 0, 0)]
DMG_GREEN = [(155, 188, 15), (139, 172, 15), (48, 98, 48), (15, 56, 15)]
OUTDOOR = {
    "overworld",
    "plateau",
    "old_city",
    "west_city_ts",
    "birdon_ts",
    "font_ts",
    "hightech_ts",
    "kanto_ts",
    "north_city_ts",
    "south_city_ts"
}


# Simulated lighting is a display-only transformation of the real GBC palettes.
GBC_LIGHTING = {
    "Morning (preview)": (1.0, 0.90, 0.76),
    "Afternoon (preview)": (0.96, 0.78, 0.65),
    "Night (preview)": (0.48, 0.60, 0.87),
}


def simulated_lighting(colors, stage):
    factors = GBC_LIGHTING.get(stage)
    if factors is None:
        return [list(palette) for palette in colors]
    return [[tuple(max(0, min(255, round(channel * factor)))
                   for channel, factor in zip(rgb, factors))
             for rgb in palette] for palette in colors]


def palettes(root, name, stage, map_name=None, *, context_preview=False):
    folder = root / "color/data"
    constants = {}
    value = 0
    for line in asm_lines(folder / "map_palette_constants.asm"):
        m = re.fullmatch(r"const_def(?:\s+(.+))?", line)
        if m:
            value = int(m[1].replace("$", "0x"), 0) if m[1] else 0
        elif line.startswith("const "):
            constants[line.split()[1]] = value
            value += 1
    lines = asm_lines(folder / "map_palette_sets.asm")
    table = []
    labels = {}
    current = []
    offset = 0
    inside = False
    for line in lines:
        if line.rstrip(":") == "MapPaletteSets":
            inside = True
            continue
        if inside:
            if line.startswith("dw "):
                table.extend(v.strip() for v in line[3:].split(","))
            elif line.startswith("assert_table_length"):
                inside = False
            continue
        if line.endswith(":"):
            labels[line.rstrip(":")] = offset
        elif line.startswith("db "):
            vals = [v.strip() for v in line[3:].split(",")]
            current.extend(vals)
            offset += len(vals)
    index = NAMES.index(name)
    start = labels[table[index]]
    ids = [constants[v] if v in constants else int(v.replace("$", "0x"), 0) for v in current[start:start + 8]]
    if len(ids) != 8:
        raise ValueError("Palette set does not contain eight entries")
    simulate = stage in GBC_LIGHTING and detect_profile(root) == "gbc"
    actual = "Day" if simulate else "Night" if name == "forest" else stage if name in OUTDOOR else "Day"
    if context_preview and not simulate and stage in STAGES:
        actual = stage
    if actual != "Day" and not (folder / ("map_palettes_" + actual.lower() + ".asm")).exists():
        actual = "Day"
    suffix = "" if actual == "Day" else "_" + actual.lower()
    data = []
    for line in asm_lines(folder / ("map_palettes" + suffix + ".asm")):
        if line.upper().startswith("RGB "):
            row = tuple(int(v.strip().replace("$", "0x"), 0) for v in line[4:].split(","))
            if len(row) != 3 or any(not 0 <= v <= 31 for v in row):
                raise ValueError("Invalid RGB palette")
            data.append(tuple(v * 255 // 31 for v in row))
    result = [data[i * 4:i * 4 + 4] for i in ids]
    if any(len(p) != 4 for p in result):
        raise ValueError("Palette source is incomplete")
    source = actual + " source palettes"
    if map_name and name in OUTDOOR:
        try:
            roof, label = roof_colors(root, map_name, actual)
            result[6][1:3] = roof
            source += " | " + map_name + " roof: " + label
        except(OSError, ValueError, KeyError, IndexError) as e:
            source += " | Roof unavailable: " + str(e)
    if simulate:
        result = simulated_lighting(result, stage)
        source = stage + " | simulated lighting, not saved to ROM | " + source
    return result, source


def legacy_palette_path(root, name):
    table = root / "color/data/map_palette_assignments.asm"
    if not table.exists():
        return root / "color/tilesets" / (name + ".asm"), [name]
    pointers = []
    pending = []
    includes = {}
    inside = False
    for line in asm_lines(table):
        if line.rstrip(":") == "MapPaletteAssignments":
            inside = True
            continue
        if inside:
            if line.startswith("dw "):
                pointers.extend(v.strip() for v in line[3:].split(","))
            elif line.startswith("assert_table_length"):
                inside = False
            continue
        m = re.fullmatch(r"(\w+)::?", line)
        if m:
            pending.append(m[1])
            continue
        m = re.fullmatch(r'INCLUDE\s+"([^"]+)"', line, re.I)
        if m:
            for label in pending:
                includes[label] = m[1]
            pending = []
        else:
            pending = []
    source = includes[pointers[NAMES.index(name)]]
    return root / source, sorted({NAMES[i] for i, label in enumerate(pointers) if i < len(NAMES) and includes.get(label) == source})


def legacy_palette_rows(path):
    names = {v.upper(): i for i, v in enumerate(LABELS)}
    rows = []
    for i, line in enumerate(path.read_text().splitlines(keepends=True)):
        code = line.split(";", 1)[0].strip()
        if not code.startswith("tilepal "):
            continue
        parts = [v.strip() for v in code.split(None, 1)[1].split(",")]
        if parts[0] not in ("0", "$0", "$00"):
            raise ValueError("Unsupported legacy graphics bank")
        vals = [names[v.upper().removeprefix("PAL_BG_")] for v in parts[1:]]
        rows.append((i, vals))
    if not rows:
        raise ValueError("No tilepal definitions")
    return rows


def legacy_tile_palettes(root, name):
    path, _ = legacy_palette_path(root, name)
    return [v for _, vals in legacy_palette_rows(path) for v in vals]


def change_legacy_palette(root, name, tile, palette):
    path, aliases = legacy_palette_path(root, name)
    raw = path.read_bytes()
    lines = raw.decode().splitlines(keepends=True)
    if not 0 <= palette < 8 or tile < 0:
        raise ValueError("Invalid tile or palette")
    for line_no, vals in legacy_palette_rows(path):
        if tile >= len(vals):
            tile -= len(vals)
            continue
        if vals[tile] == palette:
            return
        line = lines[line_no]
        body, sep, comment = line.rstrip("\r\n").partition(";")
        parts = body.split(",")
        old = parts[tile + 1]
        parts[tile + 1] = re.sub(r"\b(?:PAL_BG_)?[A-Za-z_]+\b", LABELS[palette].upper(), old, count=1)
        lines[line_no] = ",".join(parts) + (sep + comment if sep else "") + line[len(line.rstrip("\r\n")):]
        write_resize({path: (raw, "".join(lines).encode())})
        return
    raise ValueError("Tile has no explicit palette entry; no file changed")


def render(tiles, t, a, p, scale):
    im = Image.new("RGB", (8, 8))
    bank = (a >> 3) & 1
    if t >= 96 or t >= len(tiles[bank]):
        im.putdata([(220, 80, 150) if (x + y) % 2 else (40, 30, 50) for y in range(8) for x in range(8)])
    else:
        pix = tiles[bank][t]
        im.putdata([p[a & 7][pix[(7 - y if a & 64 else y) * 8 + (7 - x if a & 32 else x)]] for y in range(8) for x in range(8)])
    return im.resize((8 * scale, 8 * scale), Image.Resampling.NEAREST)
TILESET_IDS = "OVERWORLD REDS_HOUSE_1 MART FOREST REDS_HOUSE_2 DOJO POKECENTER GYM HOUSE FOREST_GATE MUSEUM UNDERGROUND GATE SHIP SHIP_PORT CEMETERY INTERIOR CAVERN LOBBY MANSION LAB CLUB FACILITY PLATEAU TRASHEDHOUSE OLD_CITY_TS WEST_CITY_TS BIRDON_TS FONT_TS HIGH_TECH_TS KANTO_TS NORTH_CITY_TS SOUTH_CITY_TS TOWER TRADITIONAL_HOUSE BEACH_HOUSE".split()


def map_ids(root):
    ids = {}
    group = "MAPGROUP_NIHON"
    index = 0
    macro = False
    for line in asm_lines(root / "constants/map_constants.asm"):
        if line.startswith("MACRO "):
            macro = True
            continue
        if line == "ENDM":
            macro = False
            continue
        if macro:
            continue
        m = re.fullmatch(r"new_map_group\s+(\w+)", line)
        if m:
            group = m[1]
            index = 0
            continue
        m = re.match(r"map_const\s+(\w+)\s*,", line)
        if m:
            ids[m[1]] = (group, index)
            index += 1
            continue
        m = re.fullmatch(r"const_skip(?:\s+(.+))?", line)
        if m:
            index += int(m[1].replace("$", "0x"), 0) if m[1] else 1
            continue
        m = re.fullmatch(r"(?:const_def|const_next)\s+(.+)", line)
        if m:
            index = int(m[1].replace("$", "0x"), 0)
            continue
        if line == "const_def":
            index = 0
    return ids


def sgb_map_palette(root, tileset, map_name, entries):
    by_name = {name: i for i, (name, _) in enumerate(entries) if name}
    # Palette constants are authoritative even if RGB comments are absent.
    index = 0
    for line in asm_lines(root / "constants/palette_constants.asm"):
        if line == "const_def":
            index = 0
        elif (m := re.fullmatch(r"const\s+(\w+)", line)):
            if m[1].startswith("PAL_"):
                by_name[m[1]] = index
            index += 1

    def named(name, reason):
        return by_name[name], reason
    if tileset == "cemetery":
        return named("PAL_GRAYMON", "cemetery")
    if tileset == "cavern":
        return named("PAL_CAVE", "cavern")
    if not map_name:
        return named("PAL_ROUTE", "base tileset; choose a map")
    ids = {k: v[1] for k, v in map_ids(root).items()}
    headers = {}
    for path in (root / "data/maps/headers").glob("*.asm"):
        for line in asm_lines(path):
            m = re.match(r"map_header\s+(\w+)\s*,\s*(\w+)\s*,", line)
            if m:
                headers[m[1]] = m[2]
                break
    constant = headers[map_name]
    mid = ids[constant]
    # Retail constants place routes directly after cities, and interiors after routes.
    # Resolve boundary aliases from source when present; otherwise use canonical first maps.
    boundaries = {}
    count = 0
    for line in asm_lines(root / "constants/map_constants.asm"):
        m = re.match(r"map_const\s+(\w+)\s*,", line)
        if m and m[1] in ids:
            count = ids[m[1]] + 1
        m = re.match(r"(?:DEF\s+)?(NUM_CITY_MAPS|FIRST_INDOOR_MAP)\s+EQU\s+(\w+)", line)
        if m:
            val = m[2]
            if val == "const_value":
                boundaries[m[1]] = count
            elif val in ids:
                boundaries[m[1]] = ids[val]
            elif val.isdecimal():
                boundaries[m[1]] = int(val)
    cities = boundaries.get("NUM_CITY_MAPS", ids.get("ROUTE_1"))
    indoor = boundaries.get("FIRST_INDOOR_MAP", ids.get("REDS_HOUSE_1F"))
    if cities is None or indoor is None:
        raise ValueError("Unknown city/indoor boundaries")
    if mid < indoor:
        return (mid + 1, "town map ID + 1") if mid < cities else named("PAL_ROUTE", "route")
    if constant == "LORELEIS_ROOM":
        return 1, "Lorelei room"
    if constant == "BRUNOS_ROOM" or (ids.get("CERULEAN_CAVE_2F", 256) <= mid <= ids.get("CERULEAN_CAVE_1F", - 1)):
        return named("PAL_CAVE", "cave or Bruno")
    # Reverse warp graph approximates wLastMap using possible outdoor entrances.
    incoming = {}
    for name, src in headers.items():
        path = root / "data/maps/objects" / (name + ".asm")
        if not path.exists():
            continue
        for line in asm_lines(path):
            m = re.match(r"warp_event\s+[^,]+,\s*[^,]+,\s*(\w+)\s*,", line)
            if m and m[1] in ids:
                incoming.setdefault(m[1], set()).add(src)
    pending = [constant]
    seen = set()
    origins = set()
    while pending:
        node = pending.pop()
        if node in seen:
            continue
        seen.add(node)
        if node in ids and ids[node] < indoor:
            origins.add(ids[node])
            continue
        pending.extend(incoming.get(node, ()))
    choices = {v + 1 if v < cities else by_name["PAL_ROUTE"] for v in origins}
    if len(choices) == 1:
        return choices.pop(), "inherited outdoor palette (warp inference)"
    return named("PAL_ROUTE", "interior origin ambiguous; select palette manually")


def roof_colors(root, map_name, stage):
    header = root / "data/maps/headers" / (map_name + ".asm")
    constant = None
    for line in asm_lines(header):
        m = re.match(r"map_header\s+(" + re.escape(map_name) + r")\s*,\s*(\w+)\s*,", line)
        if m:
            constant = m[2]
            break
    if constant is None:
        raise ValueError("Map header not recognised")
    group, index = map_ids(root)[constant]
    if not 0 <= index < 128:
        raise ValueError("Map outside roof table range")
    suffix = "" if stage == "Day" else "_" + stage.lower()
    table = ("Region2" if group == "MAPGROUP_REGION_2" else "") + "RoofPalettes" + ("" if stage == "Day" else stage)
    entries = {}
    current = None
    for line in asm_lines(root / "color/data" / ("roofpalettes" + suffix + ".asm")):
        m = re.fullmatch(r"(\w+)::?", line)
        if m:
            current = m[1]
            entries[current] = []
            continue
        if current and line.lower().startswith(("dw ", "rgb ")):
            entries[current].append(line)
    pointers = [v.strip() for line in entries[table] if line.lower().startswith("dw ") for v in line[3:].split(",")]
    if index >= len(pointers):
        raise ValueError("Map outside roof table")
    label = pointers[index]
    colors = []
    for line in entries[label]:
        if line.upper().startswith("RGB "):
            rgb = tuple(int(v.strip().replace("$", "0x"), 0) for v in line[4:].split(","))
            if len(rgb) != 3 or any(not 0 <= v <= 31 for v in rgb):
                raise ValueError("Invalid roof RGB")
            colors.append(tuple(v * 255 // 31 for v in rgb))
    if len(colors) != 2:
        raise ValueError("Expected two roof colours")
    return colors, label


def blockset_name(root, ts):
    if ts == "MART" and not (root / "gfx/blocksets/mart.bst").exists() and (root / "gfx/blocksets/pokecenter.bst").exists():
        return "pokecenter"
    return NAMES[TILESET_IDS.index(ts)]


def map_catalog(root):
    dims = {}
    for line in asm_lines(root / "constants/map_constants.asm"):
        m = re.match(r"map_const\s+(\w+)\s*,\s*(\d+)\s*,\s*(\d+)\b", line)
        if m:
            dims[m[1]] = int(m[2]), int(m[3])
    result = {}
    for h in sorted((root / "data/maps/headers").glob("*.asm")):
        for line in asm_lines(h):
            m = re.match(r"map_header\s+(\w+)\s*,\s*(\w+)\s*,\s*(\w+)(?=\s*(?:,|;|$))", line)
            if not m:
                continue
            name, constant, ts = m.groups()
            if ts not in TILESET_IDS or constant not in dims:
                continue
            path = root / "maps" / (name + ".blk")
            w, hgt = dims[constant]
            if path.is_file() and w > 0 and hgt > 0 and path.stat().st_size == w * hgt:
                result[name] = (path, w, hgt, blockset_name(root, ts))
    return result


def validate_project(root, profile):
    """Read-only checks of literal source structures; not an RGBDS assembler."""
    issues = []
    maps = {}
    by_constant = {}
    events = {}
    blocksets = {}

    def add(level, where, detail):
        issues.append((level, str(where), detail))
    try:
        ids = map_ids(root)
        dims = {m[1]: (int(m[2]), int(m[3])) for l in asm_lines(root / "constants/map_constants.asm") if (m := re.match(r"map_const\s+(\w+)\s*,\s*(\d+)\s*,\s*(\d+)\b", l))}
    except(OSError, ValueError) as exc:
        return [("Error", "Map constants", str(exc))], 0
    try:
        capacity, padding = resize_limits(root)
    except(OSError, ValueError):
        capacity = None
    for p in sorted((root / "gfx/blocksets").glob("*.bst")):
        try:
            data = p.read_bytes()
            blocksets[p.stem] = len(data) // 16
            if not data or len(data) % 16 or len(data) > 4096:
                add("Error", p.name, "Blockset must contain 1–256 complete 16-byte blocks.")
            if profile == "attributes":
                attr = p.with_suffix(".attr")
                if not attr.exists():
                    add("Error", p.name, "Missing matching attribute file.")
                elif attr.stat().st_size != len(data):
                    add("Error", p.name, "BST / ATTR lengths do not match.")
            for bank in range(2 if profile == "attributes" else 1):
                png = root / "gfx/tilesets" / (p.stem + ("_bank1" if bank else "") + ".png")
                if not png.exists():
                    add("Warning", p.name, "Missing source PNG: " + png.name)
                else:
                    try:
                        source_tiles(png)
                    except(OSError, ValueError) as exc:
                        add("Error", png.name, str(exc))
        except OSError as exc:
            add("Error", p.name, str(exc))
    for path in sorted((root / "data/maps/headers").glob("*.asm")):
        try:
            raw = path.read_text()
            match = re.search(r"(?m)^[ \t]*map_header\s+(\w+)\s*,\s*(\w+)\s*,\s*(\w+)(?=\s*(?:,|;|$))", raw)
            if not match:
                add("Warning", path.name, "Unsupported header syntax; skipped.")
                continue
            name, constant, ts = match.groups()
            if constant not in dims or constant not in ids:
                add("Error", name, "Map constant or dimensions missing: " + constant)
                continue
            if name in maps or constant in by_constant:
                add("Error", name, "Duplicate map name or constant.")
                continue
            w, h = dims[constant]
            maps[name] = (constant, w, h, ts, path)
            by_constant[constant] = name
            if not w or not h:
                add("Warning", name, "Zero-sized map; skipped.")
                continue
            if capacity is not None and (w + 2 * padding) * (h + 2 * padding) > capacity:
                add("Error", name, "Padded dimensions exceed overworld buffer.")
            tsname = blockset_name(root, ts) if ts in TILESET_IDS else None
            count = blocksets.get(tsname)
            if count is None:
                add("Warning", name, "Tileset blockset not recognised: " + ts)
            blk = root / "maps" / (name + ".blk")
            if not blk.exists():
                add("Warning", name, "No same-name .blk file; may use shared layout.")
            else:
                data = blk.read_bytes()
                if len(data) != w * h:
                    add("Error", name, f"Layout has {len(data)} bytes; expected {w*h}.")
                if count is not None:
                    bad = sorted(set(b for b in data if b >= count))
                    if bad:
                        add("Error", name, "Undefined block IDs: " + ", ".join(f"${b:02X}" for b in bad))
            obj = root / "data/maps/objects" / (name + ".asm")
            script = root / "scripts" / (name + ".asm")
            if not script.exists():
                add("Warning", name, "No same-name script; may use a shared script.")
            if not obj.exists():
                add("Warning", name, "No same-name object file; events not checked.")
                continue
            rawobj = obj.read_bytes()
            border = re.search(r"(?m)^" + re.escape(name) + r"_Object::?[ \t]*\n[ \t]*db[ \t]+(\$[0-9a-fA-F]+|\d+)\b", rawobj.decode())
            if border and count is not None and int(border[1].replace("$", "0x"), 0) >= count:
                add("Error", name, "Border block is undefined.")
            try:
                ev = parse_events(rawobj)
            except(ValueError, UnicodeError) as exc:
                add("Warning", name, "Event parsing skipped: " + str(exc))
                continue
            events[name] = ev
            counts = Counter(e[1] for e in ev)
            limits = {"warp_event": 32, "bg_event": 16, "object_event": 16}
            limitpath = root / "constants/map_data_constants.asm"
            if limitpath.exists():
                for k, symbol in zip(limits, ("MAX_WARP_EVENTS", "MAX_BG_EVENTS", "MAX_OBJECT_EVENTS")):
                    m = re.search(r"(?m)^\s*DEF " + symbol + r" EQU (\d+)\b", limitpath.read_text())
                    if m:
                        limits[k] = int(m[1])
            for kind, n in counts.items():
                if n > limits[kind]:
                    add("Error", name, f"{kind}: {n} exceeds limit {limits[kind]}.")
            for line, kind, n, args, x, y in ev:
                if not (0 <= x < w * 2 and 0 <= y < h * 2):
                    add("Error", name, f"{kind} #{n} outside map at ({x}, {y}).")
                if kind == "object_event" and args[3] not in ("WALK", "STAY"):
                    add("Warning", name, f"NPC #{n}: unusual movement {args[3]}.")
        except(OSError, ValueError, KeyError, UnicodeError) as exc:
            add("Warning", path.name, "Scan incomplete: " + str(exc))
    for name, ev in events.items():
        for _, kind, n, args, x, y in ev:
            if kind != "warp_event":
                continue
            dest = args[2]
            if dest in ("LAST_MAP", "-1", "$ff", "$FF", "255"):
                continue
            if dest not in ids:
                add(
                    "Warning" if re.fullmatch(r"\$[0-9a-fA-F]+|\d+", dest) else "Error",
                    name,
                    f"Warp #{n}: unknown or numeric destination {dest}."
                )
                continue
            group = args[4] if len(args) == 5 else ids[maps[name][0]][0]
            if ids[dest][0] != group:
                add("Error", name, f"Warp #{n}: destination {dest} is in a different map group.")
                continue
            target = by_constant.get(dest)
            if target not in events:
                add("Warning", name, f"Warp #{n}: destination events unavailable ({dest}).")
                continue
            try:
                idx = int(args[3].replace("$", "0x"), 0)
            except ValueError:
                add("Warning", name, f"Warp #{n}: symbolic warp index not checked.")
                continue
            if not 1 <= idx <= sum(e[1] == "warp_event" for e in events[target]):
                add("Error", name, f"Warp #{n}: destination warp {idx} absent in {target}.")
    headers = {}
    for name, (_, w, h, ts, path) in maps.items():
        try:
            headers[name] = ConnectionHeader(path)
        except(ValueError, OSError) as exc:
            add("Warning", name, "Connection syntax not checked: " + str(exc))
    for name, a in headers.items():
        for direction, (target, const, offset) in a.connections.items():
            if target not in headers:
                add("Warning", name, f"{direction}: destination header unavailable ({target}).")
                continue
            b = headers[target]
            if b.constant != const:
                add("Error", name, f"{direction}: destination constant does not match {target}.")
            if ids[a.constant][0] != ids[b.constant][0]:
                add("Error", name, f"{direction}: cross-group connection.")
            if a.tileset != b.tileset:
                add("Warning", name, f"{direction}: different tileset from {target}.")
            other = b.connections.get(OPPOSITE[direction])
            if other != (name, a.constant, - offset):
                add("Warning", name, f"{direction}: missing or asymmetric reciprocal connection.")
            axis = 1 if direction in ("north", "south") else 2
            al, bl = maps[name][axis], maps[target][axis]
            if min(al, offset + bl) <= max(0, offset):
                add("Error", name, f"{direction}: map edges do not overlap.")
    if not maps:
        add("Warning", "Project", "No supported map headers found.")
    return sorted(issues, key=lambda i: (i[0] != "Error", i[1], i[2])), len(maps)


def browser_layout(width, scale):
    size = 32 * scale
    pitch = size + 16
    row = size + 22
    return size, pitch, row, max(1, width // pitch)


def browser_index(x, y, pitch, row, cols, count):
    col = int(x // pitch)
    r = int(y // row)
    i = r * cols + col
    return i if x >= 0 and y >= 0 and col < cols and i < count else None


class Collision:
    """A single shared, source-backed collision list."""

    def __init__(self, root, name):
        folder = root / "data/tilesets"
        headers = [m[1] for line in asm_lines(folder / "tileset_headers.asm") if (m := re.match(r"tileset\s+(\w+)\s*,", line))]
        labels = {headers[i] + "_Coll" for i, n in enumerate(NAMES) if n == name and i < len(headers)}
        self.path = folder / "collision_tile_ids.asm"
        self.raw = self.path.read_bytes()
        self.lines = self.raw.decode().splitlines(keepends=True)
        pending = []
        matches = []
        for i, line in enumerate(self.lines):
            code = line.split(";", 1)[0].strip()
            m = re.fullmatch(r"(\w+)::?", code)
            if m:
                pending.append(m[1])
                continue
            m = re.fullmatch(r"coll_tiles(?:\s+(.*))?", code)
            if m:
                if labels.intersection(pending):
                    matches.append((i, pending[:], m[1]))
                pending = []
            elif code:
                pending = []
        if len(matches) != 1:
            raise ValueError("Cannot uniquely locate collision list for " + name)
        self.index, self.aliases, args = matches[0]
        self.tiles = set(int(v.strip().replace("$", "0x"), 0) for v in args.split(",")) if args else set()
        if any(not 0 <= v < 255 for v in self.tiles):
            raise ValueError("Invalid collision tile ID")

    def save(self, tiles):
        if self.path.read_bytes() != self.raw:
            raise ValueError("Collision file changed externally. Reopen editor.")
        if tiles == self.tiles:
            return
        if any(not 0 <= v < 255 for v in tiles):
            raise ValueError("Invalid collision tile ID")
        line = self.lines[self.index]
        body, sep, comment = line.rstrip("\r\n").partition(";")
        end = line[len(line.rstrip("\r\n")):]
        indent = re.match(r"\s*", body)[0]
        replacement = indent + "coll_tiles" + (" " + ", ".join(f"${v:02x}" for v in sorted(tiles)) if tiles else "")
        if sep:
            replacement += " ;" + comment
        lines = self.lines[:]
        lines[self.index] = replacement + end
        stamp = str(time.time_ns())
        backup = self.path.with_name(self.path.name + "." + stamp + ".bak")
        tmp = self.path.with_name(self.path.name + "." + stamp + ".tmp")
        shutil.copy2(self.path, backup)
        try:
            tmp.write_bytes("".join(lines).encode())
            shutil.copymode(self.path, tmp)
            os.replace(tmp, self.path)
        finally:
            tmp.unlink(missing_ok=True)
        self.raw = self.path.read_bytes()
        self.lines = lines
        self.tiles = set(tiles)


def tile_at(blocks, width, height, tiles, x, y):
    if not (0 <= x < width * 4 and 0 <= y < height * 4):
        return None
    b = blocks[(y // 4) * width + x // 4]
    i = b * 16 + (y % 4) * 4 + x % 4
    return tiles[i] if i < len(tiles) else None


def walk_edge(blocks, width, height, tiles, allowed, x, y, dx, dy):
    pair = [tile_at(blocks, width, height, tiles, x + dx * k, y + dy * k) for k in (1, 2)]
    if None in pair:
        return None
    return all(t in allowed for t in pair)


def collision_tint(im, ids, allowed, scale):
    overlay = Image.new("RGBA", im.size)
    draw = ImageDraw.Draw(overlay)
    sz = 8 * scale
    for i, t in enumerate(ids):
        x = i % 4 * sz
        y = i // 4 * sz
        draw.rectangle((x, y, x + sz - 1, y + sz - 1), fill=(40, 200, 95, 100) if t in allowed else (225, 45, 55, 115))
    return Image.alpha_composite(im.convert("RGBA"), overlay).convert("RGB")


class Doc:

    def __init__(self, paths):
        self.paths = paths
        self.saved = tuple(p.read_bytes() for p in paths)
        if len(paths) == 1:
            self.saved += (bytes(len(self.saved[0])),)
        if not self.saved[0] or len(self.saved[0]) % 16 or len(self.saved[0]) != len(self.saved[1]):
            raise ValueError("BST and ATTR must have equal nonzero lengths divisible by 16")
        if len(self.saved[0]) > 4096:
            raise ValueError("Maximum 256 blocks")
        self.load(self.saved)
        self.undo = []
        self.redo = []

    def append(self, source=None):
        n = len(self.t) // 16
        if n >= 256:
            raise ValueError("All 256 block IDs are allocated")
        if source is not None and not 0 <= source < n:
            raise ValueError("Invalid source block")
        t, a = (bytes(16), bytes(16)) if source is None else (bytes(self.t[source * 16:source * 16 + 16]), bytes(self.a[source * 16:source * 16 + 16]))

        def fn():
            self.t.extend(t)
            self.a.extend(a)
        self.change(fn)
        return n

    def delete_last(self, block):
        if len(self.t) <= 16:
            raise ValueError("Keep at least one metatile.")
        if block != len(self.t) // 16 - 1:
            raise ValueError("Only the last block can be removed without changing other IDs.")

        def fn():
            del self.t[- 16:]
            del self.a[- 16:]
        self.change(fn)

    def clear_block(self, block):
        if not 0 <= block < len(self.t) // 16:
            raise ValueError("Invalid block ID")

        def fn():
            k = block * 16
            self.t[k:k + 16] = bytes(16)
            self.a[k:k + 16] = bytes(16)
        self.change(fn)

    def load(self, state):
        self.t, self.a = map(bytearray, state)

    def state(self):
        return bytes(self.t), bytes(self.a)

    def change(self, fn):
        old = self.state()
        fn()
        if old != self.state():
            self.undo.append(old)
            self.redo.clear()

    def history(self, redo):
        src, dst = (self.redo, self.undo) if redo else (self.undo, self.redo)
        if src:
            dst.append(self.state())
            self.load(src.pop())

    def save(self):
        if len(self.paths) == 1 and any(self.a):
            raise ValueError("Attributes are not supported by this project")
        if tuple(p.read_bytes() for p in self.paths) != self.saved[:len(self.paths)]:
            raise ValueError("Files changed externally. Reopen first.")
        stamp = str(time.time_ns())
        backups = []
        temps = []
        try:
            for p, d in zip(self.paths, self.state()):
                b = p.with_name(p.name + "." + stamp + ".bak")
                shutil.copy2(p, b)
                backups.append(b)
                t = p.with_name(p.name + "." + stamp + ".tmp")
                temps.append(t)
                t.write_bytes(d)
                shutil.copymode(p, t)
            try:
                for t, p in zip(temps, self.paths):
                    os.replace(t, p)
            except OSError:
                for b, p in zip(backups, self.paths):
                    shutil.copy2(b, p)
                raise
            self.saved = self.state()
        finally:
            for t in temps:
                t.unlink(missing_ok=True)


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
        self.pal = tk.IntVar()
        self.flags = [tk.BooleanVar() for _ in range(3)]
        self.mode = tk.StringVar(value="Paint")
        self.status = tk.StringVar()
        self.title = tk.StringVar()
        self.grid = tk.BooleanVar(value=True)
        w.title("Lost Horizons | Metatile Studio v0.0.29")
        w.geometry("1250x800")
        w.minsize(1050, 650)
        settings_menu(w)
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
        self.creation_buttons = []
        for i, (label, fn) in enumerate([
            ("Add Block", lambda: self.add_block()),
            ("Delete", self.delete_block),
            ("Map Editor", self.map_editor),
            ("Usage", self.usage),
            ("New Map", self.new_map),
            ("New Outdoor", self.new_outdoor)
        ]):
            button = ttk.Button(actions, text=label, command=fn)
            button.grid(row=i // 2, column=i % 2, sticky="ew", padx=2, pady=2)
            if label in ("New Map", "New Outdoor"):
                self.creation_buttons.append(button)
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
        self.browser = tk.Canvas(wrap, bg=BG, width=324, highlightthickness=0)
        sb = ttk.Scrollbar(wrap, command=self.browser.yview)
        self.browser.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.browser.pack(side="left", fill="both", expand=True)
        self.browser.bind("<Button-1>", self.pick_block)
        self.browser.bind("<Button-4>", lambda e: self.browser.yview_scroll(- 3, "units"))
        self.browser.bind("<Button-5>", lambda e: self.browser.yview_scroll(3, "units"))
        self.browser.bind("<Configure>", lambda e: self.resize_browser())
        ttk.Label(mid, textvariable=self.title, font=("TkDefaultFont", 12, "bold")).pack(anchor="w")
        self.edit = tk.Canvas(mid, width=320, height=320, bg=BG, highlightthickness=0)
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
            ttk.Button(bar, text=label, command=fn).pack(side="left", padx=2)
        ttk.Label(mid, text="PALETTE + ATTRIBUTES").pack(anchor="w")
        self.swatches = tk.Canvas(mid, width=320, height=96, bg=PANEL, highlightthickness=0)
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
        ttk.Label(right, text="Map roof preview").pack(anchor="w")
        self.preview_combo = ttk.Combobox(right, textvariable=self.map_preview, state="readonly")
        self.preview_combo.pack(fill="x", pady=3)
        self.preview_combo.bind("<<ComboboxSelected>>", lambda e: self.refresh_palette())
        self.banks = []
        self.bank_labels = []
        for b in range(2):
            label = ttk.Label(right, text=f"VRAM BANK {b}   |   96 tiles")
            label.pack(anchor="w")
            self.bank_labels.append(label)
            c = tk.Canvas(right, width=320, height=120, bg=BG, highlightthickness=0)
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
        for button in self.creation_buttons:
            button.configure(state="normal" if map_creation_allowed(self.root) else "disabled")
        self.sgb_entries = sgb_palette_entries(self.root) if self.profile in ("vanilla", "yellow") else []
        self.sgb = [colors for _, colors in self.sgb_entries]
        self.legacy_button.configure(state="normal" if self.profile == "gbc" else "disabled")
        self.rgb_button.configure(state="disabled" if self.profile in ("vanilla", "yellow") else "normal")
        self.stage_combo["values"] = self.stage_choices()
        self.stage.set(self.stage_choices()[0])
        self.bank = 0
        self.tile = 0
        self.pal.set(0)
        self.mode.set("Paint")
        self.clip = None
        for widget in self.attr_widgets:
            widget.configure(state="normal" if self.profile == "attributes" else "disabled")
        for v in self.flags:
            v.set(False)
        self.w.title("Lost Horizons | Metatile Studio v0.0.29 | " + PROFILES[self.profile])
        self.bank_labels[1].configure(text="VRAM BANK 1   |   96 tiles" if self.profile == "attributes" else "VRAM BANK 1   |   unavailable")
        names = sorted(p.stem for p in (self.root / "gfx/blocksets").glob("*.bst") if self.profile != "attributes" or p.with_suffix(".attr").exists())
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
        root = self.root.resolve()
        files = []
        errors = []
        total = 0

        def scan_error(exc):
            errors.append(str(exc))
        for folder, dirs, names in os.walk(root, followlinks=False, onerror=scan_error):
            dirs[:] = [d for d in dirs if d != ".git" and not (Path(folder) / d).is_symlink()]
            for name in names:
                if not name.endswith(".bak"):
                    continue
                p = Path(folder) / name
                try:
                    if p.is_symlink() or not p.is_file():
                        continue
                    total += p.stat().st_size
                    files.append(p)
                except OSError as exc:
                    errors.append(str(exc))
        if errors:
            messagebox.showwarning(
                "Clean backups",
                "Scan incomplete; no files deleted.\n" + "\n".join(errors[:5]),
                parent=self.w
            )
            return
        if not files:
            messagebox.showinfo("Clean backups", "No .bak files found in this project.", parent=self.w)
            return
        if not messagebox.askyesno(
            "Clean backups",
            f"Project: {root}\n\nPermanently delete {len(files):,} .bak files ({total/1048576:.2f} MiB)?\n\nOriginal files will not be changed. Deleted backups cannot be recovered through the app.",
            parent=self.w
        ):
            return
        deleted = 0
        for p in files:
            try:
                if p.is_symlink() or not p.is_file() or not p.resolve().is_relative_to(root):
                    errors.append(f"Skipped changed path: {p}")
                    continue
                p.unlink()
                deleted += 1
            except OSError as exc:
                errors.append(str(exc))
        result = f"Deleted {deleted:,} of {len(files):,} backup files."
        self.status.set(result)
        if errors:
            messagebox.showwarning("Clean backups", result + "\n\n" + "\n".join(errors[:5]), parent=self.w)
        else:
            messagebox.showinfo("Clean backups", result, parent=self.w)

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
            self.doc = Doc(tuple(self.root / "gfx/blocksets" / (n + ext) for ext in ((".bst", ".attr") if self.profile == "attributes" else (".bst",))))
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
            paths = [self.root / "gfx/tilesets" / (self.loaded + s + ".png") for s in ("", "_bank1")]
            self.tiles = [source_tiles(p) if p.exists() else [] for p in paths]
            if self.profile != "attributes":
                self.tiles[1] = []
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
        if self.profile in ("vanilla", "yellow"):
            return (["SGB Auto"] if self.sgb else []) + ["DMG grayscale", "DMG green"] + [f"SGB palette {i:02X}" + (f" | {name}" if name else "") for i, (name, _) in enumerate(self.sgb_entries)]
        if self.profile == "gbc":
            return ["Day"] + list(GBC_LIGHTING)
        return ["Day"] + [stage for stage in STAGES if stage != "Day" and (self.root / "color/data" / ("map_palettes_" + stage.lower() + ".asm")).exists()]

    def preview_colors(self, stage, map_name=None):
        if self.profile in ("vanilla", "yellow"):
            if stage == "SGB Auto":
                try:
                    i, reason = sgb_map_palette(self.root, self.loaded, map_name, self.sgb_entries)
                    if not 0 <= i < len(self.sgb):
                        raise ValueError("Palette index outside source table")
                    return [self.sgb[i]] * 8, f"SGB Auto | {self.sgb_entries[i][0] or f'{i:02X}'} | {reason}"
                except(OSError, ValueError, KeyError, IndexError) as exc:
                    return [DMG] * 8, "SGB Auto unavailable: " + str(exc)
            p = DMG_GREEN if stage == "DMG green" else self.sgb[int(stage.split()[2], 16)] if stage.startswith("SGB palette ") else DMG
            return [p] * 8, stage + (" | single-palette preview, not SGB screen regions" if stage.startswith("SGB") else "")
        if self.profile == "gbc":
            try:
                self.legacy_attrs = legacy_tile_palettes(self.root, self.loaded)
                self.legacy_ok = True
                colors, source = palettes(self.root, self.loaded, stage, map_name)
                return colors, "Legacy GBC | " + source + " | shared tile palettes (" + str(len(self.legacy_attrs)) + " explicit entries)"
            except(OSError, ValueError, KeyError, IndexError) as exc:
                self.legacy_attrs = [0] * 256
                self.legacy_ok = False
                colors = simulated_lighting([DMG] * 8, stage)
                return colors, "Legacy GBC grayscale fallback: " + str(exc)
        return palettes(self.root, self.loaded, stage, map_name)

    def refresh_palette(self):
        if not self.doc:
            return
        try:
            self.colors, self.source = self.preview_colors(self.stage.get(), None if self.map_preview.get() == "Base tileset" else self.map_preview.get())
        except Exception as e:
            self.colors = [[tuple(bytes.fromhex(c)) for c in p.split()] for p in DEFAULT]
            self.source = "Illustrative palettes: " + str(e)
            messagebox.showwarning("Palette source", self.source)
        self.redraw()

    def rgb_editor(self):
        if self.profile in ("vanilla", "yellow") or not self.doc:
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
        sw = tk.Canvas(win, width=640, height=100, bg=BG, highlightthickness=0)
        sw.pack()
        preview = tk.Canvas(win, width=320, height=160, bg=BG, highlightthickness=0)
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
                sw.create_rectangle(x + 6, 5, x + 154, 69, fill="#%02x%02x%02x" % col, outline=INK)
                sw.create_text(x + 80, 83, text="RGB " + ",".join(map(str, doc.colors[i])), fill=INK, tags=("theme_text",))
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
                doc = RGBPaletteSource(* sources[i])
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
                if self.profile in ("vanilla", "yellow"):
                    self.sgb_entries = sgb_palette_entries(self.root)
                    self.sgb = [c for _, c in self.sgb_entries]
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
        canvas = tk.Canvas(win, width=16 * 44, height=6 * 58, bg=BG, highlightthickness=0)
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
        for b in ((0, 1) if self.profile == "attributes" else (0,)):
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
        if self.profile == "attributes":
            return a
        if self.profile == "gbc":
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
                outline=ACCENT if b == self.block else "#566070",
                tags=("theme_accent",) if b == self.block else (),
                width=2
            )
            c.create_text(x + size // 2, y + size + 10, text=f"{b:02X}", fill=INK, tags=("theme_text",))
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
        c.create_rectangle(x + 1, y + 1, x + 79, y + 79, outline=ACCENT, tags=("theme_accent",), width=3)
        k = self.block * 16 + self.cell
        self.title.set(f"BLOCK {self.block:02X} | CELL {self.cell:X} | TILE {self.doc.t[k]:02X}\nBANK {(self.doc.a[k]>>3)&1} | {LABELS[self.doc.a[k]&7]} | ATTR {self.doc.a[k]:02X}")
        if self.profile != "attributes":
            self.title.set(f"BLOCK {self.block:02X} | CELL {self.cell:X} | TILE {self.doc.t[k]:02X}\n" + ("Shared tile palette" if self.profile == "gbc" else "DMG / SGB preview"))
        self.status.set(f"{self.loaded} | {len(self.doc.t)//16} blocks | {'Unsaved' if self.doc.state()!=self.doc.saved else 'Saved'} | {self.source}")

    def draw_banks(self):
        if not self.doc:
            return
        self.gr = []
        p = self.pal.get()
        for b, c in enumerate(self.banks):
            c.delete("all")
            if b and self.profile != "attributes":
                continue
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
                    c.create_rectangle(x, y, x + 19, y + 19, outline=ACCENT, tags=("theme_accent",), width=2)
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
            c.create_text(x + 38, y + 35, text=f"{i} {LABELS[i]}", fill=INK, tags=("theme_text",))
            if i == p:
                c.create_rectangle(x, y, x + 78, y + 47, outline=ACCENT, tags=("theme_accent",), width=2)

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
        if self.doc and 0 <= i < 96 and (b == 0 or self.profile == "attributes"):
            self.tile = i
            self.bank = b
            self.draw_banks()

    def edit_legacy_palette(self):
        if not self.doc or self.profile != "gbc" or not getattr(self, "legacy_ok", False):
            return
        if self.tile >= len(self.legacy_attrs):
            messagebox.showwarning("Palette", "This tile has no explicit palette entry.")
            return
        try:
            path, aliases = legacy_palette_path(self.root, self.loaded)
            value = simpledialog.askinteger("Shared tile palette", f"Tile {self.tile:02X} | {path.name}\nShared by: {', '.join(aliases)}\n" + " / ".join(f"{i} {label}" for i, label in enumerate(LABELS)), initialvalue=self.legacy_attrs[self.tile], minvalue=0, maxvalue=7, parent=self.w)
            if value is None:
                return
            if not messagebox.askyesno(
                "Shared palette",
                "This updates every use of this tile in the listed tilesets. Save palette change now?",
                parent=self.w
            ):
                return
            change_legacy_palette(self.root, self.loaded, self.tile, value)
            self.refresh_palette()
        except(OSError, ValueError, KeyError, IndexError) as exc:
            messagebox.showerror("Palette", str(exc), parent=self.w)

    def pick_palette(self, e):
        p = e.y // 48 * 4 + e.x // 80
        if self.doc and self.profile == "attributes" and 0 <= p < 8:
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
        if self.profile != "attributes" and not paint:
            self.status.set("This project has no per-cell attributes.")
            return
        k = self.block * 16 + self.cell
        t = self.tile if paint else self.doc.t[k]
        bank = self.bank if paint else (self.doc.a[k] >> 3) & 1
        if t >= 96 or t >= len(self.tiles[bank]):
            messagebox.showwarning("Unavailable tile", "Select valid graphics first.")
            return

        def fn():
            if paint:
                self.doc.t[k] = t
            if self.profile == "attributes":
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
            self.doc.a[k:k + 16] = self.clip[2]
        self.doc.change(fn)
        self.redraw()

    def add_block(self, source=None):
        if not self.doc:
            return
        if self.profile not in ("attributes", "vanilla"):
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
        if b == n - 1 and n > 1 and self.profile in ("attributes", "vanilla"):
            if not messagebox.askyesno("Delete block", f"Remove block {b:02X} from the blockset" + (" and attribute file" if self.profile == "attributes" else "") + "? Other IDs stay unchanged. Script references are not checked."):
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
        if not map_creation_allowed(self.root):
            return
        if not grouped_map_engine(self.root):
            messagebox.showinfo("New outdoor map", "Outdoor creation is not supported for this map engine yet.")
            return
        if not self.doc or not self.save():
            return
        try:
            index = region2_outdoor_count(self.root)
            music = map_music_choices(self.root)
            sprites = outdoor_sprite_sets(self.root)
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
                i, changes = region2_outdoor_plan(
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
        if not map_creation_allowed(self.root):
            return
        if not self.doc:
            return
        if not self.save():
            return
        try:
            locations = indoor_locations(self.root)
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
                index, changes = create_map_plan(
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

    def map_editor(self):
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
        MapEditor(self, catalog)

    def save(self):
        if not self.doc:
            return True
        try:
            if self.doc.state() != self.doc.saved:
                old = len(self.doc.saved[0]) // 16
                new = len(self.doc.t) // 16
                if new < old:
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
        ) if self.profile == "attributes" else 0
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
            if not messagebox.askyesno("Import graphics", f"Replace {target.name}? A backup will be created."):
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


def indoor_locations(root):
    path = root / "data/maps/town_map_entries.asm"
    raw = path.read_text()
    m = re.search(r"(?ms)^InternalMapEntries::?\s*\n(.*?)^\s*assert_table_length\s+NUM_INDOOR_MAP_GROUPS\b", raw)
    if not m:
        raise ValueError("Unsupported indoor town map table.")
    return dict((a, (b, c, d)) for a, b, c, d in re.findall(r"(?m)^\s*indoor_map\s+(\w+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\w+)\s*(?:;[^\n]*)?$", m[1]))


def create_map_plan(root, name, constant, width, height, tileset, fill, border, music, location):
    require_map_creation(root)
    if not re.fullmatch(r"[A-Z][A-Za-z0-9]*", name) or not re.fullmatch(r"[A-Z][A-Z0-9_]*", constant):
        raise ValueError("Use a CamelCase map name and an UPPER_CASE constant.")
    if tileset not in TILESET_IDS:
        raise ValueError("Unknown tileset.")
    capacity, padding = resize_limits(root)
    if not (1 <= width <= 127 and 1 <= height <= 127 and (width + 2 * padding) * (height + 2 * padding) <= capacity):
        raise ValueError("Map dimensions exceed the engine's padded map buffer.")
    blockset = root / "gfx/blocksets" / (blockset_name(root, tileset) + ".bst")
    size = blockset.stat().st_size
    if size % 16 or not all(0 <= v < min(256, size // 16) for v in (fill, border)):
        raise ValueError("Fill or border block is outside the tileset.")
    ids = map_ids(root)
    if constant in ids or name in map_catalog(root):
        raise ValueError("Map already exists.")
    cp = root / "constants/map_constants.asm"
    raw = cp.read_text()
    if re.search(r"\b" + re.escape(constant) + r"\b", raw):
        raise ValueError("Constant already present in source.")
    main = [i for g, i in ids.values() if g == "MAPGROUP_NIHON"]
    if not main or main != list(range(len(main))) or len(main) >= 255:
        raise ValueError("Unsupported map numbering or no free map IDs.")
    if not re.search(r"(?m)^\s*end_indoor_group\s+\w+\s*(?:;[^\n]*)?\n\s*DEF NUM_MAPS EQU const_value", raw):
        raise ValueError("Cannot safely append an indoor map.")
    loc = indoor_locations(root)
    if location not in loc:
        raise ValueError("Select an existing town map location.")
    if music not in map_music_choices(root):
        raise ValueError("Select existing map music.")
    changes = {}

    def insert(path, pattern, addition):
        old = path.read_bytes()
        s = old.decode("utf-8")
        matches = list(re.finditer(pattern, s, re.M))
        if len(matches) != 1:
            raise ValueError("Cannot locate unique insertion point: " + str(path))
        at = matches[0].start()
        changes[path] = (old, (s[:at] + addition + s[at:]).encode("utf-8"))
    insert(
        cp,
        r"^DEF NUM_MAPS EQU const_value\b",
        f"\tmap_const {constant}, {width}, {height}\n\tend_indoor_group {constant}\n"
    )
    for f, entry, opcode in [
        ("data/maps/map_header_banks.asm", f"db BANK({name}_h)", "db"),
        ("data/maps/map_header_pointers.asm", f"dw {name}_h", "dw"),
        ("data/maps/songs.asm", f"db {music}", "db"),
        ("data/wild/grass_water.asm", "dw NothingWildMons", "dw")]:
        path = root / f
        if f.endswith("songs.asm"):
            entry = "db " + music
        # Each supported table uses one directive per map.
        s = path.read_text()
        m = re.search(r"(?ms)^\s*table_width\s+[^\n]+\n(.*?)^\s*assert_table_length\s+NUM_MAPS\b", s)
        if not m or len(re.findall(r"(?m)^\s*" + opcode + r"\s+[^\n]+", m[1])) != len(main):
            raise ValueError("Map table length does not match constants: " + f)
        insert(path, r"^[ \t]*assert_table_length[ \t]+NUM_MAPS\b", "\t" + entry + f" ; {constant}\n")
    x, y, label = loc[location]
    insert(
        root / "data/maps/town_map_entries.asm",
        r"^[ \t]*assert_table_length[ \t]+NUM_INDOOR_MAP_GROUPS\b",
        f"\tindoor_map {constant}, {x}, {y}, {label}\n"
    )
    includes = f'\nSECTION "Editor Map {name}", ROMX\n\nINCLUDE "data/maps/headers/{name}.asm"\nINCLUDE "scripts/{name}.asm"\nINCLUDE "data/maps/objects/{name}.asm"\n{name}_Blocks: INCBIN "maps/{name}.blk"\n\n'
    mp = root / "maps.asm"
    if re.search(r'(?m)^PUSHS\s*\nSECTION FRAGMENT "Cross Region Warp Entries"', mp.read_text()):
        insert(mp, r'^PUSHS[ \t]*\nSECTION FRAGMENT "Cross Region Warp Entries"', includes)
    else:
        old = mp.read_bytes()
        changes[mp] = (old, old + includes.encode())
    for filename, data in {
        f"data/maps/headers/{name}.asm": f"\tmap_header {name}, {constant}, {tileset}" + ("" if implicit_connection_flags(root) else ", 0") + "\n\tend_map_header\n",
        f"scripts/{name}.asm": f"{name}_Script:\n\tjp EnableAutoTextBoxDrawing\n\n{name}_TextPointers:\n\tdef_text_pointers\n",
        f"data/maps/objects/{name}.asm": f"\tobject_const_def\n\n{name}_Object:\n\tdb ${border:02x} ; border block\n\tdef_warp_events\n\tdef_bg_events\n\tdef_object_events\n\tdef_warps_to {constant}\n",
        f"maps/{name}.blk": bytes([fill]) * (width * height)
        }.items():
        path = root / filename
        if path.exists():
            raise ValueError("File already exists: " + filename)
        changes[path] = (None, data.encode() if isinstance(data, str) else data)
    return len(main), changes


def region2_outdoor_count(root):
    path = root / "constants/map_constants.asm"
    raw = path.read_text()
    m = re.search(r"(?ms)^[ \t]*new_map_group[ \t]+MAPGROUP_REGION_2[ \t]*\n(.*?)^DEF FIRST_REGION2_INDOOR_MAP EQU const_value\b", raw)
    if not m:
        raise ValueError("This project does not have a supported Region 2 map group.")
    lines = [l.split(";", 1)[0].strip() for l in m[1].splitlines()]
    count = sum(bool(re.fullmatch(r"map_const\s+\w+\s*,\s*\d+\s*,\s*\d+", l)) for l in lines)
    if any(l and not re.fullmatch(r"map_const\s+\w+\s*,\s*\d+\s*,\s*\d+", l) for l in lines):
        raise ValueError("Unsupported Region 2 outdoor constants.")
    ids = [i for g, i in map_ids(root).values() if g == "MAPGROUP_REGION_2"]
    if ids != list(range(count)):
        raise ValueError("Cannot add outdoor maps after Region 2 interiors without renumbering them.")
    if count >= 128:
        raise ValueError("Region 2 roof palette indexing permits at most 128 outdoor maps.")
    return count


def outdoor_sprite_sets(root):
    return sorted(set(re.findall(r"(?m)^[ \t]*db[ \t]+(SPRITESET_\w+)[ \t]*(?:;[^\n]*)?$", (root / "data/maps/sprite_sets.asm").read_text())))


def region2_outdoor_plan(
    root,
    name,
    constant,
    width,
    height,
    tileset,
    fill,
    border,
    music,
    display,
    x,
    y,
    sprites
):
    require_map_creation(root)
    count = region2_outdoor_count(root)
    if not re.fullmatch(r"[A-Z][A-Za-z0-9]*", name) or not re.fullmatch(r"[A-Z][A-Z0-9_]*", constant):
        raise ValueError("Use a CamelCase map name and UPPER_CASE constant.")
    if not re.fullmatch(r"[A-Z0-9 .!?'-]{1,18}", display):
        raise ValueError("Use a town name of 1–18 uppercase characters.")
    if not (0 <= x <= 15 and 0 <= y <= 15):
        raise ValueError("Town map coordinates must be 0–15.")
    if tileset not in TILESET_IDS:
        raise ValueError("Unknown tileset.")
    capacity, padding = resize_limits(root)
    if not (1 <= width <= 127 and 1 <= height <= 127 and (width + 2 * padding) * (height + 2 * padding) <= capacity):
        raise ValueError("Map dimensions exceed the padded map buffer.")
    size = (root / "gfx/blocksets" / (blockset_name(root, tileset) + ".bst")).stat().st_size
    if size % 16 or not all(0 <= v < min(256, size // 16) for v in (fill, border)):
        raise ValueError("Invalid fill or border block.")
    cp = root / "constants/map_constants.asm"
    if constant in map_ids(root) or re.search(r"\b" + re.escape(constant) + r"\b", cp.read_text()):
        raise ValueError("Map constant already exists.")
    if music not in map_music_choices(root) or sprites not in outdoor_sprite_sets(root):
        raise ValueError("Select existing music and sprite set.")
    changes = {}

    def insert(path, pattern, addition):
        old = path.read_bytes()
        s = old.decode()
        matches = list(re.finditer(pattern, s, re.M))
        if len(matches) != 1:
            raise ValueError("Cannot find unique insertion point in " + str(path))
        at = matches[0].start()
        changes[path] = (old, (s[:at] + addition + s[at:]).encode())

    def table(file, label, directive, entry, ending=None):
        path = root / file
        old = path.read_bytes()
        s = old.decode()
        start = list(re.finditer(r"^" + re.escape(label) + r"::?[ \t]*\r?\n", s, re.M))
        if len(start) != 1:
            raise ValueError("Missing unique table " + label)
        tail = s[start[0].end():]
        if ending:
            ends = list(re.finditer(ending, tail, re.M))
            if len(ends) != 1:
                raise ValueError("Missing table boundary " + label)
            body = tail[:ends[0].start()]
            pos = start[0].end() + ends[0].start()
        else:
            # Header tables end immediately before the lookup function/documentation.
            body = ""
            pos = start[0].end()
            for line in tail.splitlines(keepends=True):
                code = line.split(";", 1)[0].strip()
                if not code or re.match(r"^(?:table_width|" + directive + r")\s+", code):
                    body += line
                    if code:
                        pos = start[0].end() + len(body)
                else:
                    break
            if not re.match(r"\s*(?:;[^\n]*\n\s*)*\w+::?", s[pos:]):
                raise ValueError("Unexpected header table layout " + label)
        rows = [l.split(";", 1)[0].strip() for l in body.splitlines()]
        rows = [l for l in rows if l and not l.startswith("table_width ")]
        if len(rows) != count or any(not re.match(r"^" + directive + r"\s+", l) for l in rows):
            raise ValueError("Table length mismatch: " + label)
        changes[path] = (old, (s[:pos] + "\t" + entry + " ; " + constant + "\n" + s[pos:]).encode())
    insert(
        cp,
        r"^DEF FIRST_REGION2_INDOOR_MAP EQU const_value\b",
        f"\tmap_const {constant}, {width}, {height}\n"
    )
    end = r"^[ \t]*assert_table_length[ \t]+NUM_REGION2_MAPS\b"
    outdoor_end = r"^[ \t]*assert_table_length[ \t]+FIRST_REGION2_INDOOR_MAP\b"
    table("data/maps/map_header_banks.asm", "Region2MapHeaderBanks", "db", f"db BANK({name}_h)")
    table("data/maps/map_header_pointers.asm", "Region2MapHeaderPointers", "dw", f"dw {name}_h")
    table("data/maps/songs.asm", "Region2MapSongBanks", "db", "db " + music, end)
    table("data/wild/grass_water.asm", "Region2WildDataPointers", "dw", "dw NothingWildMons", end)
    table("data/maps/sprite_sets.asm", "Region2MapSpriteSets", "db", "db " + sprites, outdoor_end)
    table(
        "data/maps/town_map_entries.asm",
        "Region2ExternalMapEntries",
        "outdoor_map",
        f"outdoor_map {x}, {y}, {name}Name",
        outdoor_end
    )
    names = root / "data/maps/names.asm"
    old = names.read_bytes()
    if re.search(rb"\b" + name.encode() + rb"Name\b", old):
        raise ValueError("Town name label already exists.")
    changes[names] = (old, old.rstrip(b"\r\n") + f'\n{name}Name: db "{display}@"\n'.encode())
    roof_files = sorted((root / "color/data").glob("roofpalettes*.asm"))
    if not roof_files:
        raise ValueError("Region 2 roof tables are missing.")
    for path in roof_files:
        suffix = path.stem.removeprefix("roofpalettes")
        stage = suffix[1:].capitalize() if suffix else ""
        label = "Region2RoofPalettes" + stage
        roof = "PalletRoof" + ("_" + stage if stage else "")
        if not re.search(r"(?m)^" + roof + r"::?\s*$", path.read_text()):
            raise ValueError("Missing default roof palette: " + roof)
        table(
            str(path.relative_to(root)),
            label,
            "dw",
            "dw " + roof,
            r"^[ \t]*ASSERT\s+\(@\s*-\s*" + label + r"\)\s*/\s*2\s*==\s*FIRST_REGION2_INDOOR_MAP\b"
        )
    includes = f'\nSECTION "Editor Map {name}", ROMX\n\nINCLUDE "data/maps/headers/{name}.asm"\nINCLUDE "scripts/{name}.asm"\nINCLUDE "data/maps/objects/{name}.asm"\n{name}_Blocks: INCBIN "maps/{name}.blk"\n\n'
    insert(root / "maps.asm", r'^PUSHS[ \t]*\nSECTION FRAGMENT "Cross Region Warp Entries"', includes)
    for filename, data in {
        f"data/maps/headers/{name}.asm": f"\tmap_header {name}, {constant}, {tileset}" + ("" if implicit_connection_flags(root) else ", 0") + "\n\tend_map_header\n",
        f"scripts/{name}.asm": f"{name}_Script:\n\tjp EnableAutoTextBoxDrawing\n\n{name}_TextPointers:\n\tdef_text_pointers\n",
        f"data/maps/objects/{name}.asm": f"\tobject_const_def\n\n{name}_Object:\n\tdb ${border:02x} ; border block\n\tdef_warp_events\n\tdef_bg_events\n\tdef_object_events\n\tdef_warps_to {constant}\n",
        f"maps/{name}.blk": bytes([fill]) * (width * height)
        }.items():
        path = root / filename
        if path.exists():
            raise ValueError("File already exists: " + filename)
        changes[path] = (None, data.encode() if isinstance(data, str) else data)
    return count, changes


def map_source_settings(root, name):
    catalog = map_catalog(root)
    path, w, h, ts = catalog[name]
    header = ConnectionHeader(root / "data/maps/headers" / (name + ".asm"))
    group, index = map_ids(root)[header.constant]

    def rows(file, label, opcode):
        data = (root / file).read_text()
        m = re.search(r"(?m)^" + label + r"::?[ \t]*\n", data)
        if not m:
            raise ValueError("Missing table " + label)
        result = []
        for line in data[m.end():].splitlines():
            code = line.split(";", 1)[0].strip()
            if not code or code.startswith("table_width "):
                continue
            if not code.startswith(opcode + " "):
                break
            result.append(code[len(opcode) + 1:].strip())
        return result
    prefix = "Region2" if group == "MAPGROUP_REGION_2" else ""
    music = rows("data/maps/songs.asm", prefix + "MapSongBanks", "db")[index]
    obj = (root / "data/maps/objects" / (name + ".asm")).read_bytes()
    m = re.search(r"(?m)^" + re.escape(name) + r"_Object::?[ \t]*\n[ \t]*db[ \t]+(\$[0-9a-fA-F]+|\d+)\b", obj.decode())
    if not m:
        raise ValueError("Cannot identify border block.")
    border = int(m[1].replace("$", "0x"), 0)
    outdoor = rows("data/maps/town_map_entries.asm", prefix + "ExternalMapEntries", "outdoor_map")
    settings = {
        "width": w,
        "height": h,
        "tileset": header.tileset,
        "music": music,
        "border": border,
        "group": group,
        "outdoor": index < len(outdoor),
        "constant": header.constant,
        "data": path.read_bytes(),
        "objects": obj
    }
    if not grouped_map_engine(root):
        boundary = map_ids(root).get("REDS_HOUSE_1F")
        if boundary is not None:
            settings["outdoor"] = index < boundary[1]
    if settings["outdoor"]:
        x, y, label = [v.strip() for v in outdoor[index].split(",")]
        settings.update(
            x=int(x),
            y=int(y),
            sprites=rows("data/maps/sprite_sets.asm", prefix + "MapSpriteSets", "db")[index]
        )
    return settings


def duplicate_map_plan(
    root,
    source,
    name,
    constant,
    location,
    copy_events=False,
    display=None,
    x=None,
    y=None,
    sprites=None
):
    require_map_creation(root)
    src = map_source_settings(root, source)
    w, h = src["width"], src["height"]
    common = (root, name, constant, w, h, src["tileset"], src["data"][0], src["border"], src["music"])
    if src["outdoor"]:
        if not grouped_map_engine(root):
            raise ValueError("Outdoor duplication is not supported for this map engine yet.")
        index, changes = region2_outdoor_plan(* common, display, x, y, sprites)
    else:
        index, changes = create_map_plan(* common, location)
    path = root / "maps" / (name + ".blk")
    changes[path] = (None, src["data"])
    if copy_events:
        op = root / "data/maps/objects" / (name + ".asm")
        sp = root / "scripts" / (name + ".asm")
        raw = changes[op][1]
        script = changes[sp][1]
        for _, kind, _, args, ex, ey in parse_events(src["objects"]):
            if kind == "warp_event" or (kind == "object_event" and len(args) != 6):
                continue
            lines, pos, newargs, script = append_event(
                raw,
                script,
                name,
                kind,
                ex,
                ey,
                w,
                h,
                "NPC" if kind == "object_event" else "Sign"
            )
            if kind == "object_event":
                # Keep visual sprite and valid movement; no original text or trainer IDs.
                if args[3] not in ("STAY", "WALK") or args[4] not in (
                    "NONE",
                    "ANY_DIR",
                    "UP",
                    "DOWN",
                    "LEFT",
                    "RIGHT",
                    "UP_DOWN",
                    "LEFT_RIGHT"
                ):
                    raise ValueError("Unsupported NPC movement; duplicate layout only.")
                if src["outdoor"] and sprites != src["sprites"]:
                    raise ValueError("Use the original sprite set to copy NPCs.")
                newargs = newargs[:2] + args[2:5] + newargs[5:]
            lines.insert(pos, "\t" + kind + " " + ", ".join(newargs) + "\n")
            raw = "".join(lines).encode()
        changes[op] = (None, raw)
        changes[sp] = (None, script)
    return index, changes


def delete_map_plan(root, name):
    src = map_source_settings(root, name)
    constant = src["constant"]
    group = src["group"]
    ids = map_ids(root)
    index = ids[constant][1]
    group_ids = [i for g, i in ids.values() if g == group]
    if index != max(group_ids):
        raise ValueError("Only the final map in its region can be removed without renumbering other maps.")
    if (group == "MAPGROUP_REGION_2") != src["outdoor"]:
        raise ValueError("Unsupported deletion layout.")
    changes = {}

    def remove(path, pattern):
        old = path.read_bytes()
        s = old.decode()
        new, n = re.subn(pattern, "", s, flags=re.M)
        if n != 1:
            raise ValueError("Expected exactly one generated entry in " + str(path))
        changes[path] = (old, new.encode())
    c = re.escape(constant)
    n = re.escape(name)
    cp = root / "constants/map_constants.asm"
    suffix = "" if src["outdoor"] else r"^[ \t]*end_indoor_group[ \t]+" + c + r"[ \t]*(?:;[^\n]*)?\n"
    remove(cp, r"^[ \t]*map_const[ \t]+" + c + r"[ \t]*,[^\n]*\n" + suffix)
    mp = root / "maps.asm"
    remove(mp, r'^SECTION "Editor Map ' + n + r'", ROMX[ \t]*\n(?:[ \t]*\n)*INCLUDE "data/maps/headers/' + n + r'\.asm"\nINCLUDE "scripts/' + n + r'\.asm"\nINCLUDE "data/maps/objects/' + n + r'\.asm"\n' + n + r'_Blocks: INCBIN "maps/' + n + r'\.blk"\n')
    for f, opcode in [
        ("data/maps/map_header_banks.asm", "db"),
        ("data/maps/map_header_pointers.asm", "dw"),
        ("data/maps/songs.asm", "db"),
        ("data/wild/grass_water.asm", "dw")
    ]:
        remove(root / f, r"^[ \t]*" + opcode + r"[ \t]+[^;\n]+;[ \t]*" + c + r"[ \t]*\n")
    if src["outdoor"]:
        remove(root / "data/maps/sprite_sets.asm", r"^[ \t]*db[ \t]+[^;\n]+;[ \t]*" + c + r"[ \t]*\n")
        remove(root / "data/maps/town_map_entries.asm", r"^[ \t]*outdoor_map[ \t]+[^;\n]+;[ \t]*" + c + r"[ \t]*\n")
        remove(root / "data/maps/names.asm", r"^" + n + r'Name:[ \t]*db[ \t]+"[^"\n]*"[ \t]*\n')
        for p in (root / "color/data").glob("roofpalettes*.asm"):
            remove(p, r"^[ \t]*dw[ \t]+[^;\n]+;[ \t]*" + c + r"[ \t]*\n")
    else:
        remove(root / "data/maps/town_map_entries.asm", r"^[ \t]*indoor_map[ \t]+" + c + r"[ \t]*,[^\n]*\n")
    for p in (
        root / "data/maps/headers" / (name + ".asm"),
        root / "data/maps/objects" / (name + ".asm"),
        root / "scripts" / (name + ".asm"),
        root / "maps" / (name + ".blk")
    ):
        changes[p] = (p.read_bytes(), None)
    # Check all remaining source, including generated object/text symbols and labels.
    symbols = {
        constant,
        name,
        name + "Name",
        name + "_h",
        name + "_Blocks",
        name + "_Object",
        name + "_Script",
        name + "_TextPointers"
    }
    for p, (old, new) in changes.items():
        if new is None and p.suffix == ".asm":
            for line in old.decode().splitlines():
                m = re.match(r"^[ \t]*(?:const_export|dw_const\s+[^,]+,)\s+(\w+)", line)
                if m:
                    symbols.add(m[1])
                m = re.match(r"^(\w+)::?", line)
                if m and line.startswith(name):
                    symbols.add(m[1])
    pat = re.compile(r"\b(?:" + "|".join(re.escape(s) for s in symbols) + r"|(?:GROUP_|MAP_|INDOORGROUP_)" + c + r"|" + c + r"_(?:WIDTH|HEIGHT))\b")
    refs = []
    for p in root.rglob("*.asm"):
        if ".git" in p.parts:
            continue
        data = changes[p][1] if p in changes else p.read_bytes()
        if data is None:
            continue
        for num, line in enumerate(data.decode(errors="replace").splitlines(), 1):
            if pat.search(line.split(";", 1)[0]):
                refs.append(f"{p.relative_to(root)}:{num}")
    if refs:
        raise ValueError("Map still has source references. Remove or redirect them first:\n" + "\n".join(refs[:20]))
    return changes


def map_music_choices(root):
    return sorted(set(re.findall(r"(?m)^\s*db\s+(MUSIC_\w+\s*,\s*(?:BANK\(\w+\)|\w+|\$[0-9a-fA-F]+))\s*(?:;[^\n]*)?$", (root / "data/maps/songs.asm").read_text())))


def resize_blocks(data, w, h, west, east, north, south, fill, capacity=1300, border=3):
    nw = w + west + east
    nh = h + north + south
    if min(nw, nh) < 1 or max(nw, nh) > 127 or (nw + 2 * border) * (nh + 2 * border) > capacity:
        raise ValueError("New dimensions exceed map buffer or coordinate limits.")
    if len(data) != w * h or not 0 <= fill < 256:
        raise ValueError("Invalid map or fill block.")
    if max(0, - west) + max(0, - east) >= w or max(0, - north) + max(0, - south) >= h:
        raise ValueError("Resize must retain part of the original map.")
    out = bytearray([fill]) * (nw * nh)
    for y in range(h):
        for x in range(w):
            if 0 <= x + west < nw and 0 <= y + north < nh:
                out[(y + north) * nw + x + west] = data[y * w + x]
    return bytes(out), nw, nh


def resize_limits(root):
    wram = (root / "ram/wram.asm").read_text()
    const = (root / "constants/map_data_constants.asm").read_text()
    a = re.search(r"(?m)^\s*wOverworldMap::\s+ds\s+(\d+)\b", wram)
    b = re.search(r"(?m)^\s*DEF MAP_BORDER EQU (\d+)\b", const)
    if not a or not b:
        raise ValueError("Cannot determine map capacity from source.")
    return int(a[1]), int(b[1])


def resize_plan(root, name, w, h, nw, nh, west, north):
    """Return path -> (original, replacement), preserving unrelated source."""
    changes = {}
    warnings = []

    def read(p):
        return p.read_bytes().decode()

    def change(p, old, new):
        if old != new:
            changes[p] = (old.encode(), new.encode())
    header = root / "data/maps/headers" / (name + ".asm")
    old = read(header)
    m = re.search(r"(?m)^\s*map_header\s+" + re.escape(name) + r"\s*,\s*(\w+)\s*,", old)
    if not m:
        raise ValueError("Cannot identify map constant.")
    constant = m[1]
    p = root / "constants/map_constants.asm"
    a = read(p)
    pat = r"(?m)^([ \t]*map_const[ \t]+" + re.escape(constant) + r"[ \t]*,[ \t]*)(\d+)([ \t]*,[ \t]*)(\d+)(?=[ \t]*(?:;|$))"
    matches = list(re.finditer(pat, a))
    if len(matches) != 1 or tuple(map(int, (matches[0][2], matches[0][4]))) != (w, h):
        raise ValueError("Map dimension source does not match open map.")
    change(p, a, re.sub(pat, lambda m: m[1] + str(nw) + m[3] + str(nh), a))
    p = root / "data/maps/objects" / (name + ".asm")
    a = read(p)
    event = r"(?m)^([ \t]*(?:warp_event|bg_event|object_event)[ \t]+)(-?\d+)([ \t]*,[ \t]*)(-?\d+)([ \t]*,)"
    if len(re.findall(event, a)) != len(re.findall(r"(?m)^\s*(?:warp_event|bg_event|object_event)\b", a)):
        raise ValueError("Unrecognised event coordinates; resize refused.")

    def shift(m):
        x = int(m[2]) + 2 * west
        y = int(m[4]) + 2 * north
        if not (0 <= x < nw * 2 and 0 <= y < nh * 2):
            raise ValueError("Resize would crop an NPC, sign or warp: " + m[0])
        return m[1] + str(x) + m[3] + str(y) + m[5]
    change(p, a, re.sub(event, shift, a))
    dims = {m[1]: (int(m[2]), int(m[3])) for m in re.finditer(r"(?m)^\s*map_const\s+(\w+)\s*,\s*(\d+)\s*,\s*(\d+)", read(root / "constants/map_constants.asm"))}
    dirs = {"north": "south", "south": "north", "west": "east", "east": "west"}
    conn = r"(?m)^([ \t]*connection[ \t]+)(north|south|west|east)([ \t]*,[ \t]*)(\w+)([ \t]*,[ \t]*)(\w+)([ \t]*,[ \t]*)(-?\d+)(?=[ \t]*(?:;|$))"
    outgoing = {}
    incoming = set()
    for p in sorted(header.parent.glob("*.asm")):
        a = read(p)
        if p != header and not re.search(r"\b" + re.escape(name) + r"\s*,\s*" + re.escape(constant) + r"\b", a):
            continue
        owner = re.search(r"(?m)^\s*map_header\s+(\w+)\s*,\s*(\w+)\s*,", a)
        if not owner:
            raise ValueError("Unrecognised connected header: " + p.name)
        if len(re.findall(conn, a)) != len(re.findall(r"(?m)^\s*connection\b", a)):
            raise ValueError("Unsupported connection syntax.")

        def adjust(m):
            direction, target, tc = m[2], m[4], m[6]
            offset = int(m[8])
            if p != header and target != name:
                return m[0]
            horizontal = direction in ("north", "south")
            delta = west if horizontal else north
            if p == header:
                outgoing[(direction, target)] = offset
                current = (nw, nh)
                other = dims[tc]
                new = offset + delta
                # Added/cropped depth shifts the actual crossing location.
                depth = {
                    "north": north,
                    "south": nh - h - north,
                    "west": west,
                    "east": nw - w - west
                }[direction]
                if depth:
                    warnings.append("Review " + direction + " crossing: boundary moved " + str(depth) + " blocks.")
            else:
                if tc != constant:
                    raise ValueError("Connection target constant mismatch.")
                incoming.add((dirs[direction], owner[1], - offset))
                current = dims[owner[2]]
                other = (nw, nh)
                new = offset - delta
            length = current[0 if horizontal else 1]
            target_len = other[0 if horizontal else 1]
            if other[1 if horizontal else 0] < 3:
                raise ValueError("Connected map must retain a three-block connection strip.")
            src = max(0, - (new + 3)) if new + 3 < 2 else 0
            span = min(length + 3 - new, target_len) - src
            if not - 63 <= new <= 63 or span <= 0 or min(length, new + target_len) <= max(0, new):
                raise ValueError("Resize invalidates connection in " + p.name)
            return "".join(m[i] for i in range(1, 8)) + str(new) if new != offset else m[0]
        new = re.sub(conn, adjust, a)
        change(p, a, new)
    for (direction, target), off in outgoing.items():
        if (direction, target, off) not in incoming:
            raise ValueError("Missing or mismatched reciprocal connection: " + target)
    if any((direction, target) not in outgoing for direction, target, off in incoming):
        raise ValueError("Unmatched incoming connection.")
    warnings.append("Review scripts/" + name + ".asm, external map references, spawn coordinates and scripted movements. No script coordinates are rewritten.")
    return changes, warnings

DIRECTIONS = ("north", "south", "west", "east")
OPPOSITE = dict(zip(DIRECTIONS, ("south", "north", "east", "west")))


class ConnectionHeader:

    def __init__(self, path):
        self.path = path
        self.raw = path.read_bytes()
        self.lines = self.raw.decode().splitlines(keepends=True)
        self.connections = {}
        self.indices = {}
        matches = []
        for i, line in enumerate(self.lines):
            code = line.split(";", 1)[0].strip()
            m = re.fullmatch(r"map_header\s+(\w+)\s*,\s*(\w+)\s*,\s*(\w+)(?:\s*,\s*(.+))?", code)
            if m:
                matches.append((i, m.groups()))
            if code.startswith("connection "):
                m = re.fullmatch(r"connection\s+(north|south|west|east)\s*,\s*(\w+)\s*,\s*(\w+)\s*,\s*(-?\d+)", code)
                if not m or m[1] in self.connections:
                    raise ValueError("Unsupported or duplicate connection: " + path.name)
                self.connections[m[1]] = (m[2], m[3], int(m[4]))
                self.indices[m[1]] = i
        if len(matches) != 1:
            raise ValueError("Unsupported map_header: " + path.name)
        self.index, (self.name, self.constant, self.tileset, flags) = matches[0]
        expected = set(self.connections)
        self.implicit_flags = flags is None
        found = expected if self.implicit_flags else set() if flags == "0" else {v.strip().lower() for v in flags.split("|")}
        if found != expected:
            raise ValueError("Header flags do not match connections: " + path.name)
        if list(self.connections) != [d for d in DIRECTIONS if d in self.connections]:
            raise ValueError("Noncanonical connection order: " + path.name)

    def replacement(self, connections):
        if connections == self.connections:
            return self.raw
        line = self.lines[self.index]
        body, sep, comment = line.rstrip("\r\n").partition(";")
        parts = body.split(",")
        trailing = re.search(r"\s*$", parts[- 1])[0]
        if not self.implicit_flags:
            parts[- 1] = " " + (" | ".join(d.upper() for d in DIRECTIONS if d in connections) or "0") + trailing
        end = line[len(line.rstrip("\r\n")):] or "\n"
        new = ",".join(parts) + (sep + comment if sep else "") + end
        indent = re.match(r"\s*", line)[0]
        # Preserve untouched connection lines and comments.
        for d in DIRECTIONS:
            if d not in connections:
                continue
            if d in self.indices:
                original = self.lines[self.indices[d]]
                if connections[d] == self.connections[d]:
                    new += original
                    continue
                t, c, o = connections[d]
                body, sep, comment = original.rstrip("\r\n").partition(";")
                new += indent + f"connection {d}, {t}, {c}, {o}" + (" " + sep + comment if sep else "") + end
            else:
                t, c, o = connections[d]
                new += indent + f"connection {d}, {t}, {c}, {o}" + end
        return "".join(new if i == self.index else l for i, l in enumerate(self.lines) if i not in self.indices.values()).encode()


def connection_plan(root, source, direction, target, offset, remove=False):
    catalog = map_catalog(root)
    ids = map_ids(root)
    if source not in catalog or target not in catalog or source == target:
        raise ValueError("Select two different recognised maps.")
    a = ConnectionHeader(root / "data/maps/headers" / (source + ".asm"))
    b = ConnectionHeader(root / "data/maps/headers" / (target + ".asm"))
    opposite = OPPOSITE[direction]
    ac = dict(a.connections)
    bc = dict(b.connections)
    old = ac.get(direction)
    other = bc.get(opposite)
    if old and old[:2] != (target, b.constant):
        raise ValueError("This edge is occupied. Remove its existing connection first.")
    if other and other[:2] != (source, a.constant):
        raise ValueError("Neighbour edge is occupied.")
    if bool(old) != bool(other) or (old and old[2] != - other[2]):
        raise ValueError("Existing connection is not reciprocal; repair manually first.")
    if remove:
        if not old:
            raise ValueError("No matching connection to remove.")
        del ac[direction]
        del bc[opposite]
    else:
        if ids[a.constant][0] != ids[b.constant][0]:
            raise ValueError("Cross-group connections are not supported.")
        if a.tileset != b.tileset:
            raise ValueError("Maps must use the same tileset ID for seamless connections.")
        aw, ah = catalog[source][1:3]
        bw, bh = catalog[target][1:3]
        horizontal = direction in ("north", "south")
        al, bl = (aw, bw) if horizontal else (ah, bh)
        if min(ah, bh) < 3 and horizontal or min(aw, bw) < 3 and not horizontal:
            raise ValueError("Both maps need a three-block border strip.")
        if not - 63 <= offset <= 63 or min(al, offset + bl) <= max(0, offset):
            raise ValueError("Offset must leave overlapping map edges.")
        for length, target_len, new in ((al, bl, offset), (bl, al, - offset)):
            src = max(0, - (new + 3)) if new + 3 < 2 else 0
            if min(length + 3 - new, target_len) - src <= 0:
                raise ValueError("Invalid connection strip.")
        ac[direction] = (target, b.constant, offset)
        bc[opposite] = (source, a.constant, - offset)
    return {h.path: (h.raw, new) for h, conns in ((a, ac), (b, bc)) if (new := h.replacement(conns)) != h.raw}


def write_resize(changes):
    stamp = str(time.time_ns())
    temps = {}
    backups = {}
    done = []
    for p, (old, new) in changes.items():
        if (p.read_bytes() if p.exists() else None) != old:
            raise ValueError("Source changed externally: " + str(p))
    try:
        for p, (old, new) in changes.items():
            if old is not None:
                backup = p.with_name(p.name + "." + stamp + ".bak")
                shutil.copy2(p, backup)
                backups[p] = backup
            if new is None:
                continue
            tmp = p.with_name(p.name + "." + stamp + ".tmp")
            temps[p] = tmp
            tmp.write_bytes(new)
            if old is not None:
                shutil.copymode(p, tmp)
        for p, (old, new) in changes.items():
            if new is None:
                p.unlink()
            elif old is None:
                os.link(temps[p], p)
            else:
                os.replace(temps[p], p)
            done.append(p)
    except OSError:
        for p in reversed(done):
            if p in backups:
                shutil.copy2(backups[p], p)
            else:
                p.unlink(missing_ok=True)
        raise
    finally:
        for tmp in temps.values():
            tmp.unlink(missing_ok=True)

EVENT_FIELDS = {
    "warp_event": ("X", "Y", "Destination map", "Destination warp", "Destination group"),
    "bg_event": ("X", "Y", "Text ID"),
    "object_event": (
        "X",
        "Y",
        "Sprite",
        "Movement",
        "Facing",
        "Text ID",
        "Item / trainer class",
        "Trainer number"
    )
    }


def parse_events(raw):
    events = []
    counts = {}
    for i, line in enumerate(raw.decode().splitlines(keepends=True)):
        m = re.match(r"^([ \t]*)(warp_event|bg_event|object_event)[ \t]+([^;\r\n]+)", line)
        if not m:
            continue
        kind = m[2]
        args = tuple(v.strip() for v in m[3].split(","))
        if len(args) not in {"warp_event": (4, 5), "bg_event": (3,), "object_event": (6, 7, 8)}[kind]:
            raise ValueError("Unsupported event on line " + str(i + 1))
        try:
            x, y = (int(v.replace("$", "0x"), 0) for v in args[:2])
        except ValueError:
            raise ValueError("Nonliteral event coordinates on line " + str(i + 1))
        counts[kind] = counts.get(kind, 0) + 1
        events.append((i, kind, counts[kind], args, x, y))
    return events


def event_symbols(root, prefix):
    names = set()
    for path in (root / "constants").glob("*.asm"):
        for line in asm_lines(path):
            m = re.match(r"(?:const|const_export|DEF|REDEF)\s+(" + prefix + r"\w+)\b", line)
            if m:
                if not m[1].startswith("SPRITE_UNUSED_STUDIO_"):
                    names.add(m[1])
    return sorted(names)


def outdoor_sprite_choices(root, name):
    """Return safe shared sprite IDs, or None for indoor maps."""
    header = root / "data/maps/headers" / (name + ".asm")
    m = re.search(r"(?m)^\s*map_header\s+\w+\s*,\s*(\w+)", header.read_text())
    if not m:
        raise ValueError("Map header not recognised.")
    group, index = map_ids(root)[m[1]]
    table = "Region2MapSpriteSets" if group == "MAPGROUP_REGION_2" else "MapSpriteSets"
    path = root / "data/maps/sprite_sets.asm"
    if not path.exists():
        raise ValueError("Sprite set table unavailable.")
    rows = []
    sets = {}
    splits = {}
    section = None
    current = None
    for line in path.read_text().splitlines():
        code, _, comment = line.partition(";")
        code = code.strip()
        comment = comment.strip()
        if re.fullmatch(r"\w+::?", code):
            section = code.rstrip(":")
            current = None
            continue
        if section == "SpriteSets" and not code and re.fullmatch(r"SPRITESET_\w+", comment):
            current = comment
            sets[current] = []
            continue
        if not code.startswith("db "):
            continue
        vals = [v.strip() for v in code[3:].split(",")]
        if section == table:
            rows.extend(vals)
        elif section == "SplitMapSpriteSets" and len(vals) == 4:
            key = comment.split()[0] if comment else ""
            splits[key] = vals[2:]
        elif section == "SpriteSets" and current:
            sets[current].extend(vals)
    if index >= len(rows):
        # A complete table normally ends at FIRST_INDOOR_MAP; distinguish an
        # unsupported/empty table from a verified indoor map where possible.
        constants = root / "constants/map_constants.asm"
        boundary = "FIRST_REGION2_INDOOR_MAP" if group == "MAPGROUP_REGION_2" else "FIRST_INDOOR_MAP"
        group_now = "MAPGROUP_NIHON"
        count = 0
        for line in asm_lines(constants):
            m = re.fullmatch(r"new_map_group\s+(\w+)", line)
            if m:
                group_now = m[1]
                count = 0
                continue
            if group_now != group:
                continue
            if re.match(r"map_const\s+\w+\s*,", line):
                count += 1
            if re.match(r"DEF\s+" + boundary + r"\b", line):
                if index < count:
                    raise ValueError("Outdoor map has no sprite set entry.")
                return None
        if not rows:
            raise ValueError("Empty sprite set table.")
        return None
    key = rows[index]
    if key in sets:
        return sorted(set(sets[key]))
    if key in splits:
        return sorted(set(sets[splits[key][0]]) & set(sets[splits[key][1]]))
    raise ValueError("Unrecognised outdoor sprite set " + key)


def event_choices(root, name, kind, args):
    if kind == "object_event":
        sprites = outdoor_sprite_choices(root, name)
        if sprites is None:
            sprites = event_symbols(root, "SPRITE_")
        facing = ["NONE", "ANY_DIR", "UP", "DOWN", "LEFT", "RIGHT", "UP_DOWN", "LEFT_RIGHT"]
        constants = root / "constants/map_object_constants.asm"
        if constants.exists():
            defined = {m[1] for line in asm_lines(constants) if (m := re.match(r"DEF\s+(\w+)\s+EQU\b", line))}
            facing = [v for v in facing if v in defined]
        choices = {2: sprites, 3: ["STAY", "WALK"], 4: facing}
        if len(args) == 7:
            path = root / "constants/item_constants.asm"
            if path.exists():
                choices[6] = sorted(set(m[1] for line in asm_lines(path) if (m := re.match(r"(?:const|const_export)\s+([A-Z][A-Z0-9_]*)\b", line))))
            else:
                choices[6] = []
        if len(args) == 8:
            choices[6] = event_symbols(root, "OPP_")
        return choices
    if kind == "warp_event":
        ids = map_ids(root)
        return {2: sorted(ids) + ["LAST_MAP", "-1"], 4: sorted({g for g, i in ids.values()})}
    return {}


def validate_event_choices(args, previous, choices):
    for i, allowed in choices.items():
        if i < len(args) and args[i] != previous[i] and args[i] not in allowed:
            raise ValueError("Invalid event property: " + args[i])


def edit_event(raw, line_index, args, width, height):
    old = next((e for e in parse_events(raw) if e[0] == line_index), None)
    if old is None:
        raise ValueError("Event not found.")
    _, kind, _, previous, _, _ = old
    args = tuple(v.strip() for v in args)
    if len(args) != len(previous):
        raise ValueError("Cannot change event type or argument count.")
    for a in args:
        if not re.fullmatch(r"(?:[A-Za-z_][A-Za-z0-9_]*|-?\d+|\$[0-9a-fA-F]+)", a):
            raise ValueError("Use a numeric value or assembly constant.")
    x, y = (int(v.replace("$", "0x"), 0) for v in args[:2])
    if not (0 <= x < width * 2 and 0 <= y < height * 2 and x <= 251 and y <= 251):
        raise ValueError("Event outside map bounds.")
    if kind == "bg_event" and args[2] != previous[2] or kind == "object_event" and args[5] != previous[5]:
        raise ValueError("Text IDs must remain unchanged to preserve script indexing.")
    if kind == "object_event":
        if args[3] not in ("STAY", "WALK") and args[3] != previous[3]:
            raise ValueError("Movement must be STAY or WALK.")
        if args[4] not in (
            "NONE",
            "ANY_DIR",
            "UP",
            "DOWN",
            "LEFT",
            "RIGHT",
            "UP_DOWN",
            "LEFT_RIGHT"
        ) and args[4] != previous[4]:
            raise ValueError("Invalid facing direction.")
    if kind == "warp_event":
        warp = int(args[3].replace("$", "0x"), 0)
        if not 1 <= warp <= 255:
            raise ValueError("Destination warp must be 1–255.")
    if args == previous:
        return raw
    lines = raw.decode().splitlines(keepends=True)
    line = lines[line_index]
    m = re.match(r"^([ \t]*\w+[ \t]+)([^;\r\n]+)", line)
    # Preserve spacing and comments; replace only argument spans.
    pieces = re.split(r"(,)", m[2])
    for i, a in enumerate(args):
        oldarg = pieces[i * 2]
        pieces[i * 2] = re.sub(r"\S(?:.*?\S)?(?=\s*$)", lambda _: a, oldarg, count=1)
    lines[line_index] = m[1] + "".join(pieces) + line[m.end():]
    return "".join(lines).encode()


def append_event(raw, script, map_name, kind, x, y, width, height, template="NPC"):
    """Append without renumbering existing warp or object indices."""
    if not (0 <= x < width * 2 and 0 <= y < height * 2 and x <= 251 and y <= 251):
        raise ValueError("Event outside supported map coordinates.")
    events = parse_events(raw)
    same = [e for e in events if e[1] == kind]
    if len(same) >= {"warp_event": 32, "bg_event": 16, "object_event": 16}[kind]:
        raise ValueError("Event limit reached.")
    lines = raw.decode().splitlines(keepends=True)

    def locate(data, pattern):
        matches = [i for i, l in enumerate(data) if re.match(pattern, l)]
        if len(matches) != 1:
            raise ValueError("Expected one " + pattern + " declaration.")
        return matches[0]
    marker = {
        "warp_event": "def_warp_events",
        "bg_event": "def_bg_events",
        "object_event": "def_object_events"
    }[kind]
    start = locate(lines, r"^\s*" + marker + r"\s*(?:;.*)?$")
    pos = same[- 1][0] + 1 if same else start + 1
    if kind == "warp_event":
        # A self-targeting warp is valid source but must be configured before gameplay.
        args = (str(x), str(y), None, str(len(same) + 1))
        return lines, pos, args, script
    if script is None:
        raise ValueError("Map script is unavailable.")
    sl = script.decode().splitlines(keepends=True)
    head = locate(sl, r"^" + re.escape(map_name) + r"_TextPointers::?\s*(?:;.*)?$")
    if head + 1 >= len(sl) or not re.match(r"^\s*def_text_pointers\s*(?:;.*)?$", sl[head + 1]):
        raise ValueError("Unsupported text pointer table.")
    pointers = []
    for i in range(head + 2, len(sl)):
        m = re.match(r"^\s*dw_const\s+[^,]+,\s*(\w+)\s*(?:;.*)?$", sl[i])
        if m:
            pointers.append((i, m[1]))
        elif sl[i].strip() and not sl[i].lstrip().startswith(";"):
            break
    objects = [e for e in events if e[1] == "object_event"]
    signs = [e for e in events if e[1] == "bg_event"]
    if len(pointers) < len(objects) + len(signs):
        raise ValueError("Text pointer table is incomplete.")
    if any(e[3][5] != pointers[i][1] for i, e in enumerate(objects)):
        raise ValueError("Object text IDs do not follow pointer order; manual editing required.")
    if any(e[3][2] not in [p[1] for p in pointers[len(objects):]] for e in signs):
        raise ValueError("Sign text IDs are not symbolic table entries.")
    prefix = map_name.upper() + "_EDITOR_" + template.upper()
    n = 1
    while prefix + str(n) in raw.decode() or prefix + str(n) in script.decode():
        n += 1
    symbol = prefix + str(n)
    textid = "TEXT_" + symbol
    label = map_name + "Editor" + template.title() + str(n) + "Text"
    insert_index = len(objects) if kind == "object_event" else len(pointers)
    p = pointers[insert_index][0] if insert_index < len(pointers) else pointers[- 1][0] + 1 if pointers else head + 2
    sl.insert(p, f"\tdw_const {label}, {textid}\n")
    sl.extend(["\n", f"{label}:\n", "\ttext_asm\n", "\trst TextScriptEnd\n"])
    if kind == "object_event":
        sprites = {"NPC": "SPRITE_GIRL", "Trainer": "SPRITE_HIKER", "Item": "SPRITE_POKE_BALL"}
        args = (str(x), str(y), sprites[template], "STAY", "NONE", textid)
        const = locate(lines, r"^\s*object_const_def\s*(?:;.*)?$")
        exports = [i for i, l in enumerate(lines) if re.match(r"^\s*const_export\s+", l)]
        if len(exports) != len(objects) or any(i <= const or i >= start for i in exports):
            raise ValueError("Object constant declarations do not match existing objects.")
        at = exports[- 1] + 1 if exports else const + 1
        lines.insert(at, f"\tconst_export {symbol}\n")
        if at <= pos:
            pos += 1
    else:
        args = (str(x), str(y), textid)
    return lines, pos, args, "".join(sl).encode()


def warp_endpoints(root, name, position, catalog):
    if name not in catalog:
        raise ValueError("Unknown map.")
    _, w, h, _ = catalog[name]
    x, y = position
    if not (0 <= x < min(w * 2, 252) and 0 <= y < min(h * 2, 252)):
        raise ValueError("Warp outside map.")
    header = root / "data/maps/headers" / (name + ".asm")
    m = re.search(r"(?m)^[ \t]*map_header\s+\w+\s*,\s*(\w+)\s*,", header.read_text())
    if not m:
        raise ValueError("Unrecognised map header.")
    constant = m[1]
    group, _ = map_ids(root)[constant]
    path = root / "data/maps/objects" / (name + ".asm")
    raw = path.read_bytes()
    events = parse_events(raw)
    lines = raw.decode().splitlines(keepends=True)
    markers = []
    for marker in ("def_warp_events", "def_bg_events"):
        found = [i for i, line in enumerate(lines) if line.split(";", 1)[0].strip() == marker]
        if len(found) != 1:
            raise ValueError("Unsupported event table in " + name)
        markers.append(found[0])
    start, end = markers
    if start >= end:
        raise ValueError("Invalid warp table order.")
    warps = [e for e in events if e[1] == "warp_event"]
    # Do not guess counts for macros, includes, or conditional warp tables.
    if any(line.split(";", 1)[0].strip() and not re.match(r"^[ \t]*warp_event\s+", line) for line in lines[start + 1:end]) or any(not start < e[0] < end for e in warps):
        raise ValueError("Nonliteral warp table in " + name)
    if any(e[4:] == position for e in events):
        raise ValueError("An event already occupies that square in " + name)
    limits = root / "constants/map_data_constants.asm"
    limit = 32
    if limits.exists():
        match = re.search(r"(?m)^\s*DEF MAX_WARP_EVENTS EQU (\d+)\b", limits.read_text())
        if match:
            limit = min(255, int(match[1]))
    if len(warps) >= limit:
        raise ValueError("Warp limit reached in " + name)
    return path, raw, lines, warps[- 1][0] + 1 if warps else start + 1, len(warps) + 1, constant, group


def reciprocal_warp_plan(root, source, source_xy, target, target_xy):
    if source == target:
        raise ValueError("Choose a different destination map.")
    catalog = map_catalog(root)
    a = warp_endpoints(root, source, source_xy, catalog)
    b = warp_endpoints(root, target, target_xy, catalog)
    cross = a[6] != b[6]
    if cross:
        macros = (root / "macros/scripts/maps.asm").read_text()
        if not re.search(r"(?m)^\s*ASSERT\s+_NARG\s*==\s*4\s*\|\|\s*_NARG\s*==\s*5", macros) or "Cross Region Warp Entries" not in macros:
            raise ValueError("Cross-region warp metadata is not supported by this project.")
    changes = {}
    for own, other, xy in ((a, b, source_xy), (b, a, target_xy)):
        path, raw, lines, pos, num, constant, group = own
        args = [str(xy[0]), str(xy[1]), other[5], str(other[4])]
        if cross:
            args.append(other[6])
        lines.insert(pos, "\twarp_event " + ", ".join(args) + "\n")
        changes[path] = (raw, "".join(lines).encode())
    return changes, a[4], b[4]


def warp_preview(root, name, entry, profile, stage, *, context_preview=False):
    path, w, h, ts = entry
    base = root / "gfx/blocksets" / ts
    doc = Doc(tuple(base.with_suffix(ext) for ext in ((".bst", ".attr") if profile == "attributes" else (".bst",))))
    tiles = [source_tiles(p) if p.exists() else [] for p in [root / "gfx/tilesets" / (ts + ".png"), root / "gfx/tilesets" / (ts + "_bank1.png")]]
    colors = [DMG] * 8
    attrs = []
    try:
        if profile in ("vanilla", "yellow"):
            entries = sgb_palette_entries(root)
            if stage == "SGB Auto":
                i, _ = sgb_map_palette(root, ts, name, entries)
                colors = [entries[i][1]] * 8
            elif stage == "DMG green":
                colors = [DMG_GREEN] * 8
            elif stage.startswith("SGB palette "):
                colors = [entries[int(stage.split()[2], 16)][1]] * 8
        else:
            colors, _ = palettes(root, ts, stage, name, context_preview=context_preview)
            if profile == "gbc":
                attrs = legacy_tile_palettes(root, ts)
    except(OSError, ValueError, KeyError, IndexError) as exc:
        if context_preview and profile not in ("vanilla", "yellow"):
            raise ValueError("Map palette unavailable: " + str(exc)) from exc
    im = Image.new("RGB", (w * 32, h * 32))
    cache = {}
    for i, b in enumerate(path.read_bytes()):
        if b not in cache:
            block = Image.new("RGB", (32, 32), "#b03080")
            if b < len(doc.t) // 16:
                for j in range(16):
                    k = b * 16 + j
                    t = doc.t[k]
                    a = doc.a[k] if profile == "attributes" else attrs[t] if t < len(attrs) else 0
                    block.paste(render(tiles, t, a, colors, 1), (j % 4 * 8, j // 4 * 8))
            cache[b] = block
        im.paste(cache[b], (i % w * 32, i // w * 32))
    return im


class MapEditor:

    def __init__(self, app, catalog):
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
        self.win.transient(app.w)
        settings_menu(self.win)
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
            state="normal" if map_creation_allowed(app.root) else "disabled"
        ).pack(side="left", padx=4)
        ttk.Button(preview, text="Delete map", command=self.delete_map_dialog).pack(side="left", padx=4)
        self.stage = tk.StringVar(value=app.stage.get())
        ttk.Label(preview, text="Time of day").pack(side="left", padx=4)
        st = ttk.Combobox(
            preview,
            textvariable=self.stage,
            values=app.stage_choices(),
            state="readonly",
            width=22
        )
        st.pack(side="left", padx=4)
        st.bind("<<ComboboxSelected>>", lambda e: self.refresh_palette())
        self.palette_info = tk.StringVar()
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
            c = tk.Canvas(f, bg=BG, width=width)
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
        if not map_creation_allowed(self.app.root):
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
                region2_outdoor_count(root)
                sets = outdoor_sprite_sets(root)
                fields.extend([
                    ("Display name", "NEW MAP", None),
                    ("Town map X", str(src["x"]), None),
                    ("Town map Y", str(src["y"]), None),
                    ("Sprite set", src["sprites"] if src["sprites"] in sets else sets[0], sets)
                ])
            else:
                loc = list(indoor_locations(root))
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
                    index, changes = duplicate_map_plan(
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
                    index, changes = duplicate_map_plan(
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
        if not self.save():
            return
        root = self.app.root
        name = self.loaded
        try:
            changes = delete_map_plan(root, name)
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
            canvas = tk.Canvas(frame, bg=BG, width=450, height=450, highlightthickness=0)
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
                im = warp_preview(root, name, catalog[name], self.app.profile, self.stage.get())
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
                c.create_text(10, 10, anchor="nw", text=str(e), fill=INK, tags=("theme_text",), width=380)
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
        canvas = tk.Canvas(win, bg=BG, height=500, width=820, highlightthickness=0)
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
                for name, entry, xx, yy, color in ((self.loaded, a, 0, 0, ACCENT), (target.get(), b, dx, dy, "#e5b967")):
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
                doc = Doc(tuple(self.app.root / "gfx/blocksets" / (tileset + ext) for ext in ((".bst", ".attr") if self.app.profile == "attributes" else (".bst",))))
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
        cv = tk.Canvas(win, width=580, height=420, bg=BG, highlightthickness=0)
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

    def load_palette(self):
        try:
            self.colors, source = self.app.preview_colors(self.stage.get(), self.loaded)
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
            self.blocks.create_text(x + size // 2, y + size + 10, text=f"{i:02X}", fill=INK, tags=("theme_text",))
            if i == self.brush:
                self.blocks.create_rectangle(x, y, x + size, y + size, outline=ACCENT, tags=("theme_accent",), width=2)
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
        self.info.set(f"{self.width} × {self.height} | Brush {self.brush:02X} | " + ("Unsaved resize" if self.resize_pending else "Unsaved" if bytes(self.data) != self.saved or self.event_raw != self.event_saved or self.script_raw != self.script_saved else "Saved"))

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
                outline=ACCENT,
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



def sprite_paths(root):
    """Find editable source PNGs, not generated 2bpp or compressed files."""
    paths = []
    folders = ("gfx/sprites", "gfx/pokemon", "gfx/pics", "gfx/trainers", "gfx/gstrainers")
    if detect_profile(root) == "yellow":
        folders += ("gfx/pikachu", "gfx/surfing_pikachu", "gfx/player")
    for folder in folders:
        base = root / folder
        if base.is_dir():
            paths.extend(p for p in base.rglob("*.png")
                         if p.is_file() and not p.is_symlink()
                         and p.resolve().is_relative_to(root.resolve()))
    return sorted(set(paths))


SPRITE_CATEGORIES = (
    "All sprites", "Pokémon front", "Pokémon back", "Overworld", "Trainers", "Other graphics"
)


def sprite_category(root, path):
    parts = tuple(part.lower() for part in path.relative_to(root).parts)
    if parts[:2] == ("gfx", "pokemon"):
        if any(p in ("front", "gsfront", "front_rg") for p in parts[2:-1]) or path.stem.lower() == "front":
            return "Pokémon front"
        if any(p in ("back", "gsback") for p in parts[2:-1]) or path.stem.lower() == "back":
            return "Pokémon back"
    if parts[:2] == ("gfx", "sprites"):
        return "Overworld"
    if parts[:2] in (("gfx", "trainers"), ("gfx", "gstrainers")) or parts[:3] == ("gfx", "pics", "trainers"):
        return "Trainers"
    return "Other graphics"


def sprite_graphics_generation(root, path):
    parts = path.relative_to(root).parts
    if parts[:2] == ("gfx", "gstrainers"):
        return 2
    if parts[:2] == ("gfx", "trainers"):
        return 1
    if parts[:2] == ("gfx", "pokemon") and len(parts) >= 4:
        if parts[2] in ("gsfront", "gsback"):
            return 2
        if parts[2] in ("front", "back", "front_rg"):
            return 1
    return None


def active_sprite_graphics(root, path):
    generation = sprite_graphics_generation(root, path)
    gen2 = gbc_gen2(root)
    return generation is None or gen2 is None or generation == (2 if gen2 else 1)


def filter_sprites(root, paths, category, query):
    query = query.strip().casefold()
    return [path for path in paths
            if (category == "All sprites" or sprite_category(root, path) == category)
            and query in str(path.relative_to(root)).casefold()]


def read_sprite(raw):
    from io import BytesIO

    with Image.open(BytesIO(raw)) as source:
        image = source.convert("RGBA")
        width, height = image.size
        if not width or not height or width % 8 or height % 8:
            raise ValueError("Sprite dimensions must be multiples of 8.")
        if width * height > 65536:
            raise ValueError("This image is too large for the sprite editor.")
        pixels = []
        for r, g, b, a in (image.get_flattened_data() if hasattr(image, "get_flattened_data") else image.getdata()):
            if a != 255 or r != g or g != b or r not in (0, 85, 170, 255):
                raise ValueError("Expected four-level grayscale Game Boy source graphics.")
            pixels.append((255 - r) // 85)
        return width, height, bytes(pixels)


def sprite_png(width, height, pixels):
    import struct
    import zlib

    if len(pixels) != width * height or any(p > 3 for p in pixels):
        raise ValueError("Invalid sprite pixels.")
    if width <= 0 or height <= 0 or width % 8 or height % 8:
        raise ValueError("Invalid sprite dimensions.")

    def chunk(name, data):
        return (struct.pack(">I", len(data)) + name + data
                + struct.pack(">I", zlib.crc32(name + data) & 0xffffffff))

    # PNG grayscale samples run black to white, inverse to GB colour indices.
    rows = bytearray()
    for y in range(height):
        rows.append(0)
        for x in range(0, width, 4):
            start = y * width + x
            value = 0
            for pixel in pixels[start:start + 4]:
                value = (value << 2) | (3 - pixel)
            rows.append(value)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 2, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows))
            + chunk(b"IEND", b""))



TRAINER_ORDER = "HERO YOUNGSTER BUGCATCHER LASS SAILOR JR_TRAINER_M JR_TRAINER_F POKEMANIAC SUPERNERD HIKER BIKER BURGLAR ENGINEER JUGGLER FISHERMAN SWIMMER CUEBALL GAMBLER BEAUTY PSYCHIC ROCKER JUGGLER2 TAMER BIRDKEEPER BLACKBELT GARY1 OAK CHIEF SCIENTIST GIOVANNI ROCKET COOLTRAINER_M COOLTRAINER_F BRUNO BROCK MISTY LT_SURGE ERIKA KOGA BLAINE SABRINA GENTLEMAN GARY2 GARY3 LORELEI CHANNELER AGATHA LANCE"


def gbc_gen2(root):
    path = root / "includes.asm"
    if path.is_file():
        match = re.search(r"(?m)^\s*DEF\s+GEN_2_GRAPHICS\s+EQU\s+([01])\b", path.read_text())
        if match:
            return match[1] == "1"
    return None


def gbc_palette_choices(root):
    gen2 = gbc_gen2(root)
    if gen2 is None:
        return {}
    path = root / "data/sgb/sgb_palettes.asm"
    if not path.is_file():
        return {}
    result = {}
    active = [True]
    for line in path.read_text().splitlines():
        code, _, comment = line.partition(";")
        code = code.strip()
        if code.startswith("IF "):
            cond = code[3:].strip()
            active.append(active[-1] and {"GEN_2_GRAPHICS": gen2, "DEF(_RED)": True, "DEF(_BLUE)": False}.get(cond, False))
        elif code == "ELSE" and len(active) > 1:
            active[-1] = active[-2] and not active[-1]
        elif code == "ENDC" and len(active) > 1:
            active.pop()
        elif active[-1] and code.startswith("RGB "):
            name = re.search(r"\bPAL_\w+", comment)
            try:
                vals = [int(v.strip()) for v in code[4:].split(",")]
            except ValueError:
                continue
            if name and len(vals) == 12 and all(0 <= v <= 31 for v in vals):
                result[name[0]] = [tuple(v * 255 // 31 for v in vals[i:i+3]) for i in range(0,12,3)]
    constants = root / "constants/palette_constants.asm"
    if not constants.is_file():
        return {}
    names = set(re.findall(r"(?m)^\s*const\s+(PAL_\w+)", constants.read_text()))
    return {k:v for k,v in result.items() if k in names}


def gbc_battle_entry(root, sprite):
    path = root / "data/pokemon/palettes.asm"
    gen2 = gbc_gen2(root)
    if gen2 is None or not path.is_file():
        return None
    raw = path.read_bytes()
    match = re.search(rb"(?ms)^IF GEN_2_GRAPHICS[^\n]*\n(.*?)^ELSE[^\n]*\n(.*?)^ENDC\b", raw)
    if not match:
        return None
    pattern = rb"(?m)^[ \t]*db[ \t]+(PAL_\w+)[ \t]*(?:;[ \t]*([^\r\n]*))?"
    old = list(re.finditer(pattern, match[2]))
    new = list(re.finditer(pattern, match[1]))
    if len(old) != 152 or len(new) != 200:
        return None
    def key(value):
        return re.sub(r"[^a-z0-9]", "", value.lower())
    stem = key(sprite.stem)
    category = sprite_category(root, sprite)
    if category == "Trainers":
        if not gen2:
            return None  # Engine uses a fixed constant in this configuration.
        names = TRAINER_ORDER.split()
        aliases = {"fisher":"fisherman", "profoak":"oak", "rival1":"gary1", "rival2":"gary2", "rival3":"gary3"}
        stem = aliases.get(stem, stem)
        hits = [i for i,n in enumerate(names) if key(n)==stem]
        if stem == "juggler":
            return None  # Two trainer IDs share this sprite.
        if len(hits)!=1:
            return None
        index = 152 + hits[0]
        row, offset, name = new[index], match.start(1), names[hits[0]]
    elif category.startswith("Pokémon"):
        folder = sprite.parent.name
        suffix = "b" if category.endswith("back") else "f"
        candidates = [stem, stem[:-1]] if stem.endswith(suffix) else [stem]
        hits = []
        for candidate in candidates:
            hits = [i for i,r in enumerate(old) if r[2] and key(r[2].decode().strip())==candidate]
            if hits:
                break
        if len(hits)!=1:
            return None
        index = hits[0]
        row, offset = (new[index], match.start(1)) if gen2 else (old[index], match.start(2))
        name = old[index][2].decode().strip()
    else:
        return None
    a,b = row.span(1)
    return path,raw,(offset+a,offset+b),row[1].decode(),name


def gbc_overworld_choices(root):
    path = root / "color/data/spritepalettes.asm"
    if not path.is_file():
        return {}
    match = re.search(r"(?ms)^SpritePalettes::?[^\n]*\n(.*?)^SpritePalettesNite:", path.read_text())
    if not match:
        return {}
    colors = []
    for line in match[1].splitlines():
        row = re.fullmatch(r"\s*RGB\s+(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:;.*)?", line)
        if row:
            vals = [int(v) for v in row.groups()]
            if any(v>31 for v in vals):
                return {}
            colors.append(tuple(v*255//31 for v in vals))
    if len(colors)!=32:
        return {}
    names = "ORANGE BLUE GREEN BROWN PURPLE EMOJI TREE ROCK".split()
    # Only expose symbols actually present in source, not hypothetical constants.
    source = (root / "color/sprites.asm").read_text()
    defined = set(re.findall(r"\bSPR_PAL_\w+", source))
    choices = {"SPR_PAL_"+n:colors[i*4:i*4+4] for i,n in enumerate(names) if "SPR_PAL_"+n in defined}
    if "SPR_PAL_RANDOM" in defined:
        choices["SPR_PAL_RANDOM"] = colors[:4]
    return choices


def gbc_overworld_entry(root, sprite):
    path = root / "color/sprites.asm"
    table = root / "data/sprites/sprites.asm"
    graphics = root / "gfx/sprites.asm"
    if not all(p.is_file() for p in (path,table,graphics)):
        return None
    raw = path.read_bytes()
    start = re.search(rb"(?m)^SpritePaletteAssignments::?", raw)
    if not start:
        return None
    end = re.search(rb"(?m)^\s*assert_table_length\b", raw[start.end():])
    if not end:
        return None
    rows = list(re.finditer(rb"(?m)^[ \t]*db[ \t]+(SPR_PAL_\w+)\b", raw[start.end():start.end()+end.start()]))
    pointers = re.findall(r"(?m)^\s*overworld_sprite\s+(\w+)\s*,\s*\d+\s*;\s*(SPRITE_\w+)", table.read_text())
    relative = sprite.relative_to(root).with_suffix(".2bpp").as_posix()
    labels = set(re.findall(r'(?m)^(\w+)::?\s+INCBIN\s+"'+re.escape(relative)+r'"', graphics.read_text()))
    hits = [i for i,(label,_) in enumerate(pointers) if label in labels]
    if len(rows)!=len(pointers) or len(hits)!=1:
        return None
    i=hits[0]
    row=rows[i]
    a,b=row.span(1)
    return path,raw,(start.end()+a,start.end()+b),row[1].decode(),pointers[i][1]


def pokemon_palette_entry(root, sprite):
    if detect_profile(root) == "gbc":
        return gbc_battle_entry(root, sprite)
    """Resolve the species from its source picture, never from sprite order."""
    relative = sprite.relative_to(root)
    parts = relative.parts
    if len(parts) < 3 or parts[:2] != ("gfx", "pokemon"):
        return None

    def key(name):
        return re.sub(r"[^a-z0-9]", "", name.lower())

    stem = sprite.stem.lower()
    if stem in ("front", "back") and len(parts) >= 4:
        species = parts[-2]
    elif len(parts) >= 4 and parts[-2].lower() in ("front", "back"):
        species = stem
    else:
        species = re.sub(r"[_-]?(front|back)$", "", stem)
    table = root / "data/pokemon/palettes.asm"
    if not table.is_file():
        return None
    raw = table.read_bytes()
    candidates = [key(species)]
    # Retail pokered uses e.g. pikachub.png in gfx/pokemon/back.
    # Try the frame suffix only when the containing directory agrees.
    if len(parts) >= 4:
        suffix = {"back": "b", "front": "f"}.get(parts[-2].lower())
        if suffix and stem.endswith(suffix) and len(stem) > 1:
            candidates.append(key(stem[:-1]))
    matches = []
    pattern = rb"(?m)^[ \t]*db[ \t]+(PAL_[A-Z0-9_]+)[ \t]*;[ \t]*([A-Z0-9_]+)[ \t]*\r?$"
    rows = list(re.finditer(pattern, raw))
    for candidate in candidates:
        matches = [match for match in rows if key(match[2].decode()) == candidate]
        if matches:
            break
    if len(matches) != 1:
        return None
    match = matches[0]
    return table, raw, match.span(1), match[1].decode(), match[2].decode()


def trainer_palette_entry(root):
    table = root / "data/pokemon/palettes.asm"
    if not table.is_file():
        return None
    raw = table.read_bytes()
    match = re.search(rb"(?m)^MonsterPalettes::?[ \t]*(?:;[^\r\n]*)?\r?\n"
                      rb"(?:[ \t]*(?:;[^\r\n]*)?\r?\n|[ \t]*table_width[^\r\n]*\r?\n)*"
                      rb"[ \t]*db[ \t]+(PAL_[A-Z0-9_]+)\b", raw)
    if match is None:
        return None
    return table, raw, match.span(1), match[1].decode(), "Shared trainer palette"


def pokemon_palette_choices(root):
    constants = root / "constants/palette_constants.asm"
    if not constants.is_file():
        return {}
    names = set(re.findall(r"(?m)^\s*const\s+(PAL_[A-Z0-9_]+)\b", constants.read_text()))
    table = "CGBBasePalettes" if detect_profile(root) == "yellow" else "SuperPalettes"
    entries = sgb_palette_entries(root, table)
    return {name: colors for name, colors in entries if name in names}


def yellow_fixed_sprite_palette(root, sprite):
    """Preview fixed palette uses without inventing a writable assignment."""
    if detect_profile(root) != "yellow":
        return None
    parts = sprite.relative_to(root).parts
    if parts[:2] == ("gfx", "pikachu"):
        return "PAL_PIKACHU_PORTRAIT", "Pikachu expression portrait palette (fixed by engine)"
    if parts[:2] == ("gfx", "player"):
        if sprite.stem == "redb":
            entry = trainer_palette_entry(root)
            if entry:
                return entry[3], "Player battle portrait (shared battle palette)"
        if sprite.stem in ("red", "redb", "shrink1", "shrink2"):
            return "PAL_MEWMON", "Player portrait (generic / trainer card palette)"
    return None


def pokemon_palette_change(entry, palette, choices):
    path, raw, (start, end), original, species = entry
    if palette not in choices:
        raise ValueError("Select a defined palette.")
    if raw[start:end] != original.encode():
        raise ValueError("Invalid palette entry.")
    return path, (raw, raw[:start] + palette.encode() + raw[end:])


def flip_sprite(width, height, pixels, horizontal):
    rows = [pixels[y * width:(y + 1) * width] for y in range(height)]
    return b"".join(row[::-1] for row in rows) if horizontal else b"".join(rows[::-1])


def walking_frames(width, height, pixels, direction):
    if (width, height) != (16, 96):
        raise ValueError("Walking preview requires a 16 × 96 six-frame sheet.")
    index = {"Down": 0, "Up": 1, "Left": 2, "Right": 2}[direction]
    size = 16 * 16
    stand = bytes(pixels[index * size:(index + 1) * size])
    walk = bytes(pixels[(index + 3) * size:(index + 4) * size])
    if direction == "Right":
        stand = flip_sprite(16, 16, stand, True)
        walk = flip_sprite(16, 16, walk, True)
    alternate = flip_sprite(16, 16, walk, True) if direction in ("Down", "Up") else walk
    return stand, walk, stand, alternate


def gbc_sprite_palette_table(root, count):
    path = root / "color/sprites.asm"
    if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("Unsafe palette table path.")
    raw = path.read_bytes()
    block = re.search(rb"(?ms)^SpritePaletteAssignments::?[^\n]*\n(.*?)^[ \t]*assert_table_length NUM_SPRITES[ \t]*\r?$", raw)
    if block is None:
        raise ValueError("Could not locate the GBC sprite palette table.")
    # Match only the body, with absolute offsets for source edits.
    pattern = re.compile(rb"(?m)^[ \t]*db[ \t]+(SPR_PAL_\w+)[ \t]*(?:;[^\r\n]*)?\r?\n")
    rows = list(pattern.finditer(raw, block.start(1), block.end(1)))
    if len(rows) != count:
        raise ValueError("GBC palette table and sprite pointers have different lengths.")
    return path, raw, rows, block.end(1)


def new_overworld_sprite(root, name, walking, pixels, palette=None):
    profile = detect_profile(root)
    if profile not in ("vanilla", "gbc"):
        raise ValueError("Sprite creation is supported for vanilla and PokéRed GBC.")
    name = name.strip().lower()
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", name):
        raise ValueError("Use a name containing letters, digits and underscores.")
    symbol = "SPRITE_" + name.upper()
    label = "Studio" + "".join(part.capitalize() for part in name.split("_")) + "Sprite"
    constants = root / "constants/sprite_constants.asm"
    table = root / "data/sprites/sprites.asm"
    graphics = root / "gfx/sprites.asm"
    engine = root / "engine/overworld/map_sprites.asm"
    png = root / "gfx/sprites" / (name + ".png")
    for path in (constants, table, graphics, engine, png):
        if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
            raise ValueError("Unsafe source path: " + str(path))
    if png.exists() or png.with_suffix(".2bpp").exists():
        raise ValueError("Sprite graphics already exist.")
    c, t, g, e = (path.read_bytes() for path in (constants, table, graphics, engine))
    if any(re.search(rb"\b" + symbol.encode() + rb"\b", raw) for raw in (c, t)):
        raise ValueError("Sprite constant already exists.")
    if re.search(rb"\b" + label.encode() + rb"\b", g + t):
        raise ValueError("Sprite graphics label already exists.")
    # Require a sequential vanilla table; do not guess at modified layouts.
    names = re.findall(rb"(?m)^[ \t]*const[ \t]+(SPRITE_\w+)\b", c)
    rows = re.findall(rb"(?m)^[ \t]*overworld_sprite[ \t]+\w+,[ \t]*(4|12)[ \t]*;[ \t]*(SPRITE_\w+)[ \t]*\r?$", t)
    if not names or names[0] != b"SPRITE_NONE" or [row[1] for row in rows] != names[1:]:
        raise ValueError("Sprite constants and pointer table do not match.")
    if len(names) > 128:
        raise ValueError("Vanilla sprite pointer arithmetic supports at most 128 IDs.")
    def insert(raw, pattern, line):
        matches = list(re.finditer(pattern, raw, re.M))
        if len(matches) != 1:
            raise ValueError("Could not locate a unique sprite table boundary.")
        pos = matches[0].start()
        return raw[:pos] + line + raw[pos:]
    cn = insert(c, rb"^DEF NUM_SPRITES EQU const_value - 1[ \t]*\r?$",
                f"\tconst {symbol} ; ${len(names):02x}\n".encode())
    tn = insert(t, rb"^[ \t]*assert_table_length NUM_SPRITES[ \t]*\r?$",
                f"\toverworld_sprite {label}, {12 if walking else 4} ; {symbol}\n".encode())
    gn = g.rstrip(b"\r\n") + (f'\n\nSECTION "Studio NPC {name}", ROMX\n\n'
                                  f'{label}:: INCBIN "gfx/sprites/{name}.2bpp"\n').encode()
    # Look up the registered byte count, preserving registers and the saved VRAM slot.
    old = rb"(?m)^[ \t]*cp FIRST_STILL_SPRITE[^\r\n]*\r?\n[ \t]*jr c, \.notFourTileSprite[ \t]*\r?\n"
    replacement = b"""\tpush hl
\tpush de
\tdec a
\tadd a
\tadd a
\tld e, a
\tld d, 0
\trl d
\tld hl, SpriteSheetPointerTable + 2
\tadd hl, de
\tld a, [hl]
\tpop de
\tpop hl
\tcp 4 tiles
\tjr nz, .notFourTileSprite
"""
    en = e
    if walking:
        if replacement not in e:
            en, count = re.subn(old, lambda _: replacement, e)
            if count != 1:
                raise ValueError("Unsupported sprite loader; no changes made.")
    height = 96 if walking else 16
    if len(pixels) != 16 * height:
        raise ValueError("Sprite dimensions do not match the chosen type.")
    changes = {constants: (c, cn), table: (t, tn), graphics: (g, gn),
               png: (None, sprite_png(16, height, pixels))}
    if en != e:
        changes[engine] = (e, en)
    if profile == "gbc":
        path, raw, entries, end = gbc_sprite_palette_table(root, len(rows))
        if palette not in gbc_overworld_choices(root):
            raise ValueError("Choose a supported GBC sprite palette.")
        line = f"\t; 0x{len(names):02x}: {symbol}\n\tdb {palette}\n\n".encode()
        changes[path] = (raw, raw[:end] + line + raw[end:])
    return png, symbol, changes


def delete_overworld_sprite(root, png):
    profile = detect_profile(root)
    if profile not in ("vanilla", "gbc") or png.parent != root / "gfx/sprites":
        raise ValueError("Only custom vanilla or GBC overworld sprites can be deleted.")
    name = png.stem
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", name):
        raise ValueError("Unrecognised sprite name.")
    symbol = ("SPRITE_" + name.upper()).encode()
    label = ("Studio" + "".join(part.capitalize() for part in name.split("_")) + "Sprite").encode()
    constants = root / "constants/sprite_constants.asm"
    table = root / "data/sprites/sprites.asm"
    graphics = root / "gfx/sprites.asm"
    binary = png.with_suffix(".2bpp")
    for path in (constants, table, graphics, png, binary):
        if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
            raise ValueError("Unsafe source path: " + str(path))
    c, t, g = (path.read_bytes() for path in (constants, table, graphics))
    rows = list(re.finditer(rb"(?m)^[ \t]*overworld_sprite[ \t]+(\w+),[ \t]*(4|12)[ \t]*;[ \t]*(SPRITE_\w+)[ \t]*\r?\n", t))
    names = list(re.finditer(rb"(?m)^[ \t]*const[ \t]+(SPRITE_\w+)\b[^\r\n]*\r?\n", c))
    if not names or names[0][1] != b"SPRITE_NONE" or [r[3] for r in rows] != [n[1] for n in names[1:]]:
        raise ValueError("Sprite constants and pointer table do not match.")
    match = [r for r in rows if r[1] == label and r[3] == symbol]
    section = list(re.finditer(rb'(?m)^SECTION "Studio NPC ' + re.escape(name.encode()) +
        rb'", ROMX[ \t]*\r?\n\r?\n' + re.escape(label) +
        rb'::[ \t]+INCBIN "gfx/sprites/' + re.escape(name.encode()) + rb'\.2bpp"[ \t]*\r?\n', g))
    if len(match) != 1 or len(section) != 1:
        raise ValueError("Only sprites created by Studio can be deleted; original graphics are protected.")
    row = match[0]
    index = rows.index(row) + 1
    const = names[index]
    def remove(raw, m, replacement=b""):
        return raw[:m.start()] + replacement + raw[m.end():]
    # Check every assembly file for references, excluding only the three registration records.
    references = []
    token = re.compile(rb"\b(?:" + re.escape(symbol) + rb"|" + re.escape(label) + rb")\b|gfx/sprites/" + re.escape(name.encode()) + rb"\.(?:png|2bpp)\b")
    for path in root.rglob("*.asm"):
        if not path.is_file() or path.is_symlink():
            continue
        raw = path.read_bytes()
        if path == constants:
            raw = remove(raw, const)
        elif path == table:
            raw = remove(raw, row)
        elif path == graphics:
            raw = remove(raw, section[0])
        for line in raw.splitlines():
            if token.search(line.split(b";", 1)[0]):
                references.append(str(path.relative_to(root)))
                break
    if references:
        raise ValueError("Sprite is still referenced. Remove or replace it in:\n" + "\n".join(references[:15]))
    if index == len(rows):
        cn, tn = remove(c, const), remove(t, row)
    else:
        # Preserve every later ID. A reserved entry points at an existing same-size sheet.
        reserved = f"SPRITE_UNUSED_STUDIO_{index:02X}".encode()
        if any(n[1] == reserved for n in names):
            raise ValueError("Reserved sprite ID already exists.")
        fallback = next((r[1] for r in rows if r[2] == row[2] and r[1] != label
                         and not r[1].startswith(b"Studio")), None)
        if fallback is None:
            raise ValueError("No safe fallback for this reserved sprite ID.")
        cn = remove(c, const, b"\tconst " + reserved + f" ; ${index:02x}\n".encode())
        tn = remove(t, row, b"\toverworld_sprite " + fallback + b", " + row[2] + b" ; " + reserved + b"\n")
    changes = {constants: (c, cn), table: (t, tn), graphics: (g, remove(g, section[0])),
               png: (png.read_bytes(), None)}
    if binary.exists():
        changes[binary] = (binary.read_bytes(), None)
    if profile == "gbc":
        path, raw, entries, end = gbc_sprite_palette_table(root, len(rows))
        entry = entries[index - 1]
        # Studio registration includes a unique preceding ID comment.
        prefix = re.search(rb"(?m)^[ \t]*; 0x[0-9a-fA-F]+: " + re.escape(symbol) + rb"[ \t]*\r?\n$", raw[:entry.start()])
        if prefix is None or prefix.end() != entry.start():
            raise ValueError("Could not verify the custom palette registration.")
        if index == len(rows):
            updated = raw[:prefix.start()] + raw[entry.end():]
        else:
            updated = raw[:prefix.start()] + f"\t; 0x{index:02x}: ".encode() + reserved + b"\n\tdb SPR_PAL_BROWN\n" + raw[entry.end():]
        changes[path] = (raw, updated)
    return symbol.decode(), changes


class OutdoorSpriteSets:
    def __init__(self, root):
        self.root = root
        self.path = root / "data/maps/sprite_sets.asm"
        self.raw = self.path.read_bytes()
        self.maps, self.splits, self.sets = {}, {}, {}
        section = current = None
        for match in re.finditer(rb"[^\r\n]+", self.raw):
            line = match[0].decode()
            code, _, comment = line.partition(";")
            code, comment = code.strip(), comment.strip()
            if re.fullmatch(r"\w+::?", code):
                section = code.rstrip(":")
            elif section == "SpriteSets" and not code and re.fullmatch(r"SPRITESET_\w+", comment):
                current = comment
                self.sets[current] = []
            elif code.startswith("db "):
                vals = [v.strip() for v in code[3:].split(",")]
                if section == "MapSpriteSets":
                    self.maps[comment] = vals[0]
                elif section == "SplitMapSpriteSets":
                    self.splits[comment] = tuple(vals)
                elif section == "SpriteSets" and current:
                    token = re.search(rb"\bSPRITE_\w+\b", match[0])
                    if len(vals) != 1 or token is None:
                        raise ValueError("Unsupported sprite set row.")
                    self.sets[current].append((vals[0], match.start()+token.start(), match.start()+token.end()))
        graphics = (root / "gfx/sprites.asm").read_text()
        labels = dict(re.findall(r'(?m)^(\w+)::?\s+INCBIN\s+"(gfx/sprites/[^"]+)\.2bpp"', graphics))
        self.sprites = {}
        for label, count, symbol in re.findall(r"(?m)^\s*overworld_sprite\s+(\w+),\s*(4|12)\s*;\s*(SPRITE_\w+)", (root / "data/sprites/sprites.asm").read_text()):
            self.sprites[symbol] = (int(count), root / (labels[label]+".png") if label in labels else None)
        if not self.maps or not self.sets or any(len(rows)!=11 for rows in self.sets.values()):
            raise ValueError("Unsupported outdoor sprite set layout.")
        for key, rows in self.sets.items():
            if any(self.sprites.get(row[0], (0,))[0] != (12 if i<9 else 4) for i,row in enumerate(rows)):
                raise ValueError("Unexpected sprite slot type in " + key)

    def map_sets(self, name):
        key = self.maps[name]
        return self.splits[key][2:] if key in self.splits else (key,)

    def affected(self, key):
        return [name for name in self.maps if key in self.map_sets(name)]

    def replace(self, key, slot, symbol):
        rows = self.sets[key]
        old, start, end = rows[slot]
        if old == symbol:
            return
        if self.sprites.get(symbol,(0,))[0] != (12 if slot<9 else 4) or symbol.startswith("SPRITE_UNUSED") or symbol == "SPRITE_RED":
            raise ValueError("Replacement must match the slot type.")
        if symbol in [r[0] for r in rows]:
            raise ValueError("This sprite is already in the set.")
        headers = {}
        for path in (self.root / "data/maps/headers").glob("*.asm"):
            m = re.search(r"(?m)^\s*map_header\s+\w+\s*,\s*(\w+)", path.read_text())
            if m:
                headers[m[1]] = path.stem
        blocked = []
        for name in self.affected(key):
            if name.startswith("UNUSED_MAP_"):
                continue
            stem = headers.get(name)
            if not stem:
                raise ValueError("Cannot verify map header for " + name)
            path = self.root / "data/maps/objects" / (stem+".asm")
            if not path.is_file():
                raise ValueError("Cannot verify objects for " + name)
            script = self.root / "scripts" / (stem+".asm")
            sources = [path] + ([script] if script.is_file() else [])
            if any(re.search(r"\b"+re.escape(old)+r"\b", line.split(";")[0])
                   for source in sources for line in source.read_text().splitlines()):
                blocked.append(name)
        if blocked:
            raise ValueError(old + " is still used by: " + ", ".join(blocked))
        if self.path.is_symlink() or not self.path.resolve().is_relative_to(self.root.resolve()):
            raise ValueError("Unsafe sprite set path.")
        write_resize({self.path: (self.raw, self.raw[:start]+symbol.encode()+self.raw[end:])})


def lh_rgb(code):
    if not code.startswith("RGB "):
        return None
    try:
        values = tuple(int(v.strip(), 10) for v in code[4:].split(","))
    except ValueError:
        return None
    return values if len(values) == 12 and all(0 <= v <= 31 for v in values) else None


def lh_presets(root):
    path = root / "macros/pokemon_palettes.asm"
    result = {}
    if not path.is_file():
        return result
    macro = name = None
    for line in path.read_text().splitlines():
        code = line.split(";", 1)[0].strip()
        if code.startswith("MACRO "):
            macro = code.split()[1]
            name = None
        elif code == "ENDM":
            macro = name = None
        elif macro in ("vanilla_palette", "vanilla_shiny_palette"):
            match = re.fullmatch(r"(?:IF|ELIF)\s+\\1\s*==\s*(PAL_\w+)", code)
            if match:
                name = match[1]
            elif name and lh_rgb(code):
                result[(macro, name)] = lh_rgb(code)
                name = None
    return result


def lh_picture_index(root):
    """Read the actual picture labels and paths from the ROM source."""
    path = root / "gfx/pics.asm"
    if not path.is_file():
        return {}
    result = {}
    aliases = []
    for line in path.read_text().splitlines():
        code, _, comment = line.partition(";")
        code = code.strip()
        empty_label = re.fullmatch(r"(\w+)::?", code)
        if empty_label:
            aliases.append(empty_label[1])
            continue
        match = re.fullmatch(r'(\w+)::?\s+INCBIN\s+"([^"]+\.pic)"', code, re.I)
        if match and not re.search(r"\bunused\b", comment, re.I):
            for label in aliases + [match[1]]:
                result[label] = root / Path(match[2]).with_suffix(".png")
        if code:
            aliases.clear()
    return result


def lh_dex_pictures(root, pictures):
    """Map both frames through the base-stat picture pointers to a Dex ID."""
    result = {}
    table = root / "data/pokemon/base_stats.asm"
    constants = root / "constants/pokedex_constants.asm"
    if not table.is_file() or not constants.is_file():
        return result
    dex = {}
    for match in re.finditer(r"(?m)^\s*const\s+(DEX_\w+)\s*;\s*(\d+)\b", constants.read_text()):
        dex[match[1]] = int(match[2])
    for match in re.finditer(r'(?m)^\s*INCLUDE\s+"([^"]+)"', table.read_text()):
        path = root / match[1]
        if not path.is_file():
            continue
        code = "\n".join(line.split(";", 1)[0] for line in path.read_text().splitlines())
        number = re.search(r"(?m)^\s*db\s+(DEX_\w+)\b", code)
        if not number or number[1] not in dex:
            continue
        for pair in re.finditer(r"(?m)^\s*dw\s+(\w+)\s*,\s*(\w+)\s*$", code):
            if pair[1] in pictures and pair[2] in pictures:
                for label in pair.groups():
                    result.setdefault(pictures[label], set()).add(dex[number[1]])
    return {path: next(iter(ids)) for path, ids in result.items() if len(ids) == 1}


def lh_trainer_pictures(root, pictures):
    constants = root / "constants/trainer_constants.asm"
    table = root / "data/trainers/pic_pointers_money.asm"
    if not constants.is_file() or not table.is_file():
        return {}
    classes = [(int(m[2], 16), m[1]) for m in re.finditer(
        r"(?m)^\s*trainer_const\s+(\w+)\s*;\s*\$([0-9A-Fa-f]+)\b", constants.read_text())]
    if not classes or [i for i, _ in classes] != list(range(len(classes))):
        return {}
    pointers = re.findall(r"(?m)^\s*pic_money\s+(\w+)\s*,", table.read_text())
    if len(pointers) != len(classes) - 1:
        return {}
    result = {}
    for (index, name), label in zip(classes[1:], pointers):
        if label in pictures:
            result.setdefault(pictures[label], []).append((index, name))
    return result


def lh_indexed_palette_rows(raw, presets):
    # RGBDS emits entries in physical source order. Comments do not set IDs.
    rows = []
    offset = 0
    for line in raw.splitlines(keepends=True):
        body, _, comment = line.partition(b";")
        code = body.strip()
        if code:
            tokens = code.decode("ascii").split()
            colors = lh_rgb(code.decode("ascii")) or presets.get(tuple(tokens))
            if colors is not None:
                start = offset + len(body) - len(body.lstrip())
                rows.append(((start, start + len(code)), colors,
                             comment.decode("ascii", errors="replace").strip()))
            elif tokens[0] in ("RGB", "vanilla_palette", "vanilla_shiny_palette"):
                raise ValueError("Unsupported palette row: " + code.decode("ascii"))
        offset += len(line)
    if len(rows) != 256:
        raise ValueError(f"Expected 256 palette entries, found {len(rows)}")
    return rows


def lh_dex_palette_row(raw, index, presets):
    try:
        rows = lh_indexed_palette_rows(raw, presets)
    except (ValueError, UnicodeError):
        return None
    if not 0 <= index < len(rows):
        return None
    span, colors, _ = rows[index]
    return span, colors


def lh_palette_names(root, trainer=False):
    path = root / "constants" / ("trainer_constants.asm" if trainer else "pokedex_constants.asm")
    if not path.is_file():
        return {}
    pattern = (r"(?m)^\s*trainer_const\s+(\w+)\s*;\s*\$([0-9a-fA-F]+)\b" if trainer
               else r"(?m)^\s*const\s+DEX_(\w+)\s*;\s*(\d+)\b")
    names = {int(m[2], 16 if trainer else 10): m[1]
             for m in re.finditer(pattern, path.read_text())}
    return names


def lh_overworld_data(root, sprite):
    source = root / "color/sprites.asm"
    table = root / "data/sprites/sprites.asm"
    graphics = root / "gfx/sprites.asm"
    palette = root / "color/data/spritepalettes.asm"
    if not all(p.is_file() for p in (source, table, graphics, palette)):
        return {}, {}, {}
    raw = source.read_bytes()
    symbols = {m[1].decode(): int(m[2]) for m in re.finditer(
        rb"(?m)^\s*DEF\s+((?:SPR|ATK)_PAL_\w+)\s+EQU\s+(\d+)\b", raw)}
    start = re.search(rb"(?m)^SpritePaletteAssignments::?", raw)
    end = re.search(rb"(?m)^\s*assert_table_length\s+NUM_SPRITES\b", raw[start.end():]) if start else None
    if not end:
        return {}, {}, {}
    rows = list(re.finditer(rb"(?m)^[ \t]*db[ \t]+((?:SPR|ATK)_PAL_\w+)\b",
                           raw[start.end():start.end()+end.start()]))
    pointers = re.findall(r"(?m)^\s*overworld_sprite\s+(\w+)\s*,\s*\d+\s*;\s*(SPRITE_\w+)", table.read_text())
    relative = sprite.relative_to(root).with_suffix(".2bpp").as_posix()
    labels = set(re.findall(r'(?m)^(\w+)::?\s+INCBIN\s+"'+re.escape(relative)+r'"', graphics.read_text()))
    assignments = {}
    if len(rows) == len(pointers):
        for i, (label, name) in enumerate(pointers):
            if label in labels and rows[i][1].decode() in symbols:
                a,b = rows[i].span(1)
                assignments[name] = (source, raw, (start.end()+a,start.end()+b), rows[i][1].decode())
    # The player bypasses the NPC assignment table in ColorOverworldSprite.
    player = {"RedSprite", "RedBikeSprite", "RedSkateboardSprite"} & labels
    female = {"GreenSprite", "GreenBikeSprite", "GreenSkateboardSprite"} & labels
    if player or female:
        assignments = {"Player (gender)": (None, None, None, "SPR_PAL_BLUE" if female else "SPR_PAL_ORANGE")}
    data = palette.read_bytes()
    entries = {}
    for context, label in (("Normal", "SpritePalettes"), ("Cavern / Night", "SpritePalettesNight"),
                           ("Pokémon Center", "SpritePalettesPokecenter")):
        head = re.search(rb"(?m)^"+label.encode()+rb"::?[^\r\n]*\r?\n", data)
        if not head:
            continue
        tail = re.search(rb"(?m)^\w+::?", data[head.end():])
        body = data[head.end():head.end()+tail.start()] if tail else data[head.end():]
        rgb = list(re.finditer(rb"(?m)^[ \t]*RGB[ \t]+(\d+)[ \t]*,[ \t]*(\d+)[ \t]*,[ \t]*(\d+)[ \t]*(?=;|\r?$)", body))
        if len(rgb) != 32:
            continue
        for slot in range(8):
            group = rgb[slot*4:slot*4+4]
            values = tuple(int(v) for row in group for v in row.groups())
            if all(0 <= v <= 31 for v in values):
                entries[(context,slot)] = (palette,data,(head.end()+group[0].start(),head.end()+group[-1].end()),values)
    return assignments, symbols, entries


def lh_overworld_changes(assignments, edits, entries, colors):
    changes = {}
    for name, value in edits.items():
        path, raw, (a,b), old = assignments[name] if assignments[name][0] is not None else (None,None,(0,0),value)
        if path and old != value:
            changes.setdefault(path,(raw,[]))[1].append((a,b,value.encode()))
    for key, rgb in colors.items():
        path, raw, (a,b), old = entries[key]
        if rgb != old:
            # Keep the original four RGB lines, indentation, and comments.
            segment = raw[a:b]
            values = iter(rgb)
            segment = re.sub(rb"(?m)(^[ \t]*RGB[ \t]+)\d+[ \t]*,[ \t]*\d+[ \t]*,[ \t]*\d+",
                             lambda m: m[1]+(",".join(f"{next(values):02d}" for _ in range(3))).encode(), segment)
            changes.setdefault(path,(raw,[]))[1].append((a,b,segment))
    result = {}
    for path,(raw,spans) in changes.items():
        updated = raw
        for a,b,value in sorted(spans,reverse=True):
            updated = updated[:a]+value+updated[b:]
        result[path] = (raw,updated)
    return result


def lh_palette_entries(root, sprite, dex_pictures=None, trainer_pictures=None):
    parts = sprite.relative_to(root).parts
    stem = re.sub(r"[^a-z0-9]", "", sprite.stem.lower())
    targets = []
    if len(parts) == 4 and parts[:2] == ("gfx", "pokemon") and stem in ("front", "back"):
        if dex_pictures is None:
            dex_pictures = lh_dex_pictures(root, lh_picture_index(root))
        species = dex_pictures.get(sprite)
        if species is None:
            return {}
        targets = [("Normal", "data/pokemon/normal_palettes.asm", species),
                   ("Shiny", "data/pokemon/shiny_palettes.asm", species)]
    elif parts[:2] == ("gfx", "gstrainers"):
        if stem in ("red", "redb", "kris", "krisback"):
            targets = [("Player", "data/sgb/sgb_palettes.asm",
                        "PAL_HERO" if stem.startswith("red") else "PAL_HERO_FEMALE")]
        else:
            if trainer_pictures is None:
                trainer_pictures = lh_trainer_pictures(root, lh_picture_index(root))
            targets = [(f"{name} ({index})", "data/trainers/palettes.asm", index)
                       for index, name in trainer_pictures.get(sprite, [])]
            targets.sort(key=lambda item: item[0].startswith("UNUSED_"))
    presets = lh_presets(root)
    entries = {}
    for mode, relative, key in targets:
        path = root / relative
        if not path.is_file():
            continue
        raw = path.read_bytes()
        if isinstance(key, int):
            row = lh_dex_palette_row(raw, key, presets)
            if row:
                entries[mode] = (path, raw, row[0], row[1])
            continue
        matches = []
        for match in re.finditer(rb"(?m)^([ \t]*)([^;\r\n]+?)([ \t]*);([^\r\n]*)", raw):
            comment = match[4].decode("ascii", errors="replace").strip()
            if mode == "Player":
                valid = comment.split()[:1] == [key]
            else:
                label = re.match(r"\d+\s+(\w+)", comment)
                valid = bool(label and re.sub(r"[^a-z0-9]", "", label[1].lower()) == key)
            if not valid:
                continue
            code = match[2].decode("ascii").strip()
            colors = lh_rgb(code)
            if colors is None:
                tokens = code.split()
                if len(tokens) == 2:
                    colors = presets.get(tuple(tokens))
            if colors is not None:
                matches.append((path, raw, match.span(2), colors))
        if len(matches) == 1:
            entries[mode] = matches[0]
    return entries


def lh_palette_changes(entries, edits):
    pending = {}
    for mode, colors in edits.items():
        path, raw, (start, end), original = entries[mode]
        if colors == original:
            continue
        code = "RGB " + ", ".join(",".join(f"{v:02d}" for v in colors[i:i+3])
                                  for i in range(0, 12, 3))
        pending.setdefault(path, (raw, []))[1].append((start, end, code.encode("ascii")))
    changes = {}
    for path, (raw, replacements) in pending.items():
        updated = raw
        for start, end, code in sorted(replacements, reverse=True):
            updated = updated[:start] + code + updated[end:]
        changes[path] = (raw, updated)
    return changes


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
        self.lh_pictures = lh_picture_index(root) if self.profile == "attributes" else {}
        self.lh_dex = lh_dex_pictures(root, self.lh_pictures) if self.profile == "attributes" else {}
        self.lh_trainers = lh_trainer_pictures(root, self.lh_pictures) if self.profile == "attributes" else {}
        self.lh_graphics = tk.StringVar(value="Active GBC / Space World")
        self.ow_assign = {}
        self.ow_edits = {}
        self.ow_entries = {}
        self.ow_colors = {}
        self.ow_symbols = {}
        self.ow_context = tk.StringVar(value="Normal")
        self.lh_entries = {}
        self.lh_edits = {}
        self.lh_mode = tk.StringVar()
        self.lh_presets = lh_presets(root) if self.profile == "attributes" else {}
        self.battle_choices = gbc_palette_choices(root) if self.profile == "gbc" else pokemon_palette_choices(root)
        self.overworld_choices = gbc_overworld_choices(root) if self.profile == "gbc" else {}
        self.assignment_choices = self.battle_choices
        self.palette = tk.StringVar(value="DMG grayscale")
        self.palettes = {"DMG grayscale": DMG, "DMG green": DMG_GREEN}
        for i, (name, colors) in enumerate(sgb_palette_entries(root) if self.profile in ("vanilla", "yellow") else []):
            self.palettes[f"SGB {i:02X} | {name or 'Palette'}"] = colors
        self.palettes.update(self.assignment_choices)
        self.palettes.update(self.overworld_choices)
        settings_menu(w)
        w.title("Lost Horizons | Sprite Editor v0.0.29")
        w.geometry("1100x760")
        w.minsize(700, 480)
        bar = ttk.Frame(w, padding=8)
        bar.pack(fill="x")
        for label, action in (
            ("Editors", self.close), ("Save all", self.save),
            ("Undo", lambda: self.history(False)), ("Redo", lambda: self.history(True)),
            ("Import PNG", self.import_png), ("Export PNG", self.export_png), ("In-Context Preview", self.in_context_preview),
            ("Clean backups…", lambda: App.clean_backups(self)), ("Sprite Sets", self.sprite_sets)
        ):
            ttk.Button(bar, text=label, command=action, state="disabled" if (self.profile == "attributes" and label == "Sprite Sets") else "normal").pack(side="left", padx=3)
        tools = ttk.Frame(w, padding=(8, 0))
        tools.pack(fill="x")
        for label, action in (
            ("Flip H", lambda: self.flip(True)), ("Flip V", lambda: self.flip(False)),
            ("Copy", self.copy_sprite), ("Paste", self.paste_sprite),
            ("Clear", self.clear_sprite), ("Walking preview", self.walk_preview),
            ("Front / Back", self.pair_preview), ("New Sprite", self.create_sprite), ("Delete Sprite", self.delete_sprite),
        ):
            ttk.Button(tools, text=label, command=action, state="disabled" if self.profile not in ("vanilla", "gbc") and label in ("New Sprite", "Delete Sprite") else "normal").pack(side="left", padx=3)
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
        if self.profile == "gbc":
            gen2 = gbc_gen2(root)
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
        ttk.Label(assign_row, text="In-game palette").pack(side="left")
        self.assignment_box = ttk.Combobox(assign_row, textvariable=self.assigned,
                                            values=list(self.assignment_choices), state="disabled", width=24)
        self.assignment_box.pack(side="left", padx=5)
        self.assignment_box.bind("<<ComboboxSelected>>", self.assignment_changed)
        ttk.Label(center, textvariable=self.assignment_status).pack(anchor="w")
        if self.profile in ("gbc", "attributes"):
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
        else:
            ttk.Label(center, text="Existing palette assignments only; RGB colours are not edited.").pack(anchor="w", pady=5)
        viewport = ttk.Frame(center)
        viewport.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(viewport, bg=BG, highlightthickness=0)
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

    def sprite_sets(self):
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
        if self.path is None:
            return
        try:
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
        if not self.allow():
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
            png, symbol, changes = new_overworld_sprite(self.root, name, walking, pixels, palette)
            warning = "This registers the sprite in the disassembly. Rebuild and test the ROM before using it."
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
        pictures = (other, current) if opposite == "Pokémon front" else (current, other)
        for i, (name, picture) in enumerate(zip(("Front", "Back"), pictures)):
            panel = ttk.Frame(win, padding=12)
            panel.grid(row=0, column=i, sticky="n")
            ttk.Label(panel, text=name).pack()
            label = ttk.Label(panel)
            label.image = self.preview_image(*picture, colors)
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
            paths = [p for p in paths if active_sprite_graphics(self.root, p)]
        self.visible = filter_sprites(self.root, paths, self.category.get(), self.search.get())
        self.sprite_count.set(f"{len(self.visible)} of {len(self.paths)} sprites")
        self.listbox.delete(0, "end")
        for i, p in enumerate(self.visible):
            label = str(p.relative_to(self.root))
            if self.profile == "gbc" and not active_sprite_graphics(self.root, p):
                label += " [inactive]"
            self.listbox.insert("end", label)
            if p == self.path:
                self.listbox.selection_set(i)

    def select(self, event=None):
        selection = self.listbox.curselection()
        if not selection:
            return
        path = self.visible[selection[0]]
        if path == self.path:
            return
        if not self.allow():
            self.filter()
            return
        try:
            raw = path.read_bytes()
            width, height, pixels = read_sprite(raw)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Open sprite", str(exc), parent=self.w)
            self.filter()
            return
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

    def load_assignment(self):
        if self.profile == "attributes":
            self.ow_assign, self.ow_symbols, self.ow_entries = {}, {}, {}
            self.ow_edits, self.ow_colors = {}, {}
            self.ow_context_box.configure(state="disabled")
            if sprite_category(self.root, self.path) == "Overworld":
                self.ow_assign, self.ow_symbols, self.ow_entries = lh_overworld_data(self.root, self.path)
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
            self.lh_entries = (lh_palette_entries(self.root, self.path, self.lh_dex, self.lh_trainers)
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
                self.assignment = gbc_overworld_entry(self.root, self.path)
        elif category == "Trainers":
            self.assignment = trainer_palette_entry(self.root)
        if self.profile == "gbc" and not active_sprite_graphics(self.root, self.path):
            self.assignment = None
        self.assignment_box.configure(values=list(self.assignment_choices))
        self.assigned.set("")
        self.palette.set("DMG grayscale")
        self.assignment_box.configure(state="disabled")
        self.assignment_status.set("No supported in-game palette entry for this sprite.")
        if self.profile == "gbc" and not active_sprite_graphics(self.root, self.path):
            self.assignment_status.set("Inactive graphics: pixel edits only. Select active artwork to change its in-game palette.")
        if self.assignment:
            _, _, _, original, species = self.assignment
            if original in self.assignment_choices:
                self.assigned.set(original)
                self.palette.set(original)
                self.assignment_box.configure(state="readonly")
                if category == "Trainers" and self.profile in ("vanilla", "yellow"):
                    self.assignment_status.set(f"{original}: shared by battle trainers, not individual sprites.")
                else:
                    self.assignment_status.set(f"{species}: saved assignment {original}." + (" (example colour; varies by NPC)" if original == "SPR_PAL_RANDOM" else ""))
        elif self.profile == "yellow" and (fixed := yellow_fixed_sprite_palette(self.root, self.path)):
            name, status = fixed
            if name in self.palettes:
                self.assigned.set(name)
                self.palette.set(name)
                self.assignment_status.set(status + " — preview only.")
        elif category == "Overworld" and self.profile in ("vanilla", "yellow"):
            self.assigned.set("Map-dependent")
            if "PAL_ROUTE" in self.palettes:
                self.palette.set("PAL_ROUTE")
            self.assignment_status.set("Shared map colours; choose a preview palette to simulate other areas.")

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
        return bool(self.assignment and self.assigned.get()
                    and self.assigned.get() != self.assignment[3])

    def choose(self, color):
        self.brush.set(color)
        if self.tool.get() in ("Eraser", "Picker"):
            self.tool.set("Pencil")
        self.draw()

    def draw(self):
        colors = self.palettes[self.palette.get()]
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
                    palette_changes = lh_overworld_changes(self.ow_assign,self.ow_edits,self.ow_entries,self.ow_colors)
                else:
                    palette_changes = lh_palette_changes(self.lh_entries, self.lh_edits)
                for path, change in palette_changes.items():
                    if path.is_symlink() or not path.resolve().is_relative_to(self.root.resolve()):
                        raise ValueError("Palette table path changed; reopen the project.")
                    changes[path] = change
            elif self.assignment_dirty():
                if self.profile in ("vanilla", "yellow") and sprite_category(self.root, self.path) == "Trainers":
                    if not messagebox.askyesno("Shared trainer palette",
                            "This changes the shared battle trainer palette for all trainers. Continue?",
                            parent=self.w):
                        return False
                path, change = pokemon_palette_change(self.assignment, self.assigned.get(), self.assignment_choices)
                if path.is_symlink() or not path.resolve().is_relative_to(self.root.resolve()):
                    raise ValueError("Palette table path changed; reopen the project.")
                changes[path] = change
            if changes:
                write_resize(changes)
                if self.path in changes:
                    self.raw, self.saved = changes[self.path][1], bytes(self.pixels)
                self.load_assignment()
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
        if self.profile not in ("gbc", "attributes"):
            return
        if bytes(self.pixels) != self.saved or self.assignment_dirty():
            if not messagebox.askyesno("Save sprite first",
                    "Save the current sprite and palette assignment before opening the Palette Editor?",
                    parent=self.w) or not self.save():
                return
        selected = self.path
        palette = self.assigned.get()
        window = tk.Toplevel(self.w)
        window.transient(self.w)
        editor = PaletteEditor(window, self.root)
        editor.focus_sprite(selected, palette)
        modal_grab(window)
        self.w.wait_window(window)
        if self.profile == "gbc":
            self.battle_choices = gbc_palette_choices(self.root)
            self.overworld_choices = gbc_overworld_choices(self.root)
            self.palettes.update(self.battle_choices)
            self.palettes.update(self.overworld_choices)
        else:
            self.lh_presets = lh_presets(self.root)
        self.preview_box.configure(values=list(self.palettes))
        if self.path:
            self.load_assignment()
            self.draw()

    def in_context_preview(self):
        importlib.reload(in_context_preview)
        root, profile = self.root, self.profile
        entries = sgb_palette_entries(root) if profile in ("vanilla", "yellow") else []
        if profile in ("vanilla", "yellow"):
            stages = (["SGB Auto"] if entries else []) + ["DMG grayscale", "DMG green"]
            stages += [f"SGB palette {i:02X} | {name or 'Palette'}" for i, (name, _) in enumerate(entries)]
        elif profile == "gbc":
            stages = ["Day"] + list(GBC_LIGHTING)
        else:
            stages = ["Day"] + [stage for stage in STAGES if stage != "Day" and
                (root / "color/data" / ("map_palettes_" + stage.lower() + ".asm")).exists()]

        sample = None
        if self.path and sprite_category(root, self.path) == "Overworld":
            sample = (self.path, self.width, self.height, bytes(self.pixels))

        def sprite_palette(path, map_name, entry, stage):
            try:
                if profile in ("vanilla", "yellow"):
                    if stage == "SGB Auto":
                        index, _ = sgb_map_palette(root, entry[3], map_name, entries)
                        return entries[index][1], "Map-dependent SGB preview (approximate)"
                    if stage.startswith("SGB palette "):
                        return entries[int(stage.split()[2], 16)][1], "Single SGB palette preview"
                    return (DMG_GREEN if stage == "DMG green" else DMG), stage
                if profile == "gbc":
                    assignment = gbc_overworld_entry(root, path)
                    symbol = assignment[3] if assignment else None
                    if path == self.path and self.assigned.get() in self.overworld_choices:
                        symbol = self.assigned.get()
                    if not symbol and path.stem == "red":
                        symbol = "SPR_PAL_ORANGE"
                    colors = self.overworld_choices[symbol]
                    return simulated_lighting([colors], stage)[0], symbol
                assignments, symbols, rows = lh_overworld_data(root, path)
                symbol = next(iter(assignments.values()))[3]
                if path == self.path and self.ow_edits:
                    symbol = next(iter(self.ow_edits.values()))
                context = "Pokémon Center" if "pokecenter" in map_name.lower() else (
                    "Cavern / Night" if entry[3] == "cavern" or stage.lower() in ("nite", "night") else "Normal")
                key = (context, symbols[symbol])
                values = self.ow_colors.get(key) if path == self.path else None
                if values is None:
                    values = rows[key][3]
                return [tuple(v * 255 // 31 for v in values[i:i+3]) for i in range(0, 12, 3)], symbol + " | " + context
            except (OSError, ValueError, KeyError, IndexError, StopIteration):
                return DMG, "Sprite palette unavailable; grayscale fallback"

        def context_map(root, name, entry, profile, stage):
            return warp_preview(root, name, entry, profile, stage, context_preview=True)

        in_context_preview.open_preview(
            root, map_catalog, context_map, detect_profile, read_sprite,
            walking_frames, gbc_overworld_choices, parent=self.w,
            stages=stages, sample=sample, sprite_palette=sprite_palette
        )

    def close(self):
        if self.allow():
            self.w.destroy()


def gbc_palette_documents(root):
    sources = [(root / "data/sgb/sgb_palettes.asm", "sgb"),
               (root / "color/data/spritepalettes.asm", "sprite")]
    sources.extend(rgb_sources(root, "gbc"))
    docs, errors = [], []
    for path, kind in sources:
        if not path.is_file():
            continue
        if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
            continue
        try:
            doc = RGBPaletteSource(path, kind)
            # Distinguish repeated palette names, conditional Red/Blue rows
            # and separate sprite tables without changing their source order.
            labels = []
            for i, ids in enumerate(doc.groups):
                offset = doc.spans[ids[0]][0][0]
                prefix = doc.text[:offset]
                section = list(re.finditer(r"(?m)^(\w+)::?", prefix))
                section = section[-1][1] if section else ""
                conditions = []
                for line in prefix.splitlines():
                    code = line.split(";", 1)[0].strip()
                    if code.startswith("IF "):
                        conditions.append(code[3:])
                    elif code == "ELSE" and conditions:
                        conditions[-1] = "not (" + conditions[-1] + ")"
                    elif code == "ENDC" and conditions:
                        conditions.pop()
                name = doc.names[i] or f"Slot {i:02X}"
                labels.append(f"{i:02X} | {section} | {name}" +
                              (" [" + ", ".join(conditions) + "]" if conditions else ""))
            docs.append((doc, labels))
        except (OSError, UnicodeError, ValueError) as exc:
            errors.append(f"{path.name}: {exc}")
    return docs, errors


def gbc_palette_preview_index(root):
    """Index active PNGs by the same assignments used by the sprite editor."""
    battle, overworld = {}, {}
    for path in sprite_paths(root):
        if not active_sprite_graphics(root, path):
            continue
        category = sprite_category(root, path)
        if category in ("Pokémon front", "Pokémon back", "Trainers"):
            entry = gbc_battle_entry(root, path)
            if entry:
                battle.setdefault(entry[3], []).append(path)
            elif category == "Trainers":
                if gbc_gen2(root) is False:
                    table = (root / "data/pokemon/palettes.asm").read_text()
                    match = re.search(r"(?ms)^IF GEN_2_GRAPHICS[^\n]*\n.*?^ELSE[^\n]*\n(.*?)^ENDC", table)
                    if match:
                        first = re.search(r"(?m)^\s*db\s+(PAL_\w+)", match[1])
                        if first:
                            battle.setdefault(first[1], []).append(path)
                elif path.stem.lower() == "juggler":
                    table = (root / "data/pokemon/palettes.asm").read_text()
                    match = re.search(r"(?ms)^TrainerPalettes:[^\n]*\n(.*?)^ELSE", table)
                    if match:
                        rows = re.findall(r"(?m)^\s*db\s+(PAL_\w+)", match[1])
                        if len(rows) == len(TRAINER_ORDER.split()):
                            for slot in ("JUGGLER", "JUGGLER2"):
                                battle.setdefault(rows[TRAINER_ORDER.split().index(slot)], []).append(path)
        elif category == "Overworld":
            entry = gbc_overworld_entry(root, path)
            if entry:
                name = entry[3]
                if name == "SPR_PAL_RANDOM":
                    for slot in ("ORANGE", "BLUE", "GREEN", "BROWN"):
                        overworld.setdefault("SPR_PAL_"+slot, []).append(path)
                else:
                    overworld.setdefault(name, []).append(path)
    return battle, overworld


def gbc_preview_candidates(doc, group, indexes):
    battle, overworld = indexes
    name = doc.names[group]
    if doc.path.name == "sgb_palettes.asm":
        return battle.get(name, [])
    if doc.path.name == "spritepalettes.asm":
        offset = doc.spans[doc.groups[group][0]][0][0]
        sections = list(re.finditer(r"(?m)^(\w+)::?", doc.text[:offset]))
        section = sections[-1][1] if sections else ""
        if section not in ("SpritePalettes", "SpritePalettesNite", "SpritePalettesNight", "SpritePalettesPokecenter"):
            return []
        slot = name.removeprefix("PAL_OW_")
        if slot == "RED":
            slot = "ORANGE"
        # The Pokecenter healing machine replaces the purple slot; its
        # unlabeled row is not treated as a normal NPC palette.
        return overworld.get("SPR_PAL_"+slot, [])
    return []


class LHPortraitPaletteSource:
    """A row may be a literal RGB palette or a shared preset invocation."""
    def __init__(self, path, presets, sgb=False, names=None):
        self.path = path
        self.raw = path.read_bytes()
        self.groups, self.colors, self.names, self.rows = [], [], [], []
        names = names or {}
        if not sgb:
            for index, (span, rgb, comment) in enumerate(lh_indexed_palette_rows(self.raw, presets)):
                label = re.match(r"(\d+)\s+(\w+)", comment)
                # Prefer the actual constant. A stale comment must never
                # change which species receives an edited palette.
                name = names.get(index)
                if name is None:
                    name = label[2] if label and int(label[1]) == index else f"Entry {index:03d}"
                self.add_row(span, rgb, name)
        else:
            for match in re.finditer(rb"(?m)^([ \t]*)([^;\r\n]+?)([ \t]*);([^\r\n]*)", self.raw):
                code = match[2].decode("ascii").strip()
                comment = match[4].decode("ascii", errors="replace").strip()
                name = re.match(r"(PAL_\w+)\b", comment)
                rgb = lh_rgb(code) or presets.get(tuple(code.split()))
                if name and rgb is not None:
                    self.add_row(match.span(2), rgb, name[1])
        if not self.groups:
            raise ValueError("Expected a complete palette table")
        self.original = self.colors[:]

    def add_row(self, span, rgb, name):
        self.names.append(name)
        self.rows.append(span)
        start = len(self.colors)
        self.groups.append(list(range(start, start+4)))
        self.colors.extend(tuple(rgb[i:i+3]) for i in range(0,12,3))

    def replacement(self):
        raw = self.raw
        for ids,(a,b) in reversed(list(zip(self.groups,self.rows))):
            if all(self.colors[i]==self.original[i] for i in ids):
                continue
            code = "RGB " + ", ".join(",".join(f"{v:02d}" for v in self.colors[i]) for i in ids)
            raw = raw[:a]+code.encode("ascii")+raw[b:]
        return raw


def lh_palette_documents(root):
    docs, errors = [], []
    presets = lh_presets(root)
    for relative, title in (
        ("data/pokemon/normal_palettes.asm", "Normal"),
        ("data/pokemon/shiny_palettes.asm", "Shiny"),
        ("data/trainers/palettes.asm", "Trainer"),
        ("data/sgb/sgb_palettes.asm", "System / player"),
    ):
        path = root / relative
        if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
            continue
        try:
            doc = LHPortraitPaletteSource(path, presets, title=="System / player",
                                           lh_palette_names(root, title=="Trainer") if title!="System / player" else None)
            labels = [f"{i:03d} | {title} | {name}" for i,name in enumerate(doc.names)]
            docs.append((doc, labels))
        except (OSError, UnicodeError, ValueError) as exc:
            errors.append(f"{relative}: {exc}")
    # Reuse the numeric parser for overworld palettes only; map bank palettes
    # have a different layout and remain in the map editor.
    path = root / "color/data/spritepalettes.asm"
    if path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(root.resolve()):
        try:
            doc = RGBPaletteSource(path, "sprite")
            labels = []
            for i,ids in enumerate(doc.groups):
                offset = doc.spans[ids[0]][0][0]
                sections = list(re.finditer(r"(?m)^(\w+)::?", doc.text[:offset]))
                section = sections[-1][1] if sections else ""
                labels.append(f"{i:02X} | {section} | {doc.names[i] or 'Slot '+str(i)}")
            docs.append((doc, labels))
        except (OSError, UnicodeError, ValueError) as exc:
            errors.append(f"{path.name}: {exc}")
    return docs, errors


def lh_palette_preview_index(root):
    pictures = lh_picture_index(root)
    dex, trainers, players, overworld = {}, {}, {}, {}
    available = set(sprite_paths(root))
    for path, index in lh_dex_pictures(root,pictures).items():
        if path in available:
            dex.setdefault(index, []).append(path)
    for path, rows in lh_trainer_pictures(root,pictures).items():
        if path in available:
            for index,_ in rows:
                trainers.setdefault(index, []).append(path)
    for path in sorted(available):
        if path.relative_to(root).parts[:2]==("gfx","gstrainers"):
            stem = re.sub(r"[^a-z0-9]", "", path.stem.lower())
            if stem in ("red","redb","kris","krisback"):
                key = "PAL_HERO" if stem.startswith("red") else "PAL_HERO_FEMALE"
                players.setdefault(key, []).append(path)
        if sprite_category(root,path)=="Overworld":
            assignments,_,_ = lh_overworld_data(root,path)
            for _,_,_,name in assignments.values():
                slots = ("SPR_PAL_ORANGE","SPR_PAL_BLUE","SPR_PAL_GREEN","SPR_PAL_BROWN") if name=="SPR_PAL_RANDOM" else (name,)
                for slot in slots:
                    if path not in overworld.setdefault(slot,[]):
                        overworld[slot].append(path)
    return dex,trainers,players,overworld


def lh_preview_candidates(doc,group,indexes):
    dex,trainers,players,overworld = indexes
    name = doc.path.name
    if name in ("normal_palettes.asm","shiny_palettes.asm"):
        return sorted(dex.get(group,[]))
    if name=="palettes.asm":
        return sorted(trainers.get(group,[]))
    if name=="sgb_palettes.asm":
        return players.get(doc.names[group],[])
    return gbc_preview_candidates(doc,group,({},overworld))


class PaletteEditor:
    def __init__(self, w, root):
        self.w, self.root = w, root
        self.profile = detect_profile(root)
        self.load_documents = lh_palette_documents if self.profile == "attributes" else gbc_palette_documents
        self.docs, errors = self.load_documents(root)
        self.file = self.group = self.index = 0
        self.undo, self.redo = [], []
        self.clipboard = None
        self.sample = None
        self.manual_sample = None
        self.preview_paths = []
        self.preview_index = None
        self.preview_mode = tk.StringVar(value="All affected sprites")
        self.gallery_samples = {}
        self.gallery_images = []
        self.preview_name = tk.StringVar(value="")
        self.image = None
        settings_menu(w)
        w.title("Lost Horizons | Palette Editor v0.0.29")
        w.geometry("900x650")
        w.minsize(650, 460)
        top = ttk.Frame(w, padding=8)
        top.pack(fill="x")
        for label, action in (("Editors", self.close), ("Save all", self.save),
                              ("Undo", lambda: self.history(False)), ("Redo", lambda: self.history(True)),
                              ("Copy palette", self.copy), ("Paste palette", self.paste),
                              ("Reset palette", self.reset), ("Preview PNG", self.open_preview)):
            ttk.Button(top, text=label, command=action).pack(side="left", padx=2)
        self.status = tk.StringVar()
        self.source = ttk.Combobox(w, state="readonly",
                                   values=[str(doc.path.relative_to(root)) for doc,_ in self.docs])
        self.source.pack(fill="x", padx=12, pady=6)
        self.source.bind("<<ComboboxSelected>>", self.select_file)
        body = ttk.Panedwindow(w, orient="horizontal")
        body.pack(fill="both", expand=True, padx=12, pady=8)
        left, right = ttk.Frame(body), ttk.Frame(body)
        body.add(left, weight=2)
        body.add(right, weight=3)
        self.listbox = tk.Listbox(left, exportselection=False, width=42)
        scroll = ttk.Scrollbar(left, command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.listbox.pack(fill="both", expand=True)
        self.listbox.bind("<<ListboxSelect>>", self.select_group)
        self.swatches = tk.Frame(right)
        self.swatches.pack(fill="x", pady=8)
        self.buttons = []
        for i in range(4):
            button = tk.Button(self.swatches, width=10, height=3, command=lambda i=i: self.select_color(i))
            button.pack(side="left", padx=3)
            self.buttons.append(button)
        controls = ttk.Frame(right)
        controls.pack(fill="x", pady=8)
        self.channels = [tk.StringVar(value="0") for _ in range(3)]
        for label, var in zip("RGB", self.channels):
            ttk.Label(controls, text=label).pack(side="left", padx=4)
            ttk.Spinbox(controls, from_=0, to=31, textvariable=var, width=4).pack(side="left")
        ttk.Button(controls, text="Apply RGB", command=self.apply).pack(side="left", padx=8)
        ttk.Button(controls, text="Colour picker", command=self.pick).pack(side="left")
        preview_controls = ttk.Frame(right)
        preview_controls.pack(fill="x", pady=(4, 2))
        ttk.Label(preview_controls, text="Sprite preview").pack(side="left")
        mode = ttk.Combobox(preview_controls, textvariable=self.preview_mode,
                            values=("All affected sprites", "Single sprite", "Manual PNG"), state="readonly", width=22)
        mode.pack(side="right")
        mode.bind("<<ComboboxSelected>>", lambda _: self.refresh_preview())
        self.preview_choice = ttk.Combobox(right, state="disabled")
        self.preview_choice.pack(fill="x", pady=4)
        self.preview_choice.bind("<<ComboboxSelected>>", self.choose_preview)
        ttk.Label(right, textvariable=self.preview_name, wraplength=420).pack(anchor="w")
        gallery = ttk.Frame(right)
        gallery.pack(fill="both", expand=True)
        self.preview = tk.Canvas(gallery, bg=BG, highlightthickness=0, width=400, height=300)
        scrollbar = ttk.Scrollbar(gallery, orient="vertical", command=self.preview.yview)
        self.preview.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.preview.pack(side="left", fill="both", expand=True)
        self.preview.bind("<Configure>", lambda _: self.draw_preview())
        self.preview.bind("<MouseWheel>", lambda event: self.preview.yview_scroll(-1 if event.delta > 0 else 1, "units"))
        self.preview.bind("<Button-4>", lambda _: self.preview.yview_scroll(-1, "units"))
        self.preview.bind("<Button-5>", lambda _: self.preview.yview_scroll(1, "units"))
        ttk.Label(right, text="All known sprite references to the selected palette; scroll to see more.").pack(anchor="w")
        ttk.Label(w, textvariable=self.status, wraplength=850).pack(fill="x", padx=12, pady=8)
        if errors:
            messagebox.showwarning("Skipped palette sources", "\n".join(errors), parent=w)
        if self.docs:
            self.source.current(0)
            self.select_file()
        else:
            self.status.set("No supported palette sources found.")
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<Control-s>", lambda _: self.save())
        w.bind("<Control-z>", lambda _: self.history(False))
        w.bind("<Control-y>", lambda _: self.history(True))

    def current(self):
        return self.docs[self.file][0] if self.docs else None

    def select_file(self, event=None):
        self.file = self.source.current()
        self.group = self.index = 0
        self.listbox.delete(0, "end")
        for label in self.docs[self.file][1]:
            self.listbox.insert("end", label)
        self.listbox.selection_set(0)
        self.refresh_preview()

    def select_group(self, event=None):
        selected = self.listbox.curselection()
        if selected:
            if self.group != selected[0]:
                self.group, self.index = selected[0], 0
                self.refresh_preview()

    def refresh_preview(self):
        doc=self.current()
        if not doc:
            return
        self.sample=None
        self.preview_paths=[]
        self.gallery_samples={}
        self.preview.yview_moveto(0)
        self.preview_choice.configure(values=(),state="disabled")
        self.preview_choice.set("")
        if self.preview_mode.get()=="Manual PNG":
            self.sample=self.manual_sample
            self.preview_name.set("Manual preview" if self.sample else "Choose Preview PNG to load an image.")
        elif len(doc.groups[self.group])==4:
            if self.preview_index is None:
                self.preview_index=(lh_palette_preview_index if self.profile=="attributes" else gbc_palette_preview_index)(self.root)
            self.preview_paths=(lh_preview_candidates if self.profile=="attributes" else gbc_preview_candidates)(doc,self.group,self.preview_index)
            self.preview_paths = sorted(set(self.preview_paths))
            if self.preview_paths and self.preview_mode.get() == "All affected sprites":
                for path in self.preview_paths:
                    try:
                        self.gallery_samples[path] = read_sprite(path.read_bytes())
                    except (OSError, ValueError):
                        continue
                self.preview_name.set(f"{len(self.gallery_samples)} of {len(self.preview_paths)} matching sprites — live shared palette preview")
                self.draw()
                return
            if self.preview_paths:
                self.preview_choice.configure(values=[str(p.relative_to(self.root)) for p in self.preview_paths],state="readonly")
                self.preview_choice.current(0)
                self.choose_preview()
                return
            self.preview_name.set("No matching sprite assignment; choose a manual PNG for a sample.")
        else:
            self.preview_name.set("Two-colour roof palette — swatch preview.")
        self.draw()

    def choose_preview(self,event=None):
        index=self.preview_choice.current()
        if not 0<=index<len(self.preview_paths):
            return
        path=self.preview_paths[index]
        try:
            self.sample=read_sprite(path.read_bytes())
            self.preview_name.set(f"{index+1} of {len(self.preview_paths)} matching sprites")
        except (OSError,ValueError) as exc:
            self.sample=None
            self.preview_name.set(str(exc))
        self.draw()

    def select_color(self, index):
        doc = self.current()
        if doc and index < len(doc.groups[self.group]):
            self.index = index
            self.draw()

    def draw(self):
        doc = self.current()
        if not doc:
            return
        ids = doc.groups[self.group]
        colors = [doc.colors[i] for i in ids]
        for i, button in enumerate(self.buttons):
            if i >= len(colors):
                button.configure(state="disabled", text="", bg="#d0d0d0")
                continue
            rgb = tuple(round(v*255/31) for v in colors[i])
            col = "#%02x%02x%02x" % rgb
            button.configure(state="normal", text=f"Index {i}\n"+",".join(map(str,colors[i])),
                             bg=col, fg="black" if sum(rgb)>380 else "white",
                             activebackground=col, relief="sunken" if i==self.index else "raised")
        for var, v in zip(self.channels, colors[self.index]):
            var.set(str(v))
        self.draw_preview()
        count = sum(d.colors!=d.original for d,_ in self.docs)
        self.status.set(f"{count} modified source file(s). Shared palette colours affect every reference. RGB range: 0–31.")

    def draw_preview(self):
        doc = self.current()
        if not doc:
            return
        colors = [doc.colors[i] for i in doc.groups[self.group]]
        self.preview.delete("all")
        self.gallery_images = []
        rgb = [tuple(round(v*255/31) for v in c) for c in colors]
        if len(colors) == 4 and self.preview_mode.get() == "All affected sprites" and self.gallery_samples:
            cell_w, cell_h = 132, 142
            columns = max(1, self.preview.winfo_width() // cell_w)
            for n, (path, sample) in enumerate(self.gallery_samples.items()):
                width, height, pixels = sample
                im = Image.new("RGB", (width, height))
                im.putdata([rgb[i] for i in pixels])
                scale = min(4, 104 / max(width, height))
                photo = ImageTk.PhotoImage(im.resize((max(1, int(width*scale)), max(1, int(height*scale))), Image.Resampling.NEAREST))
                self.gallery_images.append(photo)
                x, y = (n % columns)*cell_w, (n // columns)*cell_h
                self.preview.create_image(x+cell_w//2, y+55, image=photo)
                label = f"{path.stem} ({path.parent.name})"
                self.preview.create_text(x+cell_w//2, y+122, text=label, fill=INK, tags=("theme_text",), width=cell_w-8)
            rows = (len(self.gallery_samples)+columns-1)//columns
            self.preview.configure(scrollregion=(0, 0, columns*cell_w, rows*cell_h))
            return
        self.preview.configure(scrollregion=(0, 0, max(300,self.preview.winfo_width()), max(300,self.preview.winfo_height())))
        if len(colors)==4 and self.sample:
            width,height,pixels = self.sample
            rgb = [tuple(round(v*255/31) for v in c) for c in colors]
            im = Image.new("RGB",(width,height))
            im.putdata([rgb[i] for i in pixels])
            scale = max(1,min(6,240//max(width,height)))
            self.image = ImageTk.PhotoImage(im.resize((width*scale,height*scale), Image.Resampling.NEAREST))
            self.preview.create_image(12,12,anchor="nw",image=self.image)
        else:
            for i,c in enumerate(colors):
                self.preview.create_rectangle(10+i*65,20,70+i*65,140,fill="#%02x%02x%02x"%tuple(round(v*255/31) for v in c),outline="")

    def focus_sprite(self, path, palette=""):
        if not path or not self.docs:
            return
        if self.preview_index is None:
            self.preview_index = (lh_palette_preview_index if self.profile == "attributes" else gbc_palette_preview_index)(self.root)
        candidates = lh_preview_candidates if self.profile == "attributes" else gbc_preview_candidates
        matches = []
        for f, (doc, labels) in enumerate(self.docs):
            for g in range(len(doc.groups)):
                if path in candidates(doc, g, self.preview_index):
                    name = doc.names[g]
                    # Prefer the exact assigned palette, then normal context.
                    exact = name == palette or name == "PAL_OW_" + palette.removeprefix("SPR_PAL_").replace("ORANGE", "RED")
                    matches.append((not exact, f, g))
        if matches:
            _, f, g = min(matches)
            self.source.current(f)
            self.select_file()
            self.group = g
            self.listbox.selection_clear(0, "end")
            self.listbox.selection_set(g)
            self.listbox.see(g)
            self.refresh_preview()

    def modify(self, values):
        doc = self.current()
        if not doc:
            return
        ids = doc.groups[self.group]
        if len(values)!=len(ids) or any(len(c)!=3 or any(not 0<=v<=31 for v in c) for c in values):
            return
        old = [doc.colors[i] for i in ids]
        if old==values:
            return
        self.undo.append((self.file,self.group,old))
        self.redo.clear()
        for i,c in zip(ids,values):
            doc.colors[i]=c
        self.draw()

    def apply(self):
        doc = self.current()
        if not doc:
            return
        try:
            rgb = tuple(int(v.get()) for v in self.channels)
            if any(not 0<=v<=31 for v in rgb):
                raise ValueError
        except ValueError:
            messagebox.showerror("RGB", "Enter whole numbers from 0 to 31.", parent=self.w)
            return
        values = [doc.colors[i] for i in doc.groups[self.group]]
        values[self.index]=rgb
        self.modify(values)

    def pick(self):
        doc = self.current()
        if not doc:
            return
        values = [doc.colors[i] for i in doc.groups[self.group]]
        rgb,_ = colorchooser.askcolor("#%02x%02x%02x"%tuple(round(v*255/31) for v in values[self.index]), parent=self.w)
        if rgb is not None:
            values[self.index]=tuple(round(v*31/255) for v in rgb)
            self.modify(values)

    def copy(self):
        doc=self.current()
        if doc:
            self.clipboard=[doc.colors[i] for i in doc.groups[self.group]]

    def paste(self):
        if self.clipboard is not None:
            self.modify(self.clipboard[:])

    def reset(self):
        doc=self.current()
        if doc:
            self.modify([doc.original[i] for i in doc.groups[self.group]])

    def history(self, redo):
        source,target=(self.redo,self.undo) if redo else (self.undo,self.redo)
        if not source:
            return
        file,group,values=source.pop()
        doc=self.docs[file][0]
        ids=doc.groups[group]
        target.append((file,group,[doc.colors[i] for i in ids]))
        for i,c in zip(ids,values):
            doc.colors[i]=c
        self.source.current(file)
        self.select_file()
        self.group=group
        self.listbox.selection_clear(0,"end")
        self.listbox.selection_set(group)
        self.listbox.see(group)
        self.refresh_preview()

    def open_preview(self):
        path=filedialog.askopenfilename(parent=self.w, initialdir=self.root/"gfx", filetypes=[("PNG","*.png")])
        if path:
            try:
                self.manual_sample=read_sprite(Path(path).read_bytes())
                self.preview_mode.set("Manual PNG")
                self.refresh_preview()
            except (OSError,ValueError) as exc:
                messagebox.showerror("Preview",str(exc),parent=self.w)

    def save(self):
        changes={doc.path:(doc.raw,doc.replacement()) for doc,_ in self.docs if doc.colors!=doc.original}
        if not changes:
            return True
        if not messagebox.askyesno("Shared palettes","Save all changed palette sources? Every use of these colours will change. Backups will be created.",parent=self.w):
            return False
        try:
            for path in changes:
                if path.is_symlink() or not path.resolve().is_relative_to(self.root.resolve()):
                    raise ValueError("Palette source path changed.")
            write_resize(changes)
            self.docs,_=self.load_documents(self.root)
            self.undo.clear()
            self.redo.clear()
            self.source.configure(values=[str(doc.path.relative_to(self.root)) for doc,_ in self.docs])
            group = self.group
            self.source.current(min(self.file,len(self.docs)-1))
            self.select_file()
            self.group = min(group, len(self.current().groups)-1)
            self.listbox.selection_clear(0, "end")
            self.listbox.selection_set(self.group)
            self.listbox.see(self.group)
            self.refresh_preview()
            return True
        except (OSError,ValueError) as exc:
            messagebox.showerror("Save palettes",str(exc),parent=self.w)
            return False

    def close(self):
        if any(doc.colors!=doc.original for doc,_ in self.docs):
            answer=messagebox.askyesnocancel("Unsaved palettes","Save palette changes before leaving?",parent=self.w)
            if answer is None or (answer and not self.save()):
                return
        self.w.destroy()


def town_map_decode(raw):
    if not raw or raw[-1] != 0 or any(not (b & 15) for b in raw[:-1]):
        raise ValueError("Invalid town map RLE stream.")
    tiles = [b >> 4 for b in raw[:-1] for _ in range(b & 15)]
    if len(tiles) != 20 * 18:
        raise ValueError("Expected a vanilla 20 × 18 town map.")
    return tiles


def town_map_encode(tiles):
    if len(tiles) != 360 or any(not 0 <= t < 16 for t in tiles):
        raise ValueError("Invalid town map tiles.")
    out = bytearray()
    for tile in tiles:
        if out and out[-1] >> 4 == tile and out[-1] & 15 < 15:
            out[-1] += 1
        else:
            out.append(tile << 4 | 1)
    return bytes(out) + b"\0"


class TownMapSource:
    def __init__(self, root):
        self.root = root
        self.profile = detect_profile(root)
        self.raw_layout = self.profile == "attributes"
        self.name_limit = 14 if self.raw_layout else 15
        self.layout = root / ("gfx/town_map/town_map.map" if self.raw_layout else "gfx/town_map/town_map.rle")
        self.entries = root / "data/maps/town_map_entries.asm"
        self.names = root / "data/maps/names.asm"
        self.fly = root / "data/maps/special_warps.asm"
        self.raw = {p:p.read_bytes() for p in (self.layout,self.entries,self.names)}
        if self.fly.is_file():
            self.raw[self.fly] = self.fly.read_bytes()
        self.tiles = self.decode_layout(self.raw[self.layout])
        self.png = root / "gfx/town_map/town_map.png"
        self.raw[self.png] = self.png.read_bytes()
        self.width, self.height, self.original_pixels = read_sprite(self.raw[self.png])
        self.pixels = bytearray(self.original_pixels)
        self.tile_count = len(town_map_graphics(root, self.profile, self.pixels))
        if any(t >= self.tile_count for t in self.tiles):
            raise ValueError("Town map references tiles outside the graphics sheet.")
        self.locations = []
        self.labels = {}
        self.landings = {}
        self.dimensions = {}
        for m in re.finditer(rb"(?m)^\s*map_const[ \t]+(\w+)[ \t]*,[ \t]*(\d+)[ \t]*,[ \t]*(\d+)", (root/"constants/map_constants.asm").read_bytes()):
            self.dimensions[m[1].decode()] = (int(m[2])*2,int(m[3])*2)
        for m in re.finditer(rb"(?m)^[ \t]*(outdoor_map|indoor_map)[ \t]+(?:(\w+)[ \t]*,[ \t]*)?(\d+)[ \t]*,[ \t]*(\d+)[ \t]*,[ \t]*(\w+)[ \t]*(?:;[^\r\n]*)?$", self.raw[self.entries]):
            if self.raw_layout:
                sections = list(re.finditer(rb"(?m)^(\w+)::?", self.raw[self.entries][:m.start()]))
                if not sections or sections[-1][1] not in (b"ExternalMapEntries", b"InternalMapEntries"):
                    continue
            self.locations.append((m[1].decode(),(m[2] or m[5]).decode(),m[5].decode(),int(m[3]),int(m[4]),m.span(3),m.span(4)))
        if not self.locations or any(not (0<=r[3]<=15 and 0<=r[4]<=15) for r in self.locations):
            raise ValueError("Unsupported town map location table.")
        for m in re.finditer(rb'(?m)^(\w+)::?[ \t]+db[ \t]+"([^"\r\n]*?)@"',self.raw[self.names]):
            self.labels[m[1].decode()] = (m[2].decode(),m.span(2))
        if self.fly in self.raw:
            for m in re.finditer(rb"(?m)^\.(\w+):[ \t]+fly_warp[ \t]+(\w+)[ \t]*,[ \t]*(\d+)[ \t]*,[ \t]*(\d+)",self.raw[self.fly]):
                self.landings[m[2].decode()] = (int(m[3]),int(m[4]),m.span(3),m.span(4))
        self.positions = [(r[3],r[4]) for r in self.locations]
        self.names_edit = {k:v[0] for k,v in self.labels.items()}
        self.fly_edit = {k:v[:2] for k,v in self.landings.items()}

    def tile_pixel_offset(self, tile, x, y):
        if not 0 <= tile < self.tile_count or not 0 <= x < 8 or not 0 <= y < 8:
            raise ValueError("Invalid tile pixel coordinate.")
        columns = self.width // 8
        return (tile // columns * 8 + y) * self.width + tile % columns * 8 + x

    def tile_pixels(self, tile):
        return bytes(self.pixels[self.tile_pixel_offset(tile,x,y)] for y in range(8) for x in range(8))

    def set_tile_pixels(self, tile, pixels):
        if len(pixels) != 64 or any(not 0 <= v <= 3 for v in pixels):
            raise ValueError("Expected 64 two-bit pixels.")
        for i,v in enumerate(pixels):
            self.pixels[self.tile_pixel_offset(tile,i%8,i//8)] = v

    def decode_layout(self, raw):
        if self.raw_layout:
            if len(raw) != 360:
                raise ValueError("Expected a 360-byte uncompressed town map.")
            return list(raw)
        return town_map_decode(raw)

    def changes(self):
        changes = {}
        if self.pixels != self.original_pixels:
            changes[self.png] = (self.raw[self.png], sprite_png(self.width,self.height,self.pixels))
        if self.tiles != self.decode_layout(self.raw[self.layout]):
            if len(self.tiles) != 360 or any(not 0 <= t < self.tile_count for t in self.tiles):
                raise ValueError("Invalid town map tiles.")
            changes[self.layout] = (self.raw[self.layout],bytes(self.tiles) if self.raw_layout else town_map_encode(self.tiles))
        edits = {}
        def put(path, span, value):
            edits.setdefault(path,[]).append((*span,str(value).encode()))
        for r,(x,y) in zip(self.locations,self.positions):
            if not 0<=x<=15 or not 0<=y<=15:
                raise ValueError("Town map coordinates must be 0–15.")
            if x!=r[3]: put(self.entries,r[5],x)
            if y!=r[4]: put(self.entries,r[6],y)
        for key,value in self.names_edit.items():
            old,span=self.labels[key]
            if value!=old:
                if not re.fullmatch(r"[A-Za-z0-9 .'-]{1,"+str(self.name_limit)+r"}",value):
                    raise ValueError("New names must be 1–"+str(self.name_limit)+" letters, numbers, spaces or basic punctuation.")
                put(self.names,span,value)
        for key,(x,y) in self.fly_edit.items():
            ox,oy,a,b=self.landings[key]
            if (x,y)!=(ox,oy):
                w,h=self.dimensions.get(key,(0,0))
                if not 0<=x<w or not 0<=y<h:
                    raise ValueError("Fly landing outside map bounds: "+key)
                if x!=ox: put(self.fly,a,x)
                if y!=oy: put(self.fly,b,y)
        for path,spans in edits.items():
            raw=self.raw[path]
            for a,b,value in sorted(spans,reverse=True):
                raw=raw[:a]+value+raw[b:]
            changes[path]=(self.raw[path],raw)
        return changes


def town_map_graphics(root, profile, edited_pixels=None):
    path = root / "gfx/town_map/town_map.png"
    width, height, pixels = read_sprite(path.read_bytes())
    if edited_pixels is not None:
        if len(edited_pixels) != width * height:
            raise ValueError("Incorrect town map graphics size.")
        pixels = edited_pixels
    if profile == "attributes":
        if not 1 <= width * height // 64 <= 256:
            raise ValueError("Unsupported town map graphics size.")
    elif width * height != 1024:
        raise ValueError("Expected 16 town map tiles.")
    colors = DMG
    extra = DMG
    if profile in ("gbc", "attributes"):
        palettes = dict(sgb_palette_entries(root))
        if "PAL_TOWNMAP" not in palettes or "PAL_TOWNMAP2" not in palettes:
            raise ValueError("Cannot find both GBC town map palettes in source.")
        colors, extra = palettes["PAL_TOWNMAP"], palettes["PAL_TOWNMAP2"]
    tiles = []
    for y in range(0, height, 8):
        for x in range(0, width, 8):
            # SetPal_TownMap maps VRAM tile $65 to palette 1;
            # the compressed map uses tile IDs relative to $60.
            palette = extra if len(tiles) == (0x65 if profile == "attributes" else 5) else colors
            tile = Image.new("RGB", (8, 8))
            tile.putdata([palette[pixels[(y+dy)*width+x+dx]]
                          for dy in range(8) for dx in range(8)])
            tiles.append(tile)
    return tiles


class TownMapEditor:
    def __init__(self,w,root):
        self.w,self.root=w,root
        self.source=TownMapSource(root)
        self.scale=3
        self.tile=0
        self.selected=0
        self.mode=tk.StringVar(value="Markers")
        self.grid=tk.BooleanVar(value=True)
        self.status=tk.StringVar()
        self.undo=[]
        self.tile_clipboard = None
        self.tile_window = None
        self.show_markers = tk.BooleanVar(value=True)
        self.profile = detect_profile(root)
        self.graphics = [im.resize((24,24), Image.Resampling.NEAREST)
                         for im in town_map_graphics(root, self.profile)]
        self.images=[ImageTk.PhotoImage(im) for im in self.graphics]
        settings_menu(w)
        w.title("Lost Horizons | Town Map Editor v0.0.29" + (" | Nihon" if self.profile == "attributes" else ""))
        w.geometry("1000x720")
        toolbar=ttk.Frame(w,padding=6)
        toolbar.pack(fill="x")
        for name,fn in (("Editors",self.close),("Save all",self.save),("Undo",self.undo_last),("Edit tile graphics",self.edit_tile),("Fill map",self.fill_map)):
            ttk.Button(toolbar,text=name,command=fn).pack(side="left",padx=3)
        for name in ("Markers","Paint tiles"):
            ttk.Radiobutton(toolbar,text=name,value=name,variable=self.mode).pack(side="left",padx=5)
        ttk.Checkbutton(toolbar,text="Grid",variable=self.grid,command=self.draw).pack(side="left")
        ttk.Checkbutton(toolbar,text="Markers visible",variable=self.show_markers,command=self.draw).pack(side="left")
        body=ttk.Frame(w,padding=8);body.pack(fill="both",expand=True)
        left=ttk.Frame(body);left.pack(side="left",fill="both",expand=True)
        self.canvas=tk.Canvas(left,width=480,height=432,highlightthickness=0,bg=BG)
        self.canvas.pack(anchor="nw")
        self.canvas.bind("<Button-1>",self.click)
        self.canvas.bind("<Button-3>",self.pick_map_tile)
        self.canvas.bind("<B1-Motion>",lambda e:self.click(e) if self.mode.get()=="Paint tiles" else None)
        ttk.Label(left,text=f"Tile brush (0–{len(self.images)-1})").pack(anchor="w")
        brush=ttk.Frame(left);brush.pack(anchor="w")
        self.brushes=[]
        for i,im in enumerate(self.images):
            b=tk.Button(brush,image=im,command=lambda i=i:self.choose_tile(i))
            b.grid(row=i//8,column=i%8);self.brushes.append(b)
        right=ttk.Frame(body);right.pack(side="left",fill="both",expand=True,padx=8)
        ttk.Label(right,text="Locations / indoor groups").pack(anchor="w")
        self.listbox=tk.Listbox(right,exportselection=False,height=16)
        self.listbox.pack(fill="both",expand=True)
        self.listbox.bind("<<ListboxSelect>>",self.select)
        self.xy=[tk.StringVar(),tk.StringVar()]
        self.name=tk.StringVar()
        self.flykey=tk.StringVar()
        self.flyxy=[tk.StringVar(),tk.StringVar()]
        for title,variables,action in (("Marker X / Y (0–15)",self.xy,self.apply_position),("Fly landing X / Y (map steps)",self.flyxy,self.apply_fly)):
            if variables is self.flyxy:
                ttk.Label(right,text="Fly destination").pack(anchor="w")
                box=ttk.Combobox(right,textvariable=self.flykey,values=list(self.source.landings),state="readonly")
                box.pack(fill="x");box.bind("<<ComboboxSelected>>",self.select_fly)
            ttk.Label(right,text=title).pack(anchor="w")
            row=ttk.Frame(right);row.pack(fill="x")
            for var in variables: ttk.Entry(row,textvariable=var,width=6).pack(side="left")
            ttk.Button(row,text="Apply",command=action).pack(side="left")
        ttk.Label(right,text="Location name (shared by references)").pack(anchor="w")
        ttk.Entry(right,textvariable=self.name).pack(fill="x")
        ttk.Button(right,text="Apply name",command=self.apply_name).pack(anchor="w")
        ttk.Label(w,textvariable=self.status).pack(fill="x",padx=8,pady=6)
        self.refresh_list()
        self.choose_tile(0)
        self.select()
        self.mode.set("Markers")
        if self.source.landings:
            self.flykey.set(next(iter(self.source.landings)));self.select_fly()
        w.protocol("WM_DELETE_WINDOW",self.close)
        w.bind("<Control-s>",lambda _:self.save())
        w.bind("<Control-z>",lambda _:self.undo_last())

    def snapshot(self):
        s=self.source
        self.undo.append((s.tiles[:],s.positions[:],dict(s.names_edit),dict(s.fly_edit),s.pixels[:]))
        self.undo=self.undo[-100:]

    def undo_last(self):
        if self.undo:
            self.source.tiles,self.source.positions,self.source.names_edit,self.source.fly_edit,self.source.pixels=self.undo.pop()
            self.refresh_graphics()
            self.refresh_list();self.select();self.select_fly()

    def choose_tile(self,i):
        self.tile=i
        for j,b in enumerate(self.brushes): b.configure(relief="sunken" if i==j else "raised")
        self.mode.set("Paint tiles")

    def refresh_graphics(self):
        self.graphics = [im.resize((24,24), Image.Resampling.NEAREST)
                         for im in town_map_graphics(self.root,self.profile,self.source.pixels)]
        self.images = [ImageTk.PhotoImage(im) for im in self.graphics]
        for button,image in zip(self.brushes,self.images):
            button.configure(image=image)
        self.draw()

    def pick_map_tile(self,event):
        x,y=event.x//24,event.y//24
        if 0<=x<20 and 0<=y<18:
            self.choose_tile(self.source.tiles[y*20+x])

    def fill_map(self):
        if messagebox.askyesno("Fill town map","Replace every layout tile with the selected tile? Location markers will remain unchanged. You can undo this.",parent=self.w):
            self.snapshot()
            self.source.tiles[:]=[self.tile]*360
            self.draw()

    def edit_tile(self):
        if self.tile_window and self.tile_window.winfo_exists():
            self.tile_window.lift()
            return
        win=tk.Toplevel(self.w)
        self.tile_window=win
        win.title("Town map tile graphics")
        win.transient(self.w)
        tile=tk.IntVar(value=self.tile)
        ink=tk.IntVar(value=3)
        label=tk.StringVar()
        ttk.Label(win,textvariable=label).pack(padx=10,pady=5)
        row=ttk.Frame(win);row.pack(fill="x",padx=10)
        choice=ttk.Combobox(row,values=list(range(self.source.tile_count)),state="readonly",width=5)
        choice.set(str(self.tile));choice.pack(side="left")
        canvas=tk.Canvas(win,width=256,height=256,highlightthickness=0)
        canvas.pack(padx=10,pady=8)
        swatches=tk.Frame(win);swatches.pack()
        buttons=[]
        def palette():
            if self.profile in ("vanilla", "yellow"):
                return DMG
            palettes=dict(sgb_palette_entries(self.root))
            return palettes["PAL_TOWNMAP2" if tile.get()==(0x65 if self.profile=="attributes" else 5) else "PAL_TOWNMAP"]
        def draw_pixels():
            colors=palette()
            label.set(f"Tile {tile.get()} | {self.source.tiles.count(tile.get())} map uses")
            canvas.delete("all")
            for i,v in enumerate(self.source.tile_pixels(tile.get())):
                x,y=i%8*32,i//8*32
                canvas.create_rectangle(x,y,x+32,y+32,fill="#%02x%02x%02x"%tuple(colors[v]),outline="#777777")
            for i,b in enumerate(buttons):
                rgb=tuple(colors[i])
                b.configure(bg="#%02x%02x%02x"%rgb,fg="black" if sum(rgb)>380 else "white",
                            relief="sunken" if i==ink.get() else "raised")
        def choose_ink(i):
            ink.set(i);draw_pixels()
        for i in range(4):
            b=tk.Button(swatches,text=str(i),width=6,command=lambda i=i:choose_ink(i))
            b.pack(side="left",padx=3);buttons.append(b)
        def change(values):
            if values!=self.source.tile_pixels(tile.get()):
                self.snapshot()
                self.source.set_tile_pixels(tile.get(),values)
                self.refresh_graphics();draw_pixels()
        def paint(e, first=False):
            x,y=e.x//32,e.y//32
            if not 0<=x<8 or not 0<=y<8:return
            offset=self.source.tile_pixel_offset(tile.get(),x,y)
            if self.source.pixels[offset]==ink.get():return
            if first or not stroke[0]:
                self.snapshot();stroke[0]=True
            self.source.pixels[offset]=ink.get()
            self.refresh_graphics();draw_pixels()
        stroke=[False]
        canvas.bind("<Button-1>",lambda e:paint(e,True))
        canvas.bind("<B1-Motion>",paint)
        canvas.bind("<ButtonRelease-1>",lambda _:stroke.__setitem__(0,False))
        def pick(e):
            x,y=e.x//32,e.y//32
            if 0<=x<8 and 0<=y<8:
                choose_ink(self.source.pixels[self.source.tile_pixel_offset(tile.get(),x,y)])
        canvas.bind("<Button-3>",pick)
        def select_tile(_=None):
            tile.set(int(choice.get()));self.choose_tile(tile.get());draw_pixels()
        choice.bind("<<ComboboxSelected>>",select_tile)
        def copy():
            self.tile_clipboard=self.source.tile_pixels(tile.get())
        def paste():
            if self.tile_clipboard is not None:change(self.tile_clipboard)
        def flip(vertical):
            pixels=self.source.tile_pixels(tile.get())
            change(bytes(pixels[(7-y if vertical else y)*8+(x if vertical else 7-x)] for y in range(8) for x in range(8)))
        def undo():
            self.undo_last();draw_pixels()
        actions=ttk.Frame(win);actions.pack(pady=6)
        for title,fn in (("Undo",undo),("Copy",copy),("Paste",paste),("Flip H",lambda:flip(False)),("Flip V",lambda:flip(True)),("Clear",lambda:change(bytes(64))),("Fill",lambda:change(bytes([ink.get()])*64))):
            ttk.Button(actions,text=title,command=fn).pack(side="left",padx=1)
        ttk.Label(win,text="Draw with left mouse, pick colour with right mouse. Every use of this tile updates.").pack(padx=10,pady=4)
        ttk.Button(win,text="Done",command=win.destroy).pack(pady=6)
        draw_pixels()
        win.bind("<Control-z>",lambda _:undo())
        modal_grab(win)

    def refresh_list(self):
        self.listbox.delete(0,"end")
        for i,r in enumerate(self.source.locations):
            self.listbox.insert("end",f"{'Outdoor' if r[0]=='outdoor_map' else 'Indoor'} | {r[1]} | {self.source.names_edit.get(r[2],r[2])}")
        self.listbox.selection_set(self.selected)
        self.listbox.see(self.selected)

    def select(self,event=None):
        sel=self.listbox.curselection()
        if sel:self.selected=sel[0]
        r=self.source.locations[self.selected]
        for var,v in zip(self.xy,self.source.positions[self.selected]):var.set(str(v))
        self.name.set(self.source.names_edit.get(r[2],""))
        self.draw()

    def select_fly(self,event=None):
        for var,v in zip(self.flyxy,self.source.fly_edit.get(self.flykey.get(),("",""))):var.set(str(v))

    def draw(self):
        self.canvas.delete("all")
        for i,t in enumerate(self.source.tiles):
            x,y=i%20*24,i//20*24
            self.canvas.create_image(x,y,image=self.images[t],anchor="nw")
            if self.grid.get():self.canvas.create_rectangle(x,y,x+24,y+24,outline="#888888")
        if not self.show_markers.get():
            return
        for i,(x,y) in enumerate(self.source.positions):
            if i==self.selected:continue
            x,y=(x+2)*24+12,(y+1)*24+12
            self.canvas.create_oval(x-4,y-4,x+4,y+4,fill="#ffbd45",outline="black")
        x,y=self.source.positions[self.selected]
        x,y=(x+2)*24+12,(y+1)*24+12
        self.canvas.create_oval(x-8,y-8,x+8,y+8,outline="#ed3030",width=3)
        self.status.set("Select a location, then click map to move its marker. Paint tiles uses selected brush.")

    def click(self,e):
        x,y=e.x//24,e.y//24
        if not (0<=x<20 and 0<=y<18):return
        if self.mode.get()=="Paint tiles":
            i=y*20+x
            if self.source.tiles[i]!=self.tile:
                self.snapshot();self.source.tiles[i]=self.tile;self.draw()
        elif 2<=x<=17 and 1<=y<=16:
            self.snapshot();self.source.positions[self.selected]=(x-2,y-1);self.select()

    def apply_position(self):
        try:
            xy=tuple(int(v.get()) for v in self.xy)
            if any(not 0<=v<=15 for v in xy):raise ValueError("Coordinates must be 0–15.")
            self.snapshot();self.source.positions[self.selected]=xy;self.draw()
        except ValueError as e:messagebox.showerror("Marker",str(e),parent=self.w)

    def apply_name(self):
        key=self.source.locations[self.selected][2]
        value=self.name.get()
        if key not in self.source.labels or not re.fullmatch(r"[A-Za-z0-9 .'-]{1,"+str(self.source.name_limit)+r"}",value):
            messagebox.showerror("Name","Use 1–"+str(self.source.name_limit)+" letters, numbers, spaces or basic punctuation.",parent=self.w);return
        self.snapshot();self.source.names_edit[key]=value;self.refresh_list();self.select()

    def apply_fly(self):
        key=self.flykey.get()
        try:
            x,y=(int(v.get()) for v in self.flyxy)
            w,h=self.source.dimensions.get(key,(0,0))
            if key not in self.source.landings or not 0<=x<w or not 0<=y<h:
                raise ValueError("Fly position outside known map bounds.")
            self.snapshot();self.source.fly_edit[key]=(x,y)
            self.status.set("Fly landing staged; check walkability in the map editor.")
        except ValueError as e:messagebox.showerror("Fly",str(e),parent=self.w)

    def save(self):
        try:
            changes=self.source.changes()
            if not changes:return True
            for p in changes:
                if p.is_symlink() or not p.resolve().is_relative_to(self.root.resolve()):
                    raise ValueError("Unsafe source path.")
            if not messagebox.askyesno("Save town map","Write changes to source files and create backups?",parent=self.w):return False
            write_resize(changes)
            self.source=TownMapSource(self.root);self.undo.clear()
            self.refresh_graphics()
            self.refresh_list();self.select();self.select_fly()
            self.status.set("Saved. Rebuild your ROM to test.")
            return True
        except (OSError,ValueError) as e:
            messagebox.showerror("Save town map",str(e),parent=self.w);return False

    def close(self):
        if self.source.changes():
            answer=messagebox.askyesnocancel("Unsaved town map","Save changes before closing?",parent=self.w)
            if answer is None or (answer and not self.save()):return
        self.w.destroy()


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
        path = self.root / "gfx/tilesets" / (self.loaded + ("_bank1" if bank else "") + ".png")
        try:
            if path.is_symlink() or not path.resolve().is_relative_to(self.root.resolve()):
                raise ValueError("Unsafe graphics source path.")
            raw = path.read_bytes()
            width, height, original = read_sprite(raw)
            if not 0 <= tile < min(96, width * height // 64):
                raise ValueError("Select a tile that exists in the source PNG.")
        except (OSError, ValueError) as exc:
            messagebox.showerror("Tile graphics", str(exc), parent=self.w)
            return
        win = tk.Toplevel(self.w)
        win.title(f"{path.name} | Tile {tile:02X}")
        win.transient(self.w)
        pixels = bytearray(original)
        columns = width // 8
        x0, y0 = tile % columns * 8, tile // columns * 8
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
                self.tiles[bank] = source_tiles(path)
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

    for name, label, enabled in (
        ("map", "Map Editor", True),
        ("tileset", "Tileset Editor", True),
        ("sprites", "Sprite Editor", profile in ("vanilla", "yellow", "gbc", "attributes")),
        ("palette", "Palette Editor (retail: assignments only)" if profile in ("vanilla", "yellow") else "Palette Editor", profile in ("gbc", "attributes")),
        ("town", "Town Map Editor (Nihon)" if profile == "attributes" else "Town Map Editor", True),
        ("project", "Back to game selection", True)
    ):
        ttk.Button(win, text=label, command=lambda name=name: select(name),
                   state="normal" if enabled else "disabled").pack(fill="x", padx=24, pady=5)
    ttk.Button(win, text="Settings", command=lambda: settings_dialog(win)).pack(pady=5)
    ttk.Button(win, text="Exit", command=win.destroy).pack(pady=12)
    modal_grab(win)
    w.wait_window(win)
    return result[0] if result else None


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
        window = tk.Toplevel(w)
        w.withdraw()
        if selected == "map":
            editor = App(window, root)
        elif selected == "tileset":
            editor = TilesetEditor(window, root)
        elif selected == "palette":
            editor = PaletteEditor(window, root)
        elif selected == "town":
            try:
                editor = TownMapEditor(window, root)
            except (OSError, ValueError) as exc:
                messagebox.showerror("Town Map Editor", str(exc), parent=window)
                window.destroy()
                w.deiconify()
                continue
        else:
            editor = SpriteEditor(window, root)
        w.wait_window(window)
        choice = (editor.root, detect_profile(editor.root))
        w.deiconify()
    w.destroy()


if __name__ == "__main__":
    launch_studio()
