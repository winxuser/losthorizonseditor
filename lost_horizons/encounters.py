"""Wild encounter tables. Edit existing source rows without reordering ROM data."""
import re
import tkinter as tk
from tkinter import ttk, messagebox

from .map_data import map_ids
from .profiles import detect_profile
from .source_io import source_path, write_resize
from .theme import settings_menu


def number(value):
    return int(value[1:], 16) if value.startswith("$") else int(value)


def included_files(root, start):
    seen = set()
    def visit(path):
        if path in seen:
            return
        seen.add(path)
        raw = path.read_bytes().decode().replace("\r\n", "\n")
        yield path, raw
        for m in re.finditer(r'(?mi)^\s*INCLUDE\s+"([^"]+\.asm)"', raw):
            yield from visit(source_path(root, m[1]))
    yield from visit(source_path(root, start))


def species_choices(root, spaceworld):
    path = root / ("constants/pokedex_constants.asm" if spaceworld else "constants/pokemon_constants.asm")
    names = re.findall(r"(?m)^\s*const\s+(\w+)\b", path.read_text())
    if spaceworld:
        names = [x for x in names if x.startswith("DEX_") and x != "DEX_NONE"]
    else:
        dex = root / "constants/pokedex_constants.asm"
        if dex.is_file():
            valid = set(re.findall(r"(?m)^\s*const\s+DEX_(\w+)\b", dex.read_text()))
            names = [x for x in names if x in valid]
        else:
            names = [x for x in names if not re.search(r"NONE|MISSINGNO|UNUSED|^NUM_", x)]
    return sorted(set(names))


def configured_slots(root, name):
    path = root / "constants/pokemon_data_constants.asm"
    match = re.search(r"(?m)^\s*DEF\s+" + name + r"\s+EQU\s+(\d+)\b", path.read_text())
    if not match or not 1 <= int(match[1]) <= 64:
        raise ValueError("Unrecognised encounter slot count.")
    return int(match[1])


