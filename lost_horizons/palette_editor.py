"""Palette editing workspace and sprite preview gallery."""

import tkinter as tk
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox, ttk

from PIL import Image, ImageTk

from . import theme
from .graphics import read_sprite
from .palette_data import RGBPaletteSource
from .sprite_assets import sprite_category, sprite_paths
from .profiles import detect_profile, get_game
from .source_io import write_resize
from .theme import settings_menu


class PaletteEditor:
    def __init__(self, w, root):
        self.w, self.root = w, root
        self.profile = detect_profile(root)
        self.game = get_game(self.profile)
        self.editable = self.game.FEATURES.edit_rgb
        self.load_documents = self.game.palette_documents if self.editable else self.retail_documents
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
        settings_menu(w, root)
        w.title("Lost Horizons | Palette Editor v0.0.29")
        w.geometry("900x650")
        w.minsize(650, 460)
        top = theme.WrappingToolbar(w)
        top.pack(fill="x")
        for label, action in (("Editors", self.close), ("Save all", self.save),
                              ("Undo", lambda: self.history(False)), ("Redo", lambda: self.history(True)),
                              ("Copy palette", self.copy), ("Paste palette", self.paste),
                              ("Reset palette", self.reset), ("Preview PNG", self.open_preview)):
            enabled = self.editable or label in ("Editors", "Copy palette", "Preview PNG")
            ttk.Button(top, text=label, command=action,
                       state="normal" if enabled else "disabled")
        self.status = tk.StringVar()
        self.source = ttk.Combobox(w, state="readonly",
                                   values=self.source_labels())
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
        channel_state = "normal" if self.editable else "readonly"
        for label, var in zip("RGB", self.channels):
            ttk.Label(controls, text=label).pack(side="left", padx=4)
            ttk.Spinbox(controls, from_=0, to=31, textvariable=var, width=4,
                        state=channel_state).pack(side="left")
        if self.editable:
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
        self.preview = tk.Canvas(gallery, bg=theme.BG, highlightthickness=0, width=400, height=300)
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

    def source_labels(self):
        if self.editable:
            return [str(doc.path.relative_to(self.root)) for doc, _ in self.docs]
        return [f"{label} | {doc.path.name}" for (doc, _), label in zip(self.docs, self.retail_labels)]

    def retail_documents(self, root):
        path = root / "data/sgb/sgb_palettes.asm"
        docs, errors = [], []
        self.retail_labels = []
        tables = [("sgb", "Super Game Boy")]
        if self.profile == "yellow":
            tables.append(("cgb", "Game Boy Color"))
        for kind, label in tables:
            try:
                doc = RGBPaletteSource(path, kind)
            except (OSError, ValueError) as exc:
                errors.append(f"{label}: {exc}")
                continue
            self.retail_labels.append(label)
            docs.append((doc, [f"{i:02X} | {name or 'Palette'}"
                               for i, name in enumerate(doc.names)]))
        return docs, errors

    def preview_candidates(self, doc, group):
        if getattr(doc, "map_palette_source", False):
            return []
        if self.preview_index is None:
            if self.editable:
                self.preview_index = self.game.palette_preview_index(self.root)
            else:
                self.preview_index = self.retail_preview_index()
        if self.editable:
            return self.game.preview_candidates(doc, group, self.preview_index)
        return self.preview_index.get(doc.names[group], [])

    def retail_preview_index(self):
        index = {}
        read_assignment = getattr(self.game, "pokemon_palette_entry", None)
        read_trainer = getattr(self.game, "trainer_palette_entry", None)
        trainer = read_trainer(self.root) if read_trainer else None
        fixed_palette = getattr(self.game, "yellow_fixed_sprite_palette", None)
        for path in sprite_paths(self.root, self.game.FEATURES.extra_sprite_folders):
            category = sprite_category(self.root, path)
            fixed = fixed_palette(self.root, path) if fixed_palette else None
            if fixed:
                name = fixed[0]
            else:
                entry = trainer if category == "Trainers" else (
                    read_assignment(self.root, path) if read_assignment else None)
                if not entry:
                    continue
                name = entry[3]
            index.setdefault(name, []).append(path)
        return index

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
        elif getattr(doc, "map_palette_source", False):
            self.preview_name.set("Map background palette — use Palette slots in the Map or Tileset Editor for a live block preview.")
        elif len(doc.groups[self.group])==4:
            self.preview_paths = self.preview_candidates(doc, self.group)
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
        if self.editable:
            count = sum(d.colors != d.original for d, _ in self.docs)
            self.status.set(f"{len(doc.groups)} source palettes | {count} modified source file(s). Shared colours affect every reference. RGB range: 0–31.")
        else:
            self.status.set(f"{len(doc.groups)} source palettes | Read-only colours. Change supported in-game assignments in the Sprite Editor.")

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
                self.preview.create_text(x+cell_w//2, y+122, text=label, fill=theme.INK, tags=("theme_text",), width=cell_w-8)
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
        matches = []
        for f, (doc, labels) in enumerate(self.docs):
            for g in range(len(doc.groups)):
                if path in self.preview_candidates(doc, g):
                    name = doc.names[g]
                    # Prefer the exact assigned palette, then normal context.
                    exact = name == palette or name == "PAL_OW_" + palette.removeprefix("SPR_PAL_").replace("ORANGE", "RED")
                    if palette.startswith("Native SGB "):
                        mode, _, label = palette.removeprefix("Native SGB ").partition(" | ")
                        exact = getattr(doc, "refined_kind", "") == mode and (not label or label == name)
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
        if not self.editable or not doc:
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
        if not self.editable:
            return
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
        if not self.editable:
            return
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
        if not self.editable:
            return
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
        if not self.editable:
            return True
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
