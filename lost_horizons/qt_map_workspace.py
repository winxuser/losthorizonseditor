"""Native Qt map editing workspace. Source writes are handled by map documents."""
from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDockWidget, QGraphicsItem, QGraphicsScene,
    QGraphicsView, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QMessageBox, QPlainTextEdit, QTabWidget,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget, QToolButton, QMenu,
)

from .map_workspace_data import MapDocument, literal_events, save_documents


def pixmap(image):
    image = image.convert("RGBA")
    return QPixmap.fromImage(QImage(image.tobytes(), image.width, image.height,
                                  image.width * 4, QImage.Format.Format_RGBA8888).copy())


class MapItem(QGraphicsItem):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.setFlag(self.GraphicsItemFlag.ItemUsesExtendedStyleOption)

    def boundingRect(self):
        e = self.page.doc.entry
        return QRectF(0, 0, e.width*32, e.height*32)

    def paint(self, painter, option, widget=None):
        page = self.page
        e = page.doc.entry
        rect = option.exposedRect.intersected(self.boundingRect())
        for y in range(max(0, int(rect.top()//32)), min(e.height, int(rect.bottom()//32)+1)):
            for x in range(max(0, int(rect.left()//32)), min(e.width, int(rect.right()//32)+1)):
                b = page.doc.data[y*e.width+x]
                if b < len(page.blocks):
                    painter.drawPixmap(x*32, y*32, page.blocks[b])
                else:
                    painter.fillRect(x*32, y*32, 32, 32, QColor("#df39bc"))
                if page.layers["Grid"].isChecked():
                    painter.setPen(QPen(QColor(0,0,0,90), 0))
                    painter.drawRect(x*32, y*32, 32, 32)
        for event in page.events:
            label, color = {"warp_event":("Warps","#ffca57"), "bg_event":("Signs","#42c8ff"),
                            "object_event":("NPCs","#f67f92")}[event.kind]
            if page.layers[label].isChecked():
                box = QRectF(event.x*16+1, event.y*16+1, 14,14)
                if self.boundingRect().contains(box):
                    painter.setPen(QPen(QColor(color), 2))
                    painter.drawRect(box)
        if page.layers["Connections"].isChecked():
            painter.setPen(QPen(QColor("#4bdac1"), 3))
            w,h = e.width*32,e.height*32
            edges = {"north":(0,2,w,2), "south":(0,h-2,w,h-2),
                     "west":(2,0,2,h), "east":(w-2,0,w-2,h)}
            for direction in page.connections:
                if direction.lower() in edges:
                    painter.drawLine(*edges[direction.lower()])
        if page.layers["Player"].isChecked() and page.player_image is not None:
            x,y = page.player_position
            painter.drawPixmap(x*16,y*16,page.player_image)


class MapView(QGraphicsView):
    def __init__(self,page):
        self.page = page
        self.scene = QGraphicsScene()
        super().__init__(self.scene)
        self.item = MapItem(page)
        self.scene.addItem(self.item)
        self.scene.setSceneRect(self.item.boundingRect())
        self.setMouseTracking(True)
        self.setTransformationAnchor(self.ViewportAnchor.AnchorUnderMouse)
        self.last = None

    def cell(self,event,size=32):
        point = self.mapToScene(event.position().toPoint())
        return int(point.x()//size), int(point.y()//size)

    def mousePressEvent(self,event):
        p = self.page
        x,y = self.cell(event)
        e = p.doc.entry
        inside = 0<=x<e.width and 0<=y<e.height
        if event.button()==Qt.MouseButton.RightButton:
            if inside:
                p.pick(p.doc.data[y*e.width+x])
            return
        if event.button()==Qt.MouseButton.LeftButton and inside:
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                p.player_position = self.cell(event,16)
                self.item.update()
                return
            if p.mode.currentText()=="Fill":
                p.doc.fill(x,y)
                p.refresh()
                return
            if p.mode.currentText()=="Paint":
                if p.doc.begin():
                    self.last = (x,y)
                    p.doc.paint(x,y)
                    p.refresh()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self,event):
        x,y = self.cell(event)
        p = self.page
        e = p.doc.entry
        inside = 0<=x<e.width and 0<=y<e.height
        if self.last is not None:
            if not event.buttons() & Qt.MouseButton.LeftButton:
                self.finish()
            elif inside:
                px,py = self.last
                steps = max(abs(x-px),abs(y-py),1)
                for i in range(1,steps+1):
                    p.doc.paint(round(px+(x-px)*i/steps),round(py+(y-py)*i/steps))
                self.last = (x,y)
                p.refresh()
        if inside:
            ex,ey = self.cell(event,16)
            events = [f"{v.kind}: {v.text}" for v in p.events if (v.x,v.y)==(ex,ey)]
            p.hover.setText(f"Block ({x}, {y}) · ID {p.doc.data[y*e.width+x]:02X} · Event tile ({ex}, {ey})"
                            +(" · "+" | ".join(events) if events else ""))
        if self.last is None:
            super().mouseMoveEvent(event)

    def finish(self):
        if self.last is not None:
            self.last = None
            self.page.doc.finish()
            self.page.refresh()

    def mouseReleaseEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton and self.last is not None:
            self.finish()
            return
        super().mouseReleaseEvent(event)


class MapPage(QWidget):
    changed = Signal()
    preview_changed = Signal()
    brush_changed = Signal(int)

    def __init__(self,doc):
        super().__init__()
        self.doc = doc
        self.events,self.event_note = literal_events(doc.entry.events)
        self.details,self.connections = doc.source.metadata(doc.entry)
        self.blocks = []
        self.player_image = None
        self.player_position = (doc.entry.width,doc.entry.height)
        self.layers = {}
        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        self.mode = QComboBox()
        self.mode.addItems(["Paint","Fill","Pan"])
        self.zoom = QComboBox()
        self.zoom.addItems(["50%","100%","150%","200%","300%","400%"])
        self.zoom.setCurrentText("200%")
        self.stage = QComboBox()
        self.stage.addItems(doc.source.stages() or ["DMG grayscale"])
        self.weather = QComboBox()
        self.weather.addItems(list(dict.fromkeys(["Clear",*doc.source.weather()])))
        for label,control in (("Tool",self.mode),("Zoom",self.zoom)):
            controls.addWidget(QLabel(label))
            controls.addWidget(control)
        controls.addStretch()
        layout.addLayout(controls)
        previews = QHBoxLayout()
        self.stage.setMaximumWidth(230)
        self.weather.setMaximumWidth(180)
        for label,control in (("Preview",self.stage),("Weather",self.weather)):
            if control is self.weather and control.count()==1:
                control.hide()
                continue
            previews.addWidget(QLabel(label))
            previews.addWidget(control,1)
        previews.addStretch()
        layout.addLayout(previews)
        layers = QHBoxLayout()
        for name in ("Grid","Warps","Signs","NPCs","Connections","Player"):
            checkbox = QCheckBox(name)
            checkbox.setChecked(name in ("Warps","Signs","NPCs","Connections"))
            self.layers[name] = checkbox
            checkbox.toggled.connect(self.layer_changed)
            layers.addWidget(checkbox)
        layers.addStretch()
        layout.addLayout(layers)
        self.note = QLabel()
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self.view = MapView(self)
        layout.addWidget(self.view,1)
        self.hover = QLabel("Right-click to sample a block. Shift-click to position the preview player.")
        self.hover.setWordWrap(True)
        layout.addWidget(self.hover)
        self.zoom.currentTextChanged.connect(self.set_zoom)
        self.mode.currentTextChanged.connect(self.set_mode)
        self.stage.currentTextChanged.connect(self.reload_preview)
        self.weather.currentTextChanged.connect(self.reload_preview)
        self.set_zoom(self.zoom.currentText())
        self.reload_preview(initial=True)
        if doc.read_only:
            self.mode.setCurrentText("Pan")
            self.mode.setEnabled(False)

    def set_zoom(self,value):
        factor = int(value.rstrip("%"))/100
        self.view.resetTransform()
        self.view.scale(factor,factor)

    def set_mode(self,mode):
        self.view.finish()
        self.view.setDragMode(self.view.DragMode.ScrollHandDrag if mode=="Pan" else self.view.DragMode.NoDrag)

    def layer_changed(self,*_):
        self.view.item.update()

    def reload_preview(self,*_,initial=False):
        try:
            images,note = self.doc.source.blocks(self.doc.entry,self.stage.currentText(),self.weather.currentText())
            if not images:
                raise ValueError("No blocks found for this tileset.")
            self.blocks = [pixmap(image) for image in images]
            self.doc.count = len(self.blocks)
            self.doc.brush = min(self.doc.brush,self.doc.count-1)
        except (OSError,ValueError,KeyError,IndexError,TypeError) as exc:
            if initial:
                raise
            self.note.setText("Preview could not be changed: "+str(exc)+" (previous graphics retained)")
            return
        self.player_image = None
        try:
            image,player_note = self.doc.source.player(self.doc.entry,self.stage.currentText())
            self.player_image = pixmap(image)
            self.layers["Player"].setToolTip(player_note)
        except (OSError,ValueError,KeyError,IndexError,TypeError,AttributeError,StopIteration) as exc:
            self.layers["Player"].setToolTip(str(exc))
        self.layers["Player"].setEnabled(self.player_image is not None)
        self.note.setText(note+(" · Read-only: incompatible shared map layout." if self.doc.read_only else ""))
        self.view.item.update()
        self.preview_changed.emit()

    def pick(self,b):
        if 0<=b<self.doc.count:
            self.doc.brush = b
            self.brush_changed.emit(b)

    def refresh(self):
        self.view.item.update()
        self.changed.emit()


class MapWorkspace(QMainWindow):
    saved = Signal()
    legacy_requested = Signal()

    def __init__(self,source):
        super().__init__()
        self.setWindowFlags(Qt.WindowType.Widget)
        self.source = source
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.tabCloseRequested.connect(self.close_map)
        self.tabs.currentChanged.connect(self.current_changed)
        self.setCentralWidget(self.tabs)
        self.actions = {}
        toolbar = self.addToolBar("Map tools")
        toolbar.setMovable(False)
        for label,callback,shortcut in (
            ("Save map",self.save_current,"Ctrl+S"),("Save all",self.save_all,"Ctrl+Shift+S"),
            ("Undo",self.undo,"Ctrl+Z"),("Redo",self.redo,"Ctrl+Y"),
        ):
            action = toolbar.addAction(label,callback)
            action.setShortcut(shortcut)
            action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            self.actions[label] = action
        toolbar.addSeparator()
        toolbar.addAction("Legacy map tools…",self.legacy_requested.emit)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter maps")
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.itemClicked.connect(self.select_map)
        explorer = QWidget()
        layout = QVBoxLayout(explorer)
        layout.addWidget(self.search)
        layout.addWidget(self.tree,1)
        self.search.textChanged.connect(self.populate_tree)
        self.palette = QListWidget()
        self.palette.setViewMode(QListWidget.ViewMode.IconMode)
        self.palette.setIconSize(QSize(48,48))
        self.palette.setGridSize(QSize(62,76))
        self.palette.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.palette.setMovement(QListWidget.Movement.Static)
        self.palette.currentRowChanged.connect(self.select_brush)
        self.properties = QPlainTextEdit()
        self.properties.setReadOnly(True)
        self.docks = [
            self.add_dock("Map explorer",explorer,Qt.DockWidgetArea.LeftDockWidgetArea),
            self.add_dock("Blocks",self.palette,Qt.DockWidgetArea.RightDockWidgetArea),
            self.add_dock("Map properties",self.properties,Qt.DockWidgetArea.RightDockWidgetArea),
        ]
        self.splitDockWidget(self.docks[1],self.docks[2],Qt.Orientation.Vertical)
        self.resizeDocks([self.docks[0],self.docks[1]],[210,230],Qt.Orientation.Horizontal)
        self.resizeDocks(self.docks[1:],[350,200],Qt.Orientation.Vertical)
        dock_button = QToolButton()
        dock_button.setText("Panels")
        menu = QMenu(dock_button)
        for dock in self.docks:
            menu.addAction(dock.toggleViewAction())
        dock_button.setMenu(menu)
        dock_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        toolbar.addWidget(dock_button)
        self.populate_tree()
        self.current_changed()

    def add_dock(self,title,widget,side):
        dock = QDockWidget(title,self)
        dock.setObjectName(title.replace(" ",""))
        dock.setWidget(widget)
        self.addDockWidget(side,dock)
        return dock

    def populate_tree(self,*_):
        self.tree.clear()
        query = self.search.text().casefold()
        groups = {}
        for e in sorted(self.source.entries.values(),key=lambda e:(e.group or "",e.category,e.name.casefold())):
            if query not in f"{e.name} {e.constant} {e.group or ''} {e.category}".casefold():
                continue
            parent = self.tree.invisibleRootItem()
            if e.group:
                key = (e.group,)
                if key not in groups:
                    groups[key] = QTreeWidgetItem(parent,[e.group.removeprefix("MAPGROUP_").replace("_"," ").title()])
                parent = groups[key]
            key = (e.group,e.category)
            if key not in groups:
                groups[key] = QTreeWidgetItem(parent,[e.category])
            item = QTreeWidgetItem(groups[key],[e.name])
            item.setData(0,Qt.ItemDataRole.UserRole,e.name)
            item.setToolTip(0,f"{e.constant} · {e.width} × {e.height} blocks · {e.tileset}")
        self.tree.expandAll()

    def select_map(self,item,column):
        name = item.data(0,Qt.ItemDataRole.UserRole)
        if name:
            self.open_map(name)

    def open_map(self,name):
        e = self.source.entries[name]
        for page in self.pages():
            if page.doc.entry.path==e.path:
                self.tabs.setCurrentWidget(page)
                if page.doc.entry.name!=name:
                    self.statusBar().showMessage(f"{name} shares the open layout with {page.doc.entry.name}",7000)
                return page
        try:
            page = MapPage(MapDocument(self.source,e))
        except (OSError,ValueError,KeyError,IndexError,TypeError) as exc:
            QMessageBox.warning(self,"Open map",f"{name}: {exc}")
            return None
        page.changed.connect(self.update_state)
        page.preview_changed.connect(self.current_changed)
        page.brush_changed.connect(self.palette.setCurrentRow)
        self.tabs.addTab(page,name)
        self.tabs.setCurrentWidget(page)
        return page

    def pages(self):
        return [self.tabs.widget(i) for i in range(self.tabs.count())]

    def current(self):
        return self.tabs.currentWidget()

    def current_changed(self,*_):
        page = self.current()
        self.palette.blockSignals(True)
        self.palette.clear()
        if page:
            for i,block in enumerate(page.blocks):
                item = QListWidgetItem(QIcon(block),f"${i:02X}")
                item.setToolTip(f"Block {i} (0x{i:02X})")
                self.palette.addItem(item)
            self.palette.setCurrentRow(page.doc.brush)
        self.palette.blockSignals(False)
        self.update_state()

    def select_brush(self,index):
        if self.current() and index>=0:
            self.current().pick(index)

    def update_state(self):
        page = self.current()
        for i,p in enumerate(self.pages()):
            self.tabs.setTabText(i,p.doc.entry.name+(" *" if p.doc.dirty else ""))
        self.actions["Save map"].setEnabled(bool(page and page.doc.dirty))
        self.actions["Save all"].setEnabled(any(p.doc.dirty for p in self.pages()))
        self.actions["Undo"].setEnabled(bool(page and page.doc.undo))
        self.actions["Redo"].setEnabled(bool(page and page.doc.redo))
        if not page:
            self.properties.setPlainText("Select a map in the explorer.")
            return
        doc,e = page.doc,page.doc.entry
        invalid = sum(b>=doc.count for b in doc.data)
        lines = [e.name,e.constant,f"{e.width} × {e.height} blocks · {e.width*2} × {e.height*2} event tiles",
                 f"Tileset: {e.tileset}",f"Block IDs used: {len(set(doc.data))} / {doc.count} available",
                 f"Tileset blocks allocated: {doc.count} / 256 byte IDs",
                 f"Invalid block references: {invalid}"]
        if doc.aliases:
            lines.append("Shared layout: "+", ".join(doc.aliases))
        lines.extend(f"{k}: {v}" for k,v in page.details.items() if v is not None)
        for kind,label in (("warp_event","Warps"),("bg_event","Signs"),("object_event","Objects")):
            lines.append(f"{label}: {sum(v.kind==kind for v in page.events)}")
        lines.extend(f"{d.title()}: {target}" for d,target in page.connections.items())
        if page.event_note:
            lines.append(page.event_note)
        lines.append("\n"+str(e.path.relative_to(self.source.root)))
        lines.append("\nRead-only properties and event overlays. Use legacy tools for advanced editing.")
        self.properties.setPlainText("\n".join(lines))

    def undo(self):
        if self.current():
            self.current().view.finish()
            self.current().doc.history()
            self.current().refresh()

    def redo(self):
        if self.current():
            self.current().view.finish()
            self.current().doc.history(True)
            self.current().refresh()

    def save(self,pages):
        for p in pages:
            p.view.finish()
        docs = [p.doc for p in pages if p.doc.dirty]
        shared = [d.entry.name+": "+", ".join(d.aliases) for d in docs if d.aliases]
        if shared and QMessageBox.question(self,"Shared map layouts",
                "Saving also changes these maps:\n"+"\n".join(shared),
                QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel)!=QMessageBox.StandardButton.Ok:
            return False
        if not docs:
            return True
        try:
            changed = save_documents(self.source,docs)
        except (OSError,ValueError,KeyError,IndexError,TypeError) as exc:
            QMessageBox.warning(self,"Save map",str(exc))
            return False
        self.update_state()
        if changed:
            self.saved.emit()
            self.statusBar().showMessage("Map layouts saved to source.",5000)
        return True

    def save_current(self):
        return self.save([self.current()]) if self.current() else True

    def save_all(self):
        return self.save(self.pages())

    def confirm_close(self,pages):
        for p in pages:
            p.view.finish()
        dirty = [p for p in pages if p.doc.dirty]
        if not dirty:
            return True
        answer = QMessageBox.question(self,"Unsaved maps","Save changes to "+", ".join(p.doc.entry.name for p in dirty)+"?",
                    QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel)
        if answer==QMessageBox.StandardButton.Save:
            return self.save(dirty)
        return answer==QMessageBox.StandardButton.Discard

    def confirm_close_all(self):
        return self.confirm_close(self.pages())

    def close_map(self,index):
        page = self.tabs.widget(index)
        if page and self.confirm_close([page]):
            self.tabs.removeTab(index)
            page.deleteLater()
            self.update_state()