class EncounterSource:
    def __init__(self, root):
        self.root = root
        self.spaceworld = detect_profile(root) == "spaceworld_97"
        self.start = "data/wild/grassmons.asm" if self.spaceworld else "data/wild/grass_water.asm"
        self.files = dict(included_files(root, self.start))
        self.originals = {p:p.read_bytes() for p in self.files}
        self.species = species_choices(root, self.spaceworld)
        self.slots = configured_slots(root, "NUM_GRASSMON" if self.spaceworld else "NUM_WILDMONS")
        self.maps = {}
        self.pointers = {}
        if self.spaceworld:
            constants = re.findall(r"(?m)^\s*map_const\s+(\w+)\s*,",
                                   (root / "constants/map_constants.asm").read_text())
            for name in constants:
                self.maps[name] = None
            for path, raw in self.files.items():
                matches = list(re.finditer(r"(?m)^[ \t]*(?:map_id|def_grass_wildmons)\s+(\w+)\b", raw))
                for i, m in enumerate(matches):
                    if m[1] in self.maps:
                        if self.maps[m[1]] is not None:
                            raise ValueError("Duplicate encounter map " + m[1])
                        self.maps[m[1]] = (path, m.start(), matches[i+1].start() if i+1 < len(matches) else len(raw), m[1])
        else:
            labels = {}
            for path, raw in self.files.items():
                matches = list(re.finditer(r"(?m)^(\w+)::?[ \t]*(?:;[^\n]*)?$", raw))
                for i, m in enumerate(matches):
                    end = matches[i+1].start() if i+1 < len(matches) else len(raw)
                    if m[1] in labels:
                        raise ValueError("Duplicate wild data label " + m[1])
                    labels[m[1]] = (path, m.end(), end, m[1])
            main = root / self.start
            raw = self.files[main]
            ids = map_ids(root)
            # The primary table is flat on retail ROMs and grouped on Lost Horizons.
            primary_group = next(iter(ids.values()))[0] if ids else None
            for group, table in ((primary_group, "WildDataPointers"), ("MAPGROUP_REGION_2", "Region2WildDataPointers")):
                match = re.search(r"(?m)^" + table + r"::?[ \t]*$", raw)
                if not match:
                    continue
                end = re.search(r"(?m)^\s*assert_table_length\b", raw[match.end():])
                if not end:
                    raise ValueError("Missing wild pointer table boundary: " + table)
                rows = list(re.finditer(r"(?m)^[ \t]*dw[ \t]+(\w+)[ \t]*(?:;[^\n]*)?$",
                                        raw,)) # filter strictly by table boundary below
                rows = [m for m in rows if match.end() <= m.start() < match.end()+end.start()]
                for name, (map_group, index) in ids.items():
                    if map_group != group or index >= len(rows):
                        continue
                    pointer = rows[index]
                    self.maps[name] = labels.get(pointer[1])
                    self.pointers[name] = (main, pointer.span(1), pointer[1])
        if not self.maps or not self.species:
            raise ValueError("No supported wild encounter maps or Pokémon constants found.")

    def change(self, path, raw):
        old = self.originals[path]
        if b"\r\n" in old and old.replace(b"\r\n", b"").find(b"\n") < 0:
            raw = raw.replace("\n", "\r\n")
        return old, raw.encode()

    def create(self, name, species):
        write_resize(self.create_plan(name,species))

    def create_plan(self, name, species):
        if any(p.read_bytes()!=original for p,original in self.originals.items()):
            raise ValueError("Encounter sources changed externally; reopen the editor.")
        if name not in self.maps or species not in self.species:
            raise ValueError("Select a valid map and Pokémon.")
        entry = self.maps[name]
        if self.spaceworld:
            if entry:
                raise ValueError("This map already has encounters.")
            main = self.root / self.start
            raw = self.files[main]
            ends = list(re.finditer(r"(?m)^[ \t]*db[ \t]+-1[ \t]*(?:;[^\n]*)?$", raw))
            if len(ends) != 1 or self.slots != 18:
                raise ValueError("Unrecognised prototype encounter table.")
            path = source_path(self.root, "data/wild/maps/Studio_" + name + ".asm")
            if path.exists():
                raise ValueError("Encounter file already exists.")
            data = f"\tmap_id {name}\n\tdb 8 percent, 8 percent, 8 percent\n"
            data += "".join(f"\tdb 5, {species}\n" for _ in range(self.slots))
            pos = ends[0].start()
            line = f'INCLUDE "{path.relative_to(self.root).as_posix()}"\n'
            return {main: self.change(main, raw[:pos]+line+raw[pos:]),
                    path: (None, data.encode())}
        else:
            if not entry or name not in self.pointers:
                raise ValueError("Cannot locate the registered wild-data pointer.")
            main, (a,b), old = self.pointers[name]
            if not old.startswith("Nothing") and len(self.shared(name)) < 2:
                raise ValueError("This map already has its own encounters.")
            path = entry[0]
            label = "StudioWild_" + name
            if any(re.search(r"\b"+re.escape(label)+r"\b", raw) for raw in self.files.values()):
                raise ValueError("Encounter label already exists.")
            main_raw = self.files[main]
            body = f"\n\n{label}:\n\tdef_grass_wildmons 25\n"
            body += "".join(f"\tdb 5, {species}\n" for _ in range(self.slots))
            body += "\tend_grass_wildmons\n\n\tdef_water_wildmons 0\n\tend_water_wildmons\n"
            new_main = main_raw[:a]+label+main_raw[b:]
            if path == main:
                changes = {main:self.change(main,new_main.rstrip()+body)}
            else:
                raw = self.files[path]
                changes = {main:self.change(main,new_main),
                           path:self.change(path,raw.rstrip()+body)}
            return changes

    def shared(self, name):
        entry = self.maps[name]
        return [n for n, e in self.maps.items() if e == entry] if entry else []

    def sections(self, name):
        entry = self.maps[name]
        if not entry:
            return []
        path, start, end, _ = entry
        raw = self.files[path]
        if self.spaceworld:
            rate = re.search(r"(?m)^[ \t]*db[ \t]+([^;\r\n]+)", raw[start:end])
            if not rate:
                return []
            args = [v.strip() for v in rate[1].split(",")]
            if len(args) != 3:
                raise ValueError("Expected three time-of-day encounter rates.")
            return [("Grass (morning/day/night)", path, (start+rate.start(1), start+rate.end(1)),
                     args, start+rate.end(), end)]
        result = []
        for m in re.finditer(r"(?ms)^[ \t]*def_(grass|water)_wildmons[ \t]+([^;\r\n]+)[^\n]*\n(.*?)^[ \t]*end_\1_wildmons\b", raw[start:end]):
            result.append((m[1].title(), path, (start+m.start(2), start+m.end(2)), [m[2].strip()],
                           start+m.start(3), start+m.end(3)))
        return result

    def rows(self, section):
        _, path, _, _, start, end = section
        raw = self.files[path]
        branch = []
        time = ""
        result = []
        for m in re.finditer(r"(?m)^.*$", raw[start:end]):
            line = m[0].strip()
            if re.match(r"(?i)^if\s+", line):
                branch.append(line)
            elif re.match(r"(?i)^eli?f\s+|^else\b", line):
                if branch:
                    branch[-1] = line
            elif re.match(r"(?i)^endc\b", line):
                if branch:
                    branch.pop()
            elif self.spaceworld and line.startswith(";") and re.search(r"morn|day|nite", line):
                time = line[1:].strip()
            row = re.match(r"^[ \t]*db[ \t]+(\$[0-9a-fA-F]+|\d+)[ \t]*,[ \t]*(\w+)[ \t]*(?:;.*)?$", m[0])
            if row:
                offset = start + m.start()
                result.append((offset+row.start(1), offset+row.end(2),
                               row[1], row[2], " / ".join(filter(None, [time, *branch]))))
        return result

    def save(self, section, rates, rows, values):
        changes=self.save_plan(section,rates,rows,values)
        if changes:
            write_resize(changes)
        return bool(changes)

    def save_plan(self, section, rates, rows, values):
        _, path, rate_span, old_rates, start, end = section
        if len(rates) != len(old_rates) or len(rows) != len(values):
            raise ValueError("Encounter table shape changed.")
        def rate_value(val):
            if re.fullmatch(r"\d+\s+percent", val):
                n = int(val.split()[0])
                if not 0 <= n <= 100 or not self.spaceworld:
                    raise ValueError("Invalid encounter percentage.")
                return n
            n = number(val)
            if not 0 <= n <= 255:
                raise ValueError("Encounter rate must fit one byte.")
            return n
        for value in rates:
            rate_value(value)
        raw = self.files[path]
        if any(p.read_bytes() != original for p, original in self.originals.items()):
            raise ValueError("Encounter sources changed externally; reopen the editor.")
        edits = []
        for row, (level, species) in zip(rows, values):
            if not 1 <= number(level) <= 100 or (species not in self.species and species != row[3]):
                raise ValueError("Select a Pokémon and level 1–100.")
            if (level, species) != (row[2], row[3]):
                edits.append((row[0], row[1], f"{level}, {species}"))
        if not self.spaceworld:
            old, new = rate_value(old_rates[0]), rate_value(rates[0])
            if old == 0 and new != 0:
                if rows or raw[start:end].strip():
                    raise ValueError("Cannot expand an unfamiliar empty encounter section.")
                edits.append((start, end, "".join(f"\tdb 5, {self.species[0]}\n" for _ in range(self.slots))))
            elif old and not new:
                # Removing conditional rows would silently discard version-specific data.
                if any(row[4] for row in rows) or len(rows) != self.slots:
                    raise ValueError("Cannot disable a conditional or unrecognised encounter table.")
                if any(line.strip() and not re.fullmatch(r"\s*db\s+.*", line)
                       for line in raw[start:end].splitlines()):
                    raise ValueError("Cannot remove additional source directives.")
                edits = [(start, end, "")]
        if rates != old_rates:
            a, b = rate_span
            edits.append((a, b, ", ".join(rates) + (" " if raw[b:b+1] == ";" else "")))
        new = raw
        for a, b, val in sorted(edits, reverse=True):
            new = new[:a] + val + new[b:]
        return {path: self.change(path,new)} if new!=raw else {}


