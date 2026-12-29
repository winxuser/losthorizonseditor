"""Town map source format and editing workspace."""

import re
import tkinter as tk
from tkinter import messagebox, ttk

from PIL import Image, ImageTk

from . import theme
from .graphics import read_sprite, sprite_png
from .map_palettes import DMG
from .palette_data import sgb_palette_entries
from .profiles import detect_profile, get_game
from .source_io import write_resize
from .theme import modal_grab, settings_menu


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
        self.raw_layout = get_game(self.profile).FEATURES.raw_town_map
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
        marker_pattern = (
            rb"(?m)^[ \t]*(outdoor_map|external_map|indoor_map|internal_map)[ \t]+"
            rb"(?:(\w+)[ \t]*,[ \t]*)?(\d+)[ \t]*,[ \t]*(\d+)[ \t]*,[ \t]*(\w+)"
            rb"[ \t]*(?:;[^\r\n]*)?\r?$"
        )
        for m in re.finditer(marker_pattern, self.raw[self.entries]):
            if self.raw_layout:
                sections = list(re.finditer(rb"(?m)^(\w+)::?", self.raw[self.entries][:m.start()]))
                if not sections or sections[-1][1] not in (b"ExternalMapEntries", b"InternalMapEntries"):
                    continue
            kind = "outdoor_map" if m[1] in (b"outdoor_map", b"external_map") else "indoor_map"
            self.locations.append((kind,(m[2] or m[5]).decode(),m[5].decode(),int(m[3]),int(m[4]),m.span(3),m.span(4)))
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


def town_map_palettes(root, game):
    extra_tile = game.FEATURES.town_map_extra_palette_tile
    if extra_tile is not None:
        palettes = dict(sgb_palette_entries(root))
        if "PAL_TOWNMAP" not in palettes or "PAL_TOWNMAP2" not in palettes:
            raise ValueError("Cannot find both GBC town map palettes in source.")
        return palettes["PAL_TOWNMAP"], palettes["PAL_TOWNMAP2"]
    read_palette = getattr(game, "town_map_palette", None)
    colors = read_palette(root) if read_palette else None
    return colors or DMG, DMG


def town_map_graphics(root, profile, edited_pixels=None):
    path = root / "gfx/town_map/town_map.png"
    width, height, pixels = read_sprite(path.read_bytes())
    if edited_pixels is not None:
        if len(edited_pixels) != width * height:
            raise ValueError("Incorrect town map graphics size.")
        pixels = edited_pixels
    game = get_game(profile)
    features = game.FEATURES
    if features.raw_town_map:
        if not 1 <= width * height // 64 <= 256:
            raise ValueError("Unsupported town map graphics size.")
    elif width * height != 1024:
        raise ValueError("Expected 16 town map tiles.")
    colors, extra = town_map_palettes(root, game)
    tiles = []
    for y in range(0, height, 8):
        for x in range(0, width, 8):
            # SetPal_TownMap maps VRAM tile $65 to palette 1;
            # the compressed map uses tile IDs relative to $60.
            palette = extra if len(tiles) == features.town_map_extra_palette_tile else colors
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
        self.profile = self.source.profile
        self.game = get_game(self.profile)
        self.features = self.game.FEATURES
        self.graphics = [im.resize((24,24), Image.Resampling.NEAREST)
                         for im in town_map_graphics(root, self.profile)]
        self.images=[ImageTk.PhotoImage(im) for im in self.graphics]
        settings_menu(w, root)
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
        self.canvas=tk.Canvas(left,width=480,height=432,highlightthickness=0,bg=theme.BG)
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
        base_colors, extra_colors = town_map_palettes(self.root, self.game)
        def draw_pixels():
            colors = extra_colors if tile.get() == self.features.town_map_extra_palette_tile else base_colors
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
