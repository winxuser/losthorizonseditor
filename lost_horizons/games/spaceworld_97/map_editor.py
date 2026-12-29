"""Prototype-specific map and metatile editing."""
import re
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
from PIL import Image, ImageTk
from ...source_io import write_resize
from ...theme import settings_menu
from ...map_palettes import DMG
from .adapter import pokemon_palette_choices
from .source import (tilesets, map_records, tiles, block_bytes, block_image, tile_image,
                     render_map, collision_rows, replace_collision)


class SpaceWorldEditor:
    def __init__(self, w, root, mode):
        self.w, self.root, self.mode = w, root, mode
        self.sets, self.maps = tilesets(root), map_records(root)
        self.entries = self.maps if mode == "map" else self.sets
        if not self.entries:
            raise ValueError("No valid Space World source files.")
        self.name = tk.StringVar(value=next(iter(self.entries)))
        self.status = tk.StringVar()
        self.colors = {"DMG grayscale": DMG, **pokemon_palette_choices(root)}
        self.preview = tk.StringVar(value="DMG grayscale")
        self.current = None
        self.undo, self.redo = [], []
        w.title("Lost Horizons | Space World 97 " + ("Map Editor" if mode == "map" else "Tileset Editor"))
        w.geometry("1150x760")
        settings_menu(w, root)
        bar = ttk.Frame(w,padding=6)
        bar.pack(fill="x")
        actions = [("Editors",self.close),("Save",self.save),("Undo",lambda:self.history(False)),
                   ("Redo",lambda:self.history(True))]
        if mode == "map":
            actions += [("Events…", self.events), ("Wild encounters…", self.encounters)]
        else:
            actions += [("Collision…", self.collision), ("Duplicate block", self.expand), ("Usage report",self.usage)]
        for label, command in actions:
            ttk.Button(bar,text=label,command=command).pack(side="left",padx=2)
        self.selector=ttk.Combobox(bar,textvariable=self.name,values=sorted(self.entries),state="readonly",width=28)
        self.selector.pack(side="left",fill="x",expand=True,padx=6)
        self.selector.bind("<<ComboboxSelected>>",self.select)
        palette_choice = ttk.Combobox(w, textvariable=self.preview, values=list(self.colors), state="readonly")
        palette_choice.pack(fill="x", padx=6)
        palette_choice.bind("<<ComboboxSelected>>", lambda _: self.draw())
        ttk.Label(w,textvariable=self.status).pack(fill="x",padx=8)
        body=ttk.Panedwindow(w,orient="horizontal")
        body.pack(fill="both",expand=True)
        left,right=ttk.Frame(body),ttk.Frame(body)
        body.add(left,weight=1)
        body.add(right,weight=3)
        self.palette=self.scrolled(left)
        self.view=self.scrolled(right)
        self.palette.bind("<Button-1>",self.choose_block)
        self.view.bind("<Button-1>",self.paint)
        self.view.bind("<B1-Motion>",self.paint)
        self.view.bind("<Button-3>",self.pick)
        if mode == "tileset":
            self.sheet=self.scrolled(right,height=140)
            self.sheet.bind("<Button-1>",self.choose_tile)
        self.select()
        if self.current is None:
            raise ValueError("Cannot open selected source.")
        w.protocol("WM_DELETE_WINDOW",self.close)

    def scrolled(self,parent,height=500):
        frame=ttk.Frame(parent)
        frame.pack(fill="both",expand=True)
        canvas=tk.Canvas(frame,background="#252b33",height=height,width=270,highlightthickness=0)
        x=ttk.Scrollbar(frame,orient="horizontal",command=canvas.xview)
        y=ttk.Scrollbar(frame,orient="vertical",command=canvas.yview)
        x.pack(side="bottom",fill="x")
        y.pack(side="right",fill="y")
        canvas.pack(fill="both",expand=True)
        canvas.configure(xscrollcommand=x.set,yscrollcommand=y.set)
        return canvas

    def select(self,event=None):
        name=self.name.get()
        if self.current is not None and not self.allow():
            self.name.set(self.current)
            return
        try:
            if self.mode=="map":
                path,width,height,symbol,*_=self.maps[name]
            else:
                symbol=name
                path=self.sets[symbol].blocks
                width=height=0
            ts=self.sets[symbol]
            graphics=tiles(self.root,ts)
            blocks=block_bytes(ts)
            raw=path.read_bytes()
            coll=ts.collision.read_bytes() if self.mode=="tileset" else b""
            self.ts,self.graphics,self.blocks,self.path=ts,graphics,blocks,path
            self.width,self.height=width,height
            self.raw,self.data=raw,bytearray(raw)
            self.coll_raw,self.coll=coll,coll
            self.current=name
            self.brush=self.index=self.tile=0
            self.undo.clear()
            self.redo.clear()
            self.draw()
        except (OSError,ValueError,KeyError) as exc:
            self.name.set(self.current or "")
            messagebox.showerror("Open source",str(exc),parent=self.w)

    def snapshot(self):
        return bytes(self.data),self.coll

    def remember(self):
        self.undo.append(self.snapshot())
        self.redo.clear()

    def history(self,redo):
        old,new=(self.redo,self.undo) if redo else (self.undo,self.redo)
        if old:
            new.append(self.snapshot())
            data,self.coll=old.pop()
            self.data=bytearray(data)
            if self.mode=="tileset":
                self.index=min(self.index,len(self.data)//16-1)
            self.draw()

    def image(self,canvas,im):
        canvas.delete("all")
        canvas.photo=ImageTk.PhotoImage(im)
        canvas.create_image(0,0,anchor="nw",image=canvas.photo)
        canvas.configure(scrollregion=(0,0,*im.size))

    def draw(self):
        colors = self.colors[self.preview.get()]
        blocks=self.blocks if self.mode=="map" else self.data
        n=len(blocks)//16
        palette=Image.new("RGB",(8*32,((n+7)//8)*32))
        for i in range(n):
            palette.paste(block_image(self.graphics,blocks,i,colors),(i%8*32,i//8*32))
        self.image(self.palette,palette)
        chosen=self.brush if self.mode=="map" else self.index
        self.palette.create_rectangle(chosen%8*32,chosen//8*32,chosen%8*32+31,chosen//8*32+31,outline="#e5a942",width=2)
        if self.mode=="map":
            self.image(self.view,render_map(self.graphics,blocks,self.data,self.width,self.height,colors))
            extra=f"{self.width} × {self.height} blocks | Brush {self.brush:02X}"
        else:
            self.image(self.view,block_image(self.graphics,blocks,self.index,colors).resize((256,256),Image.Resampling.NEAREST))
            for i in range(0,257,64):
                self.view.create_line(i,0,i,256,fill="#808080")
                self.view.create_line(0,i,256,i,fill="#808080")
            sheet=Image.new("RGB",(16*16,((len(self.graphics)+15)//16)*16))
            for i in range(len(self.graphics)):
                sheet.paste(tile_image(self.graphics,i,colors).resize((16,16),Image.Resampling.NEAREST),(i%16*16,i//16*16))
            self.image(self.sheet,sheet)
            self.sheet.create_rectangle(self.tile%16*16,self.tile//16*16,self.tile%16*16+15,self.tile//16*16+15,outline="#e5a942",width=2)
            extra=f"Block {self.index:02X} | Tile {self.tile:02X} | {n}/256 allocated blocks"
        self.status.set(f"{self.current} — {self.ts.name} | {extra}" + (" | Unsaved" if self.dirty() else ""))

    @staticmethod
    def point(canvas,event,size):
        return int(canvas.canvasx(event.x)//size),int(canvas.canvasy(event.y)//size)

    def choose_block(self,event):
        x,y=self.point(self.palette,event,32)
        index=y*8+x
        n=len(self.blocks if self.mode=="map" else self.data)//16
        if 0<=x<8 and 0<=index<n:
            if self.mode=="map":
                self.brush=index
            else:
                self.index=index
            self.draw()

    def choose_tile(self,event):
        x,y=self.point(self.sheet,event,16)
        index=y*16+x
        if 0<=x<16 and 0<=index<len(self.graphics):
            self.tile=index
            self.draw()

    def paint(self,event):
        if self.mode=="map":
            x,y=self.point(self.view,event,32)
            if not (0<=x<self.width and 0<=y<self.height):
                return
            i,value=y*self.width+x,self.brush
        else:
            x,y=self.point(self.view,event,64)
            if not (0<=x<4 and 0<=y<4):
                return
            i,value=self.index*16+y*4+x,self.tile
        if self.data[i]!=value:
            self.remember()
            self.data[i]=value
            self.draw()

    def pick(self,event):
        x,y=self.point(self.view,event,32 if self.mode=="map" else 64)
        if self.mode=="map" and 0<=x<self.width and 0<=y<self.height:
            b=self.data[y*self.width+x]
            if b<len(self.blocks)//16:
                self.brush=b
        elif self.mode=="tileset" and 0<=x<4 and 0<=y<4:
            t=self.data[self.index*16+y*4+x]
            if t<len(self.graphics):
                self.tile=t
        self.draw()

    def collision(self):
        rows=collision_rows(self.coll)
        if len(rows)!=len(self.data)//16:
            messagebox.showerror("Collision","Collision table does not match block count.",parent=self.w)
            return
        vals=[v.strip() for v in rows[self.index][2].decode().strip().rstrip(",").split(",")]
        result=simpledialog.askstring("Collision","Four quadrant expressions (top left, top right, bottom left, bottom right)",initialvalue=", ".join(vals),parent=self.w)
        if result is not None:
            try:
                new=replace_collision(self.coll,self.index,[v.strip() for v in result.split(",")])
                self.remember()
                self.coll=new
                self.draw()
            except ValueError as exc:
                messagebox.showerror("Collision",str(exc),parent=self.w)

    def expand(self):
        rows=collision_rows(self.coll)
        n=len(self.data)//16
        if n>=256 or n!=len(rows):
            messagebox.showerror("Expand","Block limit or collision table prevents expansion.",parent=self.w)
            return
        if not messagebox.askyesno("Expand metatiles","Append a copy of this block and its collision data? ROM bank must still have space.",parent=self.w):
            return
        self.remember()
        self.data.extend(self.data[self.index*16:self.index*16+16])
        row=rows[self.index]
        pos=rows[-1].end()
        self.coll=self.coll[:pos]+b"\n"+row[1]+row[2].rstrip()+f" ; {n:02x}".encode()+self.coll[pos:]
        self.index=n
        self.draw()

    def usage(self):
        names=[]; used=set()
        for name,row in self.maps.items():
            if self.sets.get(row[3]) and self.sets[row[3]].blocks==self.ts.blocks:
                names.append(name)
                used.update(row[0].read_bytes())
        unused=set(range(len(self.data)//16))-used
        used_tiles={t for b in used if b<len(self.data)//16 for t in self.data[b*16:b*16+16]}
        messagebox.showinfo("Map usage",f"{len(names)} maps use this blockset.\nUnreferenced blocks: "+", ".join(f"{b:02X}" for b in sorted(unused))+
                            "\nTiles referenced by mapped blocks: "+str(len(used_tiles))+
                            "\nRead-only report: scripts or other tilesets may also use these graphics.",parent=self.w)

    def events(self):
        path=self.maps[self.current][4]
        raw=path.read_bytes()
        rows=list(re.finditer(rb"(?m)^([ \t]*(?:warp_event|bg_event|object_event)[ \t]+)(\d+)[ \t]*,[ \t]*(\d+)([^\r\n]*)",raw))
        if not rows:
            messagebox.showinfo("Events","No recognised events.",parent=self.w)
            return
        win=tk.Toplevel(self.w)
        win.title("Map events — "+self.current)
        fields=[]
        for i,m in enumerate(rows):
            ttk.Label(win,text=m[1].decode().strip()+" "+str(i+1)+" "+m[4].decode()[:45]).grid(row=i,column=0,sticky="w")
            x,y=tk.StringVar(value=m[2].decode()),tk.StringVar(value=m[3].decode())
            fields.append((x,y))
            ttk.Spinbox(win,from_=0,to=self.width*2-1,textvariable=x,width=6).grid(row=i,column=1)
            ttk.Spinbox(win,from_=0,to=self.height*2-1,textvariable=y,width=6).grid(row=i,column=2)
        def save():
            new=raw
            try:
                for m,(x,y) in reversed(list(zip(rows,fields))):
                    a,b=int(x.get()),int(y.get())
                    if not(0<=a<self.width*2 and 0<=b<self.height*2):
                        raise ValueError("Event outside map.")
                    if (a,b)!=(int(m[2]),int(m[3])):
                        new=new[:m.start(2)]+f"{a}, {b}".encode()+new[m.end(3):]
                if new!=raw:
                    write_resize({path:(raw,new)})
                win.destroy()
            except (OSError,ValueError) as exc:
                messagebox.showerror("Events",str(exc),parent=win)
        ttk.Button(win,text="Save positions",command=save).grid(row=len(rows),column=0,pady=6)
        win.grab_set()

    def encounters(self):
        from ...encounters import EncounterEditor
        win=tk.Toplevel(self.w)
        try:
            editor=EncounterEditor(win,self.root)
            name=self.maps[self.current][5]
            if name in editor.source.maps:
                editor.map.set(name)
                editor.select_map()
        except (OSError,ValueError) as exc:
            messagebox.showerror("Wild encounters",str(exc),parent=self.w)
            win.destroy()

    def dirty(self):
        return bytes(self.data)!=self.raw or self.coll!=self.coll_raw

    def save(self):
        try:
            changes={}
            if bytes(self.data)!=self.raw:
                if self.mode == "map" and sum(row[0] == self.path for row in self.maps.values()) > 1 and not messagebox.askyesno("Shared map layout", "This layout is shared by multiple maps. Save for all of them?", parent=self.w):
                    return False
                changes[self.path]=(self.raw,bytes(self.data))
            if self.coll!=self.coll_raw:
                changes[self.ts.collision]=(self.coll_raw,self.coll)
            if changes:
                write_resize(changes)
                self.raw,self.coll_raw=self.snapshot()
                self.draw()
            return True
        except (OSError,ValueError) as exc:
            messagebox.showerror("Save",str(exc),parent=self.w)
            return False

    def allow(self):
        if not self.dirty():
            return True
        answer=messagebox.askyesnocancel("Unsaved changes","Save changes to source?",parent=self.w)
        return answer is False or (answer is True and self.save())

    def close(self):
        if self.allow():
            self.w.destroy()
