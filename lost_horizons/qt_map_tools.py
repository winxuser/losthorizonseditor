"""Native map dialogs and confirmed structural edits."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor,QPainter,QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QListWidget, QMessageBox, QPushButton, QSpinBox,
    QVBoxLayout, QToolButton, QMenu, QScrollArea, QWidget,
)

from .map_data import (ConnectionHeader, DIRECTIONS, EVENT_FIELDS, connection_plan,
                      map_music_choices, map_source_settings, reciprocal_warp_plan,
                      resize_blocks, resize_limits)
from .map_workspace_data import RetailMapSource
from .map_workspace_tools import (add_event_plan, available_tilesets, border_row,
    event_edit_plan, event_rows, map_resize_plan, properties_plan, safe_choices, song_row)
from .profiles import map_operation_allowed
from .qt_map_previews import MapPreview, ConnectionPreview
from .source_io import source_path, write_resize


ERRORS = (OSError,ValueError,KeyError,IndexError,TypeError,StopIteration)


class MapForm(QDialog):
    def __init__(self,parent,title,note=""):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(390)
        layout=QVBoxLayout(self)
        if note:
            label=QLabel(note)
            label.setWordWrap(True)
            layout.addWidget(label)
        panel=QWidget()
        self.form=QFormLayout(panel)
        scroll=QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(panel)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        layout.addWidget(scroll,1)
        self.resize(530,470)
        self.buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def text(self,label,value="",readonly=False):
        w=QLineEdit(str(value))
        w.setReadOnly(readonly)
        self.form.addRow(label,w)
        return w

    def choice(self,label,values,current=None):
        w=QComboBox()
        w.addItems(list(dict.fromkeys(map(str,values))))
        if current is not None and w.findText(str(current))>=0:
            w.setCurrentText(str(current))
        self.form.addRow(label,w)
        return w

    def number(self,label,value,low,high):
        w=QSpinBox()
        w.setRange(low,high)
        w.setValue(value)
        self.form.addRow(label,w)
        return w

    def check(self,label):
        w=QCheckBox()
        self.form.addRow(label,w)
        return w

    def run(self):
        return self.exec()==QDialog.DialogCode.Accepted


class MapTools:
    def add_map_tools(self,toolbar):
        self.retail=isinstance(self.source,RetailMapSource)
        self.event_editable=self.retail or getattr(self.source,"profile",None)=="spaceworld_97"
        self.tool_actions={}
        button=QToolButton()
        button.setText("Map tools")
        menu=QMenu(button)
        def add(label,fn,enabled=True,needs_map=True):
            action=menu.addAction(label,fn)
            action.setEnabled(enabled)
            self.tool_actions[label]=(action,enabled,needs_map)
        add("Events…",self.events_dialog,self.event_editable)
        add("Add event…",self.add_event_dialog,self.retail)
        add("Link warps…",self.link_warps_dialog,self.retail)
        add("Connections…",self.connections_dialog,self.retail)
        add("World connections…",self.world_connections_dialog,self.retail,needs_map=False)
        add("Resize map…",self.resize_dialog,self.retail)
        add("Replace blocks…",self.replace_blocks_dialog)
        add("Validate project…",self.validate_project,needs_map=False)
        add("Edit properties…",self.properties_dialog,self.retail)
        from .profiles import detect_profile,get_game
        try:
            game=get_game(detect_profile(self.source.root))
            encounters=game.FEATURES.wild_encounters
        except ERRORS:
            encounters=False
        add("Wild encounters…",self.encounters_dialog,encounters)
        add("Palette slots…",self.palette_slots_dialog,self.retail and self.source.profile=="attributes"
            and callable(getattr(self.source.game,"edit_map_palette_slots",None)))
        menu.addSeparator()
        for label,operation,fn,needs_map in (
            ("New interior…","create_map_plan",self.new_map_dialog,False),
            ("New Region 2 outdoor map…","region2_outdoor_plan",self.new_outdoor_dialog,False),
            ("Duplicate map…","duplicate_map_plan",self.duplicate_dialog,True),
            ("Delete map…","delete_map_plan",self.delete_dialog,True),
        ):
            try:
                allowed=self.retail and map_operation_allowed(self.source.root,operation)
            except ERRORS:
                allowed=False
            add(label,fn,allowed,needs_map)
        button.setMenu(menu)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        toolbar.addWidget(button)

    def update_tools(self):
        for label,(action,enabled,needs_map) in self.tool_actions.items():
            page=self.current()
            action.setEnabled(enabled and (bool(page) or not needs_map)
                              and not (label=="Replace blocks…" and page and page.doc.read_only))

    def prepare_source_edit(self,needs_map=True):
        if needs_map and not self.current():
            return False
        if any(p.doc.dirty for p in self.pages()):
            if QMessageBox.question(self,"Pending map layouts",
                    "Save all open layout changes before editing source properties?",
                    QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel)!=QMessageBox.StandardButton.Save:
                return False
            if not self.save_all():
                return False
        try:
            self.source.refresh_catalog()
            for p in self.pages():
                doc=p.doc
                if self.source.entries.get(doc.entry.name)!=doc.entry or doc.entry.path.read_bytes()!=doc.saved:
                    raise ValueError("An open map changed externally. Close and reopen it first.")
        except ERRORS as exc:
            QMessageBox.warning(self,"Source changed",str(exc))
            return False
        return True

    def commit_plan(self,title,changes,note="",open_name=None):
        changes={path:pair for path,pair in changes.items() if pair[0]!=pair[1]}
        if not changes:
            return False
        if QMessageBox.question(self,title,
                f"Write {len(changes)} source file(s) now? Backups will be retained.\n"
                "This structural change is not part of layout Undo. Build and test the result.\n"+note,
                QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel)!=QMessageBox.StandardButton.Ok:
            return False
        try:
            for path in changes:
                source_path(self.source.root,path)
            self.source.refresh_catalog()
            if any(p.doc.dirty or p.doc.entry.path.read_bytes()!=p.doc.saved or
                   self.source.entries.get(p.doc.entry.name)!=p.doc.entry for p in self.pages()):
                raise ValueError("Open layout changed since the dialog was opened.")
            write_resize(changes)
        except ERRORS as exc:
            QMessageBox.warning(self,title,str(exc))
            return False
        # Refresh open layouts and metadata after registration, reciprocal changes, etc.
        self.saved.emit()
        try:
            self.reload_after_plan(open_name)
        except ERRORS as exc:
            QMessageBox.warning(self,"Saved — reload needed","Source changes were saved. Reopen the project: "+str(exc))
        self.statusBar().showMessage(title+" — saved to source",6000)
        return True

    def guarded(self,fn):
        try:
            return fn()
        except ERRORS as exc:
            QMessageBox.warning(self,"Map tools",str(exc))
            return None

    def events_dialog(self,position=None,event_index=None):
        if not self.event_editable or not self.prepare_source_edit():
            return
        page=self.current()
        entry=page.doc.entry
        def run():
            raw=entry.events.read_bytes()
            rows=event_rows(self.source,entry,raw)
            if event_index is not None:
                from .map_workspace_data import literal_events
                if (literal_events(entry.events)[0]!=page.events or len(rows)!=len(page.events)
                        or not 0<=event_index<len(rows)):
                    raise ValueError("Events changed or were not fully recognised. Reopen the map.")
                row=rows[event_index]
                if row[4:]!=position or row[1]!=page.events[event_index].kind:
                    raise ValueError("Event row does not match preview.")
                self.edit_event_dialog(entry,raw,row)
                return
            d=QDialog(self)
            d.setWindowTitle("Events — "+entry.name)
            d.resize(680,420)
            layout=QVBoxLayout(d)
            label=QLabel("Select an event to edit. Event IDs and script indexing are preserved." if self.retail else "Prototype: edit event coordinates only.")
            label.setWordWrap(True)
            layout.addWidget(label)
            listing=QListWidget()
            for row in rows:
                _,kind,n,args,x,y=row
                listing.addItem(f"{kind} #{n}  ({x}, {y})  "+", ".join(args[2:]))
            if rows:
                selected=next((i for i,r in enumerate(rows) if r[4:]==position),0)
                listing.setCurrentRow(selected)
            layout.addWidget(listing)
            buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
            edit=buttons.addButton("Edit selected",QDialogButtonBox.ButtonRole.AcceptRole)
            edit.setEnabled(bool(rows))
            buttons.rejected.connect(d.reject)
            buttons.accepted.connect(d.accept)
            listing.itemDoubleClicked.connect(lambda _:d.accept())
            layout.addWidget(buttons)
            if d.exec()!=QDialog.DialogCode.Accepted or listing.currentRow()<0:
                return
            row=rows[listing.currentRow()]
            self.edit_event_dialog(entry,raw,row)
        self.guarded(run)

    def edit_event_dialog(self,entry,raw,row):
        _,kind,n,args,x,y=row
        d=MapForm(self,f"{kind} #{n}","Text IDs and argument counts cannot be changed. Review any scripted movement after relocating an event.")
        widgets=[d.number("X",x,0,min(entry.width*2-1,251) if self.retail else entry.width*2-1),
                 d.number("Y",y,0,min(entry.height*2-1,251) if self.retail else entry.height*2-1)]
        choices=safe_choices(self.source,entry,row) if self.retail else {}
        if self.retail:
            for i in range(2,len(args)):
                label=EVENT_FIELDS[kind][i]
                widgets.append(d.choice(label,[*choices[i],args[i]],args[i]) if i in choices else d.text(label,args[i],label=="Text ID"))
        else:
            d.text("Event data",args[2],True)
        if d.run():
            values=[str(w.value()) if isinstance(w,QSpinBox) else w.currentText() if isinstance(w,QComboBox) else w.text().strip() for w in widgets]
            self.commit_plan("Edit event",event_edit_plan(self.source,entry,raw,row[0],values))

    def add_event_dialog(self):
        if not self.retail or not self.prepare_source_edit():
            return
        e=self.current().doc.entry
        def run():
            d=MapForm(self,"Add event","NPCs and signs get a dummy text script. Trainer and item placeholders are inert until configured in source. Warps must target an existing destination warp.")
            kind=d.choice("Type",["NPC","Sign","Warp","Trainer","Item"])
            px,py=self.current().focus_event or (0,0)
            x=d.number("X",px,0,min(e.width*2-1,251))
            y=d.number("Y",py,0,min(e.height*2-1,251))
            target=d.choice("Warp destination",sorted(self.source.entries),e.name)
            warp=d.number("Destination warp",1,1,255)
            def toggle():
                target.setEnabled(kind.currentText()=="Warp")
                warp.setEnabled(kind.currentText()=="Warp")
            kind.currentTextChanged.connect(toggle)
            toggle()
            if d.run():
                self.commit_plan("Add event",add_event_plan(self.source,e,kind.currentText(),x.value(),y.value(),target.currentText(),warp.value()))
        self.guarded(run)

    def preview_map_data(self,name,cache):
        if name not in cache:
            from .qt_map_workspace import pixmap
            page=self.current()
            entry=self.source.entries[name]
            if page and page.doc.entry.name==name:
                cache[name]=(entry,bytes(page.doc.data),page.blocks)
            else:
                images,_=self.source.blocks(entry,page.stage.currentText(),page.weather.currentText())
                data=entry.path.read_bytes()
                if len(data)!=entry.width*entry.height:
                    raise ValueError("Map size changed.")
                cache[name]=(entry,data,[pixmap(im) for im in images])
            if len(cache)>8:
                cache.pop(next(iter(cache)))
        return cache[name]

    def link_warps_dialog(self):
        if not self.retail or not self.prepare_source_edit():
            return
        e=self.current().doc.entry
        def run():
            targets=sorted(set(self.source.entries)-{e.name})
            if not targets:
                raise ValueError("No other maps.")
            d=MapForm(self,"Link reciprocal warps","Creates a new warp on each map without renumbering existing events. Coordinates use 16-pixel event squares.")
            px,py=self.current().focus_event or (0,0)
            ax=d.number("Source X",px,0,min(e.width*2-1,251))
            ay=d.number("Source Y",py,0,min(e.height*2-1,251))
            target=d.choice("Destination map",targets)
            bx=d.number("Destination X",0,0,251)
            by=d.number("Destination Y",0,0,251)
            cache={}
            source_view,target_view=MapPreview(),MapPreview()
            d.form.addRow("Source (click tile)",source_view)
            d.form.addRow("Destination (click tile)",target_view)
            d.resize(650,700)
            try:
                source_view.set_map(*self.preview_map_data(e.name,cache))
            except ERRORS as exc:
                source_view.clear(str(exc))
            def mark():
                source_view.set_marker(ax.value(),ay.value())
                target_view.set_marker(bx.value(),by.value())
            def limits():
                t=self.source.entries[target.currentText()]
                bx.setMaximum(min(t.width*2-1,251))
                by.setMaximum(min(t.height*2-1,251))
                try:
                    target_view.set_map(*self.preview_map_data(t.name,cache))
                except ERRORS as exc:
                    target_view.clear(str(exc))
                mark()
            source_view.picked.connect(lambda x,y:(ax.setValue(x),ay.setValue(y)))
            target_view.picked.connect(lambda x,y:(bx.setValue(x),by.setValue(y)))
            for field in (ax,ay,bx,by):
                field.valueChanged.connect(mark)
            target.currentTextChanged.connect(limits)
            limits()
            if d.run():
                changes,a,b=reciprocal_warp_plan(self.source.root,e.name,(ax.value(),ay.value()),target.currentText(),(bx.value(),by.value()))
                self.commit_plan("Link warps",changes,f"{e.name} warp {a} ↔ {target.currentText()} warp {b}")
        self.guarded(run)

    def world_connections_dialog(self):
        if not self.retail or not self.source.entries:
            return
        from .qt_world_connections import WorldDialog
        def run():
            dialog=WorldDialog(self)
            if dialog.exec() and dialog.chosen in self.source.entries:
                page=self.open_map(dialog.chosen)
                if dialog.edit and page and page.doc.entry.name==dialog.chosen:
                    self.connections_dialog()
        self.guarded(run)

    def connections_dialog(self):
        if not self.retail or not self.prepare_source_edit():
            return
        e=self.current().doc.entry
        def run():
            header=ConnectionHeader(e.header)
            targets=sorted(set(self.source.entries)-{e.name})
            if not targets:
                raise ValueError("No other maps.")
            d=MapForm(self,"Map connections","Connections update both map headers. The source and neighbour must have the same tileset and overlapping edges.")
            direction=d.choice("Edge",DIRECTIONS)
            target=d.choice("Neighbour",targets)
            offset=d.number("Offset (blocks)",0,-63,63)
            remove=d.check("Remove existing connection")
            preview=ConnectionPreview()
            d.form.addRow("Alignment preview",preview)
            legend=QLabel("Blue: current map · Amber: neighbour")
            d.form.addRow(legend)
            cache={}
            d.resize(650,580)
            def redraw():
                try:
                    preview.set_maps(self.preview_map_data(e.name,cache),
                                     self.preview_map_data(target.currentText(),cache),
                                     direction.currentText(),offset.value())
                except ERRORS as exc:
                    preview.clear(str(exc))
            def load():
                old=header.connections.get(direction.currentText())
                if old:
                    target.setCurrentText(old[0])
                    offset.setValue(old[2])
                else:
                    remove.setChecked(False)
                remove.setEnabled(bool(old))
                redraw()
            direction.currentTextChanged.connect(load)
            target.currentTextChanged.connect(redraw)
            offset.valueChanged.connect(redraw)
            load()
            if d.run():
                chosen=direction.currentText()
                neighbour=header.connections[chosen][0] if remove.isChecked() else target.currentText()
                changes=connection_plan(self.source.root,e.name,chosen,neighbour,offset.value(),remove.isChecked())
                self.commit_plan("Edit connections",changes)
        self.guarded(run)

    def resize_dialog(self):
        if not self.retail or not self.prepare_source_edit():
            return
        page=self.current()
        e=page.doc.entry
        def run():
            if page.doc.aliases:
                raise ValueError("Shared layouts cannot be resized.")
            capacity,border=resize_limits(self.source.root)
            d=MapForm(self,"Resize "+e.name,"Positive values expand; negative values crop. Event positions and reciprocal connections are checked. Script coordinates are not rewritten.")
            fields=[d.number(direction,0,-126,126) for direction in ("West","East","North","South")]
            fill=d.number("Fill block",page.doc.brush,0,page.doc.count-1)
            info=QLabel()
            info.setWordWrap(True)
            d.form.addRow("New dimensions",info)
            preview=QLabel()
            preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
            d.form.addRow("Preview",preview)
            def update():
                button=d.buttons.button(QDialogButtonBox.StandardButton.Ok)
                button.setEnabled(False)
                try:
                    offsets=[f.value() for f in fields]
                    data,w,h=resize_blocks(page.doc.saved,e.width,e.height,*offsets,fill.value(),capacity,border)
                    size=(w+2*border)*(h+2*border)
                    info.setText(f"{w} × {h} blocks · {size:,} / {capacity:,} bytes")
                    scale=max(1,min(32,320//w,240//h))
                    image=QPixmap(w*scale,h*scale)
                    image.fill(QColor("#df39bc"))
                    blocks=[b.scaled(scale,scale) for b in page.blocks]
                    painter=QPainter(image)
                    try:
                        for i,b in enumerate(data):
                            if b<len(blocks):
                                painter.drawPixmap(i%w*scale,i//w*scale,blocks[b])
                    finally:
                        painter.end()
                    preview.setPixmap(image)
                    button.setEnabled(any(offsets))
                except ValueError as exc:
                    preview.clear()
                    info.setText(str(exc))
            for f in [*fields,fill]:
                f.valueChanged.connect(update)
            update()
            if d.run():
                changes,warnings=map_resize_plan(self.source,e,page.doc.saved,*[f.value() for f in fields],fill.value())
                self.commit_plan("Resize map",changes,"\n".join(warnings))
        self.guarded(run)

    def properties_dialog(self):
        if not self.retail or not self.prepare_source_edit():
            return
        e=self.current().doc.entry
        def run():
            header=ConnectionHeader(e.header)
            _,_,_,m=border_row(e)
            d=MapForm(self,"Map properties","Changing tileset reinterprets existing block IDs. Check the entire map and its scripts afterwards.")
            ts=d.choice("Tileset",[header.tileset,*available_tilesets(self.source)],header.tileset)
            border=d.number("Border block",int(m[2].replace("$","0x"),0),0,255)
            music=None
            try:
                *_,current=song_row(self.source,e)
                music=d.choice("Music",[current,*map_music_choices(self.source.root)],current)
            except ERRORS:
                d.text("Music","Unsupported table — unchanged",True)
            if d.run():
                self.commit_plan("Update map properties",properties_plan(self.source,e,ts.currentText(),border.value(),music.currentText() if music else None))
        self.guarded(run)

    def encounters_dialog(self):
        if not self.prepare_source_edit():
            return
        def run():
            from .encounters import EncounterSource
            entry=self.current().doc.entry
            src=EncounterSource(self.source.root)
            name=entry.constant
            if name not in src.maps:
                raise ValueError("Map is not registered in the encounter table.")
            sections=src.sections(name)
            existing=src.maps[name]
            shared=src.shared(name)
            d=MapForm(self,"Wild encounters — "+entry.name,
                      "Shared by: "+", ".join(shared) if len(shared)>1 else "Edit the current map's existing encounter table.")
            options=[s[0] for s in sections if not (existing and existing[3].startswith("Nothing"))]
            if not existing or (not src.spaceworld and (existing[3].startswith("Nothing") or len(shared)>1)):
                options.append("New independent table")
            if not options:
                raise ValueError("No supported encounter sections.")
            action=d.choice("Table",options)
            if not d.run():
                return
            if action.currentText()=="New independent table":
                create=MapForm(self,"Create encounters","Assigns a separate wild table to this map; shared tables remain unchanged.")
                species=create.choice("Initial Pokémon",src.species)
                if create.run():
                    self.commit_plan("Create encounter table",src.create_plan(name,species.currentText()))
                return
            section=next(s for s in sections if s[0]==action.currentText())
            rows=src.rows(section)
            form=MapForm(self,entry.name+" — "+section[0],
                         "Rate is a source byte (0–255), or a percentage for prototype rates. Existing conditional versions are preserved.")
            rates=[form.text("Rate "+str(i+1),r) for i,r in enumerate(section[3])]
            fields=[]
            for i,row in enumerate(rows):
                level=form.text(f"Slot {i+1} level"+(" · "+row[4] if row[4] else ""),row[2])
                mon=form.choice("Pokémon",[*src.species,row[3]],row[3])
                fields.append((level,mon))
            if form.run():
                plan=src.save_plan(section,[w.text().strip() for w in rates],rows,
                                   [(l.text().strip(),m.currentText()) for l,m in fields])
                self.commit_plan("Save encounters",plan,
                                 "Shared by: "+", ".join(shared) if len(shared)>1 else "")
        self.guarded(run)

    def palette_slots_dialog(self):
        if not self.retail or self.source.profile!="attributes" or not self.prepare_source_edit():
            return
        def run():
            # Import only when the optional Lost Horizons module is installed.
            from .games.lost_horizons.map_palettes import PaletteLibrary,PaletteSlots,resolve_colors
            page=self.current()
            e=page.doc.entry
            library=PaletteLibrary(self.source.root)
            slots=PaletteSlots(library,e.tileset,e.name)
            d=MapForm(self,"Map palette slots",
                      f"{library.count} source palettes · 8 hardware slots. Shared tilesets: "+", ".join(slots.shared))
            options=[library.label(i) for i in range(library.count)]
            fields=[d.choice(f"BG {i}",options,options[n]) for i,n in enumerate(slots.ids)]
            preview=QLabel()
            preview.setWordWrap(True)
            d.form.addRow("Palette colours",preview)
            map_preview=MapPreview()
            map_preview.setMinimumSize(300,220)
            d.form.addRow("Current map",map_preview)
            sample=QLabel()
            sample.setAlignment(Qt.AlignmentFlag.AlignCenter)
            d.form.addRow("Selected block",sample)
            d.resize(720,780)
            def update():
                button=d.buttons.button(QDialogButtonBox.StandardButton.Ok)
                button.setEnabled(False)
                try:
                    from .qt_map_workspace import pixmap
                    colors,description=resolve_colors(library,slots,page.stage.currentText(),e.name,[w.currentIndex() for w in fields])
                    preview.setText(description+"<br>"+"".join("".join(f'<span style="background-color:#{r:02x}{g:02x}{b:02x};">　　</span>' for r,g,b in p)+"<br>" for p in colors))
                    images,note=self.source.blocks(e,page.stage.currentText(),page.weather.currentText(),
                                                    palette_override=(colors,description))
                    blocks=[pixmap(image) for image in images]
                    map_preview.set_map(e,bytes(page.doc.data),blocks)
                    sample.setPixmap(blocks[page.doc.brush].scaled(96,96))
                    map_preview.setToolTip(note)
                    button.setEnabled(True)
                except ERRORS as exc:
                    preview.setText(str(exc))
                    sample.clear()
                    map_preview.clear(str(exc))
            timer=QTimer(d)
            timer.setSingleShot(True)
            timer.setInterval(80)
            timer.timeout.connect(update)
            def schedule(*_):
                d.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(False)
                timer.start()
            for w in fields:
                w.currentIndexChanged.connect(schedule)
            update()
            if d.run():
                self.commit_plan("Save palette slots",{slots.path:(slots.raw,slots.replacement([w.currentIndex() for w in fields]))},
                                 "Affects all maps using: "+", ".join(slots.shared))
        self.guarded(run)

    def new_map_dialog(self):
        self.create_dialog(False)

    def new_outdoor_dialog(self):
        self.create_dialog(True)

    def create_dialog(self,outdoor):
        operation="region2_outdoor_plan" if outdoor else "create_map_plan"
        if not self.retail or not map_operation_allowed(self.source.root,operation) or not self.prepare_source_edit(False):
            return
        def run():
            root,game=self.source.root,self.source.game
            d=MapForm(self,"New outdoor map" if outdoor else "New interior map","Adds a registered map without entrance or exit warps. Existing map IDs are preserved.")
            name=d.text("Map name","NewOutdoor" if outdoor else "NewInterior")
            constant=d.text("Map constant","NEW_OUTDOOR" if outdoor else "NEW_INTERIOR")
            w=d.number("Width (blocks)",5,1,127)
            h=d.number("Height (blocks)",4,1,127)
            ts=d.choice("Tileset",available_tilesets(self.source))
            fill=d.number("Fill block",0,0,255)
            border=d.number("Border block",0,0,255)
            music=d.choice("Music",map_music_choices(root))
            if outdoor:
                display=d.text("Display name","NEW MAP")
                x=d.number("Town map X",0,0,15)
                y=d.number("Town map Y",0,0,15)
                sprites=d.choice("Sprite set",game.outdoor_sprite_sets(root))
            else:
                location=d.choice("Town map location",list(game.indoor_locations(root)))
            if d.run():
                common=(root,name.text().strip(),constant.text().strip(),w.value(),h.value(),ts.currentText(),fill.value(),border.value(),music.currentText())
                index,changes=game.region2_outdoor_plan(*common,display.text().strip(),x.value(),y.value(),sprites.currentText()) if outdoor else game.create_map_plan(*common,location.currentText())
                self.commit_plan("Create map",changes,f"New map ID: ${index:02X}",name.text().strip())
        self.guarded(run)

    def duplicate_dialog(self):
        if not self.retail or not map_operation_allowed(self.source.root,"duplicate_map_plan") or not self.prepare_source_edit():
            return
        def run():
            root,game=self.source.root,self.source.game
            e=self.current().doc.entry
            src=map_source_settings(root,e.name)
            d=MapForm(self,"Duplicate "+e.name,"Copies layout, border and music. Active warps, trainers, items and original scripts are not copied.")
            name=d.text("New map name",e.name+"Copy")
            constant=d.text("New constant",e.constant+"_COPY")
            copy=d.check("Copy ordinary NPCs and signs")
            if src["outdoor"]:
                display=d.text("Display name","NEW MAP")
                x=d.number("Town map X",src["x"],0,15)
                y=d.number("Town map Y",src["y"],0,15)
                sprites=d.choice("Sprite set",game.outdoor_sprite_sets(root),src["sprites"])
            else:
                loc=d.choice("Town map location",list(game.indoor_locations(root)))
            if d.run():
                common=(root,e.name,name.text().strip(),constant.text().strip())
                index,changes=game.duplicate_map_plan(*common,None,copy.isChecked(),display.text().strip(),x.value(),y.value(),sprites.currentText()) if src["outdoor"] else game.duplicate_map_plan(*common,loc.currentText(),copy.isChecked())
                self.commit_plan("Duplicate map",changes,f"New map ID: ${index:02X}",name.text().strip())
        self.guarded(run)

    def delete_dialog(self):
        if not self.retail or not map_operation_allowed(self.source.root,"delete_map_plan") or not self.prepare_source_edit():
            return
        def run():
            e=self.current().doc.entry
            changes=self.source.game.delete_map_plan(self.source.root,e.name)
            self.commit_plan("Delete "+e.name,changes,"Existing game saves may still reference this map.")
        self.guarded(run)