class EncounterEditor:
    def __init__(self, w, root):
        self.w, self.root = w, root
        self.source = EncounterSource(root)
        self.current = None
        self.section = None
        self.fields = []
        self.rates = []
        self.map = tk.StringVar()
        self.kind = tk.StringVar()
        self.status = tk.StringVar()
        w.title("Lost Horizons | Wild Encounters")
        w.geometry("850x700")
        settings_menu(w, root)
        bar = ttk.Frame(w, padding=8)
        bar.pack(fill="x")
        ttk.Button(bar, text="Editors", command=self.close).pack(side="left")
        ttk.Button(bar, text="Save to source", command=self.save).pack(side="left", padx=6)
        ttk.Button(bar, text="New map table…", command=self.create).pack(side="left")
        ttk.Label(bar, text="Map").pack(side="left", padx=(12,4))
        self.map_box = ttk.Combobox(bar, textvariable=self.map, values=sorted(self.source.maps),
                                    state="readonly", width=32)
        self.map_box.pack(side="left", fill="x", expand=True)
        self.map_box.bind("<<ComboboxSelected>>", self.select_map)
        self.kind_box = ttk.Combobox(w, textvariable=self.kind, state="readonly")
        self.kind_box.pack(fill="x", padx=8)
        self.kind_box.bind("<<ComboboxSelected>>", self.select_section)
        ttk.Label(w, textvariable=self.status, wraplength=800).pack(fill="x", padx=8, pady=6)
        canvas = tk.Canvas(w, highlightthickness=0)
        scroll = ttk.Scrollbar(w, orient="vertical", command=canvas.yview)
        scroll.pack(side="right", fill="y")
        canvas.pack(fill="both", expand=True, padx=8)
        canvas.configure(yscrollcommand=scroll.set)
        self.panel = ttk.Frame(canvas)
        item = canvas.create_window((0,0), window=self.panel, anchor="nw")
        self.panel.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(item, width=e.width))
        self.map.set(next((n for n,e in self.source.maps.items() if e and not e[3].startswith("Nothing")), next(iter(self.source.maps))))
        self.select_map()
        w.protocol("WM_DELETE_WINDOW", self.close)

    def create(self):
        if not self.allow():
            return
        win = tk.Toplevel(self.w)
        win.title("New independent encounter table")
        ttk.Label(win, text=f"Initial Pokémon for {self.current}").pack(padx=12,pady=8)
        species = tk.StringVar(value=self.source.species[0])
        ttk.Combobox(win,textvariable=species,values=self.source.species,state="readonly").pack(padx=12)
        def save():
            try:
                self.source.create(self.current,species.get())
                self.source = EncounterSource(self.root)
                self.section = None
                self.select_map()
                win.destroy()
            except (OSError,ValueError) as exc:
                messagebox.showerror("Create encounters",str(exc),parent=win)
        ttk.Button(win,text="Create table",command=save).pack(pady=12)
        win.grab_set()

    def dirty(self):
        return self.section is not None and (
            [v.get() for v in self.rates] != self.section[3] or
            [(l.get(), p.get()) for l,p in self.fields] != [(r[2],r[3]) for r in self.rows])

    def allow(self):
        if not self.dirty():
            return True
        answer = messagebox.askyesnocancel("Unsaved encounters", "Save encounter changes?", parent=self.w)
        return answer is False or (answer is True and self.save())

    def select_map(self, event=None):
        target = self.map.get()
        if not self.allow():
            self.map.set(self.current)
            return
        self.current = target
        self.section = None
        self.sections = self.source.sections(target)
        self.kind_box.configure(values=[s[0] for s in self.sections])
        self.kind.set(self.sections[0][0] if self.sections else "")
        self.select_section()

    def select_section(self, event=None):
        target = self.kind.get()
        if not self.allow():
            self.kind.set(self.section[0])
            return
        self.section = next((s for s in self.sections if s[0] == target), None)
        self.draw()

    def draw(self):
        for child in self.panel.winfo_children():
            child.destroy()
        self.fields, self.rates, self.rows = [], [], []
        if not self.section:
            self.status.set("No registered encounter table for this map (or unsupported source format).")
            return
        others = self.source.shared(self.current)
        self.status.set(f"{self.section[1].relative_to(self.root)}" +
                        (f" — Shared by {len(others)} maps; saving affects all of them." if len(others)>1 else ""))
        for i, rate in enumerate(self.section[3]):
            ttk.Label(self.panel, text=("Encounter rate" if len(self.section[3]) == 1 else ["Morning rate","Day rate","Night rate"][i])).grid(row=i, column=0, sticky="w", pady=3)
            v = tk.StringVar(value=rate)
            self.rates.append(v)
            ttk.Entry(self.panel, textvariable=v, width=18).grid(row=i,column=1,sticky="w")
        self.rows = self.source.rows(self.section)
        self.status.set(self.status.get() + (f" — {self.source.slots} slots per Gold/Silver build ({len(self.rows)} source rows)" if self.source.spaceworld else f" — {len(self.rows)}/{self.source.slots} source slots (conditional rows may differ by build)"))
        if not self.rows:
            ttk.Label(self.panel, text="Set a nonzero rate and save to initialise slots for an empty Gen I section.").grid(row=3,column=0,columnspan=3,sticky="w")
        base = len(self.rates)+2
        for i,r in enumerate(self.rows):
            ttk.Label(self.panel,text=f"Slot {i+1}" + (f" — {r[4]}" if r[4] else "")).grid(row=base+i,column=0,sticky="w",pady=2)
            level, species = tk.StringVar(value=r[2]), tk.StringVar(value=r[3])
            self.fields.append((level,species))
            ttk.Spinbox(self.panel,from_=1,to=100,textvariable=level,width=8).grid(row=base+i,column=1,sticky="w")
            box=ttk.Combobox(self.panel,textvariable=species,values=self.source.species,state="readonly",width=30)
            box.grid(row=base+i,column=2,sticky="ew",padx=4)
        self.panel.columnconfigure(2,weight=1)

    def save(self):
        if not self.dirty():
            return True
        if len(self.source.shared(self.current)) > 1:
            if not messagebox.askyesno("Shared encounters","This table is shared by other maps. Update all of them?",parent=self.w):
                return False
        try:
            kind = self.section[0]
            entry = self.source.maps[self.current]
            if entry and entry[3].startswith("Nothing"):
                raise ValueError("Use New map table to give this map its own encounters.")
            self.source.save(self.section,[v.get().strip() for v in self.rates],self.rows,
                             [(l.get().strip(),p.get()) for l,p in self.fields])
            self.source = EncounterSource(self.root)
            self.sections = self.source.sections(self.current)
            self.section = next(s for s in self.sections if s[0] == kind)
            self.draw()
            self.status.set(self.status.get() + " — Saved.")
            return True
        except (OSError,ValueError) as exc:
            messagebox.showerror("Save encounters",str(exc),parent=self.w)
            return False

    def close(self):
        if self.allow():
            self.w.destroy()
