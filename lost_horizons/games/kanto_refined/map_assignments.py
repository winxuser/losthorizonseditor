"""Edit native SGB per-map overrides without changing map IDs or table order."""

import re
import tkinter as tk
from tkinter import messagebox, ttk

from ...source_io import write_resize, source_path, asm_lines
from .adapter import base_entries, document, EXTRA_EDITORS

DEFAULT = "SGB_MAP_PALETTE_DEFAULT"
ROW = re.compile(rb"(?m)^[ \t]*sgb_map_palette[ \t]+(\w+)[ \t]*,[ \t]*(\w+)[ \t]*(?:;[^\r\n]*)?\r?$")


class MapPaletteAssignments:
    def __init__(self, root):
        self.path = source_path(root, "data/sgb/sgb_map_palettes.asm")
        self.raw = self.path.read_bytes()
        self.rows = {}
        self.choices = [DEFAULT] + list(dict.fromkeys(
            [name for name, _ in base_entries(root) if name]
            + [name for name in document(root, "location").names if name]))
        for m in ROW.finditer(self.raw):
            name, value = (part.decode() for part in m.groups())
            if name in self.rows or value not in self.choices:
                raise ValueError(f"Unsupported or duplicate map palette row: {name}")
            self.rows[name] = (value, m.span(2))
        if not self.rows:
            raise ValueError("No map palette assignments found")
        self.values = {name: value for name, (value, _) in self.rows.items()}

    def replacement(self):
        data = self.raw
        for name, (old, (start, end)) in reversed(self.rows.items()):
            value = self.values[name]
            if value not in self.choices:
                raise ValueError(f"Invalid palette {value}")
            if value != old:
                data = data[:start] + value.encode() + data[end:]
        return data

    def save(self):
        data = self.replacement()
        if data != self.raw:
            write_resize({self.path: (self.raw, data)})


class GameplayAssignments(MapPaletteAssignments):
    """Only replace existing literal macro operands, never insert or reorder rows."""

    def __init__(self, root, kind):
        fields = {
            "move_categories": ("data/battle/move_categories.asm", "move_category",
                                "constants/battle_constants.asm", "MOVE_CATEGORY_"),
            "move_priorities": ("data/battle/move_priorities.asm", "move_priority", "", ""),
            "gender_ratios": ("data/pokemon/gender_ratios.asm", "gender_ratio",
                              "constants/pokemon_data_constants.asm", "GENDER_RATIO_"),
        }
        relative, macro, constants, prefix = fields[kind]
        self.path = source_path(root, relative)
        self.raw = self.path.read_bytes()
        if constants:
            self.choices = [m[1] for line in asm_lines(root / constants)
                            if (m := re.match(r"(?:const|DEF)\s+(" + prefix + r"\w+)\b", line))]
        else:
            self.choices = [str(i) for i in range(-128, 128)]
        pattern = re.compile(rb"(?m)^[ \t]*" + macro.encode()
                             + rb"[ \t]+(\w+)[ \t]*,[ \t]*([\w+-]+)[ \t]*(?:;[^\r\n]*)?\r?$")
        self.rows = {}
        for match in pattern.finditer(self.raw):
            name, value = (part.decode() for part in match.groups())
            # MissingNo placeholders can repeat, so leave their entries untouched.
            if name.startswith(("MISSINGNO", "UNUSED", "FOSSIL_")) or name == "MON_GHOST":
                continue
            if kind == "move_priorities" and value.startswith("+") and value[1:] in self.choices:
                if value not in self.choices:
                    self.choices.append(value)
            if name in self.rows or value not in self.choices:
                raise ValueError("Unsupported or duplicate row: " + name)
            self.rows[name] = (value, match.span(2))
        if not self.rows:
            raise ValueError("No editable rows found")
        self.values = {name: value for name, (value, _) in self.rows.items()}


class MapPaletteEditor:
    def __init__(self, window, root, kind="map_palette_assignments"):
        self.window, self.root = window, root
        self.kind = kind
        self.model = self.load_model()
        title = dict(EXTRA_EDITORS)[kind]
        window.title("Kanto Refined | " + title)
        window.geometry("670x500")
        window.columnconfigure(0, weight=1)
        window.rowconfigure(2, weight=1)
        self.query = tk.StringVar(window)
        self.palette = tk.StringVar(window)
        self.status = tk.StringVar(window)
        ttk.Label(window, text="Native SGB map palettes (legacy fallback is unchanged)" if kind == "map_palette_assignments" else title).grid(row=0, column=0, sticky="w", padx=12, pady=6)
        ttk.Entry(window, textvariable=self.query).grid(row=1, column=0, sticky="ew", padx=12)
        self.listbox = tk.Listbox(window, exportselection=False)
        self.listbox.grid(row=2, column=0, sticky="nsew", padx=12, pady=6)
        self.listbox.bind("<<ListboxSelect>>", self.select)
        self.combo = ttk.Combobox(window, textvariable=self.palette, values=self.model.choices, state="readonly")
        self.combo.grid(row=3, column=0, sticky="ew", padx=12)
        self.combo.bind("<<ComboboxSelected>>", self.change)
        ttk.Button(window, text="Save assignments", command=self.save).grid(row=4, column=0, sticky="w", padx=12, pady=8)
        ttk.Label(window, textvariable=self.status).grid(row=5, column=0, sticky="w", padx=12, pady=6)
        self.query.trace_add("write", lambda *_: self.refresh())
        window.protocol("WM_DELETE_WINDOW", self.close)
        self.refresh()

    def load_model(self):
        return MapPaletteAssignments(self.root) if self.kind == "map_palette_assignments" else GameplayAssignments(self.root, self.kind)

    def refresh(self, selected=None):
        self.visible = [name for name in self.model.values if self.query.get().casefold() in name.casefold()]
        self.listbox.delete(0, "end")
        for name in self.visible:
            self.listbox.insert("end", f"{name}  |  {self.model.values[name]}")
        if self.visible:
            i = self.visible.index(selected) if selected in self.visible else 0
            self.listbox.selection_set(i)
            self.listbox.see(i)
        self.select()

    def select(self, *_):
        selection = self.listbox.curselection()
        self.combo.configure(state="readonly" if selection else "disabled")
        self.palette.set(self.model.values[self.visible[selection[0]]] if selection else "")

    def change(self, *_):
        selection = self.listbox.curselection()
        if selection:
            name = self.visible[selection[0]]
            self.model.values[name] = self.palette.get()
            self.refresh(name)
            self.status.set("Unsaved changes")

    def save(self):
        try:
            self.model.save()
            self.model = self.load_model()
            self.status.set("Saved to source. Rebuild the ROM.")
            return True
        except (OSError, ValueError) as exc:
            messagebox.showerror("Save assignments", str(exc), parent=self.window)
            return False

    def close(self):
        if self.model.replacement() != self.model.raw:
            choice = messagebox.askyesnocancel("Unsaved assignments", "Save changes?", parent=self.window)
            if choice is None or (choice and not self.save()):
                return
        self.window.destroy()
