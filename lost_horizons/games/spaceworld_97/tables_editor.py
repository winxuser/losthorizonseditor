"""SGB palette and compressed town-map editing for the prototype."""
import re
import tkinter as tk
from tkinter import ttk, messagebox
from PIL import Image, ImageTk
from ...source_io import write_resize, source_path
from ...theme import settings_menu
from .adapter import palette_rows, pokemon_palette_choices
from .source import read_graphics, tile_image


class PaletteWindow:
    def __init__(self,w,root):
        self.w,self.root=w,root
        self.path,self.raw,self.rows=palette_rows(root)
        if not self.rows:
            raise ValueError("No recognised SGB palettes.")
        self.name=tk.StringVar()
        self.fields=[tk.StringVar() for _ in range(12)]
        self.index=0
        w.title("Space World 97 | SGB Palette Editor")
        w.geometry("600x340")
        settings_menu(w, root)
        ttk.Button(w,text="Editors",command=self.close).pack(anchor="w",padx=8,pady=4)
        self.names=[f"{i:02X} | {row[0]}" for i,row in enumerate(self.rows)]
        self.box=ttk.Combobox(w,textvariable=self.name,values=self.names,state="readonly")
        self.box.pack(fill="x",padx=8)
        self.box.bind("<<ComboboxSelected>>",self.select)
        pane=ttk.Frame(w,padding=8)
        pane.pack(fill="x")
        self.swatches=[]
        for i in range(4):
            c=tk.Canvas(pane,width=100,height=62,highlightthickness=0)
            c.grid(row=0,column=i,padx=4)
            self.swatches.append(c)
            for j,label in enumerate("RGB"):
                group=ttk.Frame(pane)
                group.grid(row=j+1,column=i)
                ttk.Label(group,text=label).pack(side="left")
                ttk.Spinbox(group,from_=0,to=31,width=4,textvariable=self.fields[i*3+j],command=self.preview).pack(side="left")
            pane.columnconfigure(i,weight=1)
        for v in self.fields:
            v.trace_add("write",lambda *_:self.preview())
        ttk.Button(w,text="Save palette to source",command=self.save).pack(pady=8)
        ttk.Label(w,text="Shared SGB palette colours; editing affects every user of this palette.").pack()
        self.name.set(self.names[0])
        self.load()
        w.protocol("WM_DELETE_WINDOW",self.close)

    def load(self):
        for var,value in zip(self.fields,self.rows[self.index][2]):
            var.set(str(value))

    def preview(self):
        try:
            vals=[int(v.get()) for v in self.fields]
            if any(not 0<=v<=31 for v in vals):
                return
        except ValueError:
            return
        for i,c in enumerate(self.swatches):
            c.delete("all")
            c.create_rectangle(0,0,100,62,fill="#%02x%02x%02x"%tuple(v*255//31 for v in vals[i*3:i*3+3]),outline="")

    def dirty(self):
        return [v.get() for v in self.fields]!=[str(v) for v in self.rows[self.index][2]]

    def select(self,event=None):
        index=self.names.index(self.name.get())
        if self.allow():
            self.index=index
            self.load()
        else:
            self.name.set(self.names[self.index])

    def save(self):
        if not self.dirty():
            return True
        try:
            vals=[int(v.get()) for v in self.fields]
            if any(not 0<=v<=31 for v in vals):
                raise ValueError("RGB values must be 0–31.")
            a,b=self.rows[self.index][1]
            raw=self.raw[:a]+(", ".join(",".join(f"{v:02d}" for v in vals[i:i+3]) for i in range(0,12,3))+" ").encode()+self.raw[b:]
            if raw!=self.raw:
                write_resize({self.path:(self.raw,raw)})
                self.path,self.raw,self.rows=palette_rows(self.root)
            return True
        except (OSError,ValueError) as exc:
            messagebox.showerror("Save palette",str(exc),parent=self.w)
            return False

    def allow(self):
        if not self.dirty():
            return True
        answer=messagebox.askyesnocancel("Unsaved palette","Save palette?",parent=self.w)
        return answer is False or (answer is True and self.save())

    def close(self):
        if self.allow():
            self.w.destroy()


def decode_town(raw):
    out=[]
    i=0
    while i<len(raw) and raw[i]:
        if i+1>=len(raw) or raw[i+1]==0:
            raise ValueError("Invalid town map RLE run.")
        out.extend([raw[i]]*raw[i+1])
        i+=2
    if i!=len(raw)-1 or not out or len(out)%20:
        raise ValueError("Unrecognised town-map RLE dimensions or terminator.")
    return out


def encode_town(values):
    runs=bytearray()
    for value in values:
        if not 1<=value<=159:
            raise ValueError("Town map tile ID must be nonzero and fit after adding 0x60.")
        if runs and runs[-2]==value and runs[-1]<255:
            runs[-1]+=1
        else:
            runs.extend((value,1))
    return bytes(runs)+b"\0"


class TownWindow:
    def __init__(self,w,root):
        self.w,self.root=w,root
        self.path=source_path(root,"gfx/trainer_gear/town_map.tilemap.rle")
        self.raw=self.path.read_bytes()
        self.data=decode_town(self.raw)
        self.saved=list(self.data)
        self.graphics=read_graphics(source_path(root,"gfx/trainer_gear/town_map.2bpp"))
        self.land=source_path(root,"data/maps/landmarks.asm")
        self.land_raw=self.land.read_bytes()
        self.rows=list(re.finditer(rb"(?m)^\s*landmark\s+(-?\d+)\s*,\s*(-?\d+)\s*;\s*(LANDMARK_\w+)",self.land_raw))
        self.positions=[(int(m[1]),int(m[2])) for m in self.rows]
        self.saved_positions=list(self.positions)
        self.selected=tk.StringVar(value="")
        self.tile=1
        self.move=tk.BooleanVar(value=False)
        w.title("Space World 97 | Town Map Editor")
        settings_menu(w, root)
        bar=ttk.Frame(w,padding=6)
        bar.pack(fill="x")
        ttk.Button(bar,text="Editors",command=self.close).pack(side="left")
        ttk.Button(bar,text="Save",command=self.save).pack(side="left")
        ttk.Checkbutton(bar,text="Move landmark",variable=self.move).pack(side="left")
        ttk.Combobox(bar,textvariable=self.selected,values=[m[3].decode() for m in self.rows],state="readonly",width=26).pack(side="left")
        self.canvas=tk.Canvas(w,width=640,height=len(self.data)//20*32)
        self.canvas.pack()
        self.canvas.bind("<Button-1>",self.paint)
        self.canvas.bind("<B1-Motion>",self.paint)
        self.sheet=tk.Canvas(w,width=320,height=((len(self.graphics)+19)//20)*16)
        self.sheet.pack()
        self.sheet.bind("<Button-1>",self.choose)
        self.draw()
        w.protocol("WM_DELETE_WINDOW",self.close)

    def draw(self):
        colors=pokemon_palette_choices(self.root).get("PAL_TOWN_MAP")
        from ...map_palettes import DMG
        colors=colors or DMG
        im=Image.new("RGB",(160,len(self.data)//20*8))
        for i,t in enumerate(self.data):
            im.paste(tile_image(self.graphics,t,colors),(i%20*8,i//20*8))
        self.canvas.photo=ImageTk.PhotoImage(im.resize((im.width*4,im.height*4),Image.Resampling.NEAREST))
        self.canvas.delete("all")
        self.canvas.create_image(0,0,anchor="nw",image=self.canvas.photo)
        for x,y in self.positions:
            if x>=0 and y>=0:
                self.canvas.create_oval(x*4-4,y*4-4,x*4+4,y*4+4,outline="#f3a33c",width=2)
        sheet=Image.new("RGB",(160,((len(self.graphics)+19)//20)*8))
        for i in range(len(self.graphics)):
            sheet.paste(tile_image(self.graphics,i,colors),(i%20*8,i//20*8))
        self.sheet.photo=ImageTk.PhotoImage(sheet.resize((sheet.width*2,sheet.height*2),Image.Resampling.NEAREST))
        self.sheet.delete("all")
        self.sheet.create_image(0,0,anchor="nw",image=self.sheet.photo)
        self.sheet.create_rectangle(self.tile%20*16,self.tile//20*16,self.tile%20*16+15,self.tile//20*16+15,outline="#f3a33c",width=2)

    def choose(self,event):
        t=event.y//16*20+event.x//16
        if 1<=t<min(160,len(self.graphics)):
            self.tile=t
            self.draw()

    def paint(self,event):
        x,y=event.x//4,event.y//4
        if not (0<=x<160 and 0<=y<len(self.data)//20*8):
            return
        if self.move.get():
            names=[m[3].decode() for m in self.rows]
            if self.selected.get() in names and self.selected.get()!="LANDMARK_NONE":
                self.positions[names.index(self.selected.get())]=(x,y)
        else:
            self.data[y//8*20+x//8]=self.tile
        self.draw()

    def save(self):
        try:
            changes={}
            if self.data!=self.saved:
                changes[self.path]=(self.raw,encode_town(self.data))
            if self.positions!=self.saved_positions:
                raw=self.land_raw
                for m,(x,y),old in reversed(list(zip(self.rows,self.positions,self.saved_positions))):
                    if (x,y)!=old:
                        raw=raw[:m.start(1)]+f"{x}, {y}".encode()+raw[m.end(2):]
                changes[self.land]=(self.land_raw,raw)
            if changes:
                write_resize(changes)
                self.raw=self.path.read_bytes()
                self.land_raw=self.land.read_bytes()
                self.rows=list(re.finditer(rb"(?m)^\s*landmark\s+(-?\d+)\s*,\s*(-?\d+)\s*;\s*(LANDMARK_\w+)",self.land_raw))
                self.saved=list(self.data)
                self.saved_positions=list(self.positions)
            return True
        except (OSError,ValueError) as exc:
            messagebox.showerror("Save Town Map",str(exc),parent=self.w)
            return False

    def close(self):
        if self.data!=self.saved or self.positions!=self.saved_positions:
            answer=messagebox.askyesnocancel("Unsaved town map","Save town map?",parent=self.w)
            if answer is None or (answer and not self.save()):
                return
        self.w.destroy()
