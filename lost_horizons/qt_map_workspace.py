"""Native Qt map editing workspace. Source writes are handled by map documents."""
from collections import Counter

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDockWidget, QGraphicsItem, QGraphicsScene,
    QGraphicsView, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QMessageBox, QPlainTextEdit, QTabWidget,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget, QToolButton, QMenu, QPushButton,
)

from .map_workspace_data import MapDocument, RetailMapSource, literal_events, save_documents
from .qt_map_tools import MapTools, MapForm
from .qt_map_previews import MiniMap
from .map_workspace_tools import warp_destination, move_event_plan
from .tilesets import Collision, walk_edge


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
                if page.collision is not None and page.collision_mode.currentText()=="Tiles" and b<len(page.blocks):
                    tiles,allowed=page.collision
                    for i,t in enumerate(tiles[b*16:b*16+16]):
                        painter.fillRect(x*32+(i%4)*8,y*32+(i//4)*8,8,8,
                                         QColor(40,200,95,100) if t in allowed else QColor(225,45,55,115))
                if page.collision is not None and page.collision_mode.currentText()=="Walking":
                    tiles,allowed=page.collision
                    for tx,ty in ((0,1),(2,1),(0,3),(2,3)):
                        cx,cy=x*32+tx*8+4,y*32+ty*8+4
                        for dx,dy in ((1,0),(-1,0),(0,1),(0,-1)):
                            result=walk_edge(page.doc.data,e.width,e.height,tiles,allowed,x*4+tx,y*4+ty,dx,dy)
                            painter.setPen(QPen(QColor("#aaa" if result is None else "#2be879" if result else "#ff5252"),1.5))
                            ex,ey=cx+dx*7,cy+dy*7
                            painter.drawLine(cx+dx*2,cy+dy*2,ex,ey)
                            painter.drawLine(ex,ey,ex-dx*3-dy*2,ey-dy*3+dx*2)
                            painter.drawLine(ex,ey,ex-dx*3+dy*2,ey-dy*3-dx*2)
                if page.layers["Grid"].isChecked():
                    painter.setPen(QPen(QColor(0,0,0,90), 0))
                    painter.drawRect(x*32, y*32, 32, 32)
        for i, event in enumerate(page.events):
            if page.layers["Sprites"].isChecked() and i in page.npc_images:
                box = QRectF(event.x*16, event.y*16,16,16)
                if self.boundingRect().contains(box):
                    painter.drawPixmap(event.x*16,event.y*16,page.npc_images[i])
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
        if page.focus_event is not None:
            x,y=page.focus_event
            painter.setPen(QPen(QColor("#ffffff"),2.5))
            painter.drawRect(QRectF(x*16+1,y*16+1,14,14))
        if page.cursor_cell is not None and page.mode.currentText()=="Paint" and not page.doc.read_only:
            x,y=page.cursor_cell
            n=page.brush_size.currentData()
            x0,y0=max(0,x-(n-1)//2),max(0,y-(n-1)//2)
            x1,y1=min(e.width,x+n//2+1),min(e.height,y+n//2+1)
            painter.setPen(QPen(QColor("#ffca57"),1.5,Qt.PenStyle.DashLine))
            painter.drawRect(QRectF(x0*32+1,y0*32+1,(x1-x0)*32-2,(y1-y0)*32-2))
        if page.selection:
            x,y,w,h=page.selection
            painter.setPen(QPen(QColor("#ffca57"),2))
            painter.drawRect(QRectF(x*32+1,y*32+1,w*32-2,h*32-2))
        if page.layers["Player"].isChecked() and page.player_image is not None:
            x,y = page.player_position
            painter.drawPixmap(x*16,y*16,page.player_image)


class MapView(QGraphicsView):
    viewport_changed = Signal()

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
        self.anchor = None
        self.horizontalScrollBar().valueChanged.connect(self.viewport_changed)
        self.verticalScrollBar().valueChanged.connect(self.viewport_changed)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.viewport_changed.emit()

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
            if p.mode.currentText()=="Select":
                self.anchor=(x,y)
                p.selection=(x,y,1,1)
                p.refresh()
                return
            if p.mode.currentText()=="Paste":
                p.paste_requested.emit(x,y)
                return
            if p.mode.currentText() in ("Events","Move event"):
                p.event_requested.emit(self.cell(event,16))
                return
            if p.mode.currentText()=="Fill":
                p.doc.fill(x,y)
                p.refresh()
                return
            if p.mode.currentText()=="Paint":
                if p.doc.begin():
                    self.last = (x,y)
                    self.paint_at(x,y)
                return
        super().mousePressEvent(event)

    def paint_at(self,x,y):
        rect=self.page.doc.brush_rectangle(x,y,self.page.brush_size.currentData())
        if rect:
            x,y,w,h=rect
            self.item.update(QRectF(x*32,y*32,w*32,h*32).adjusted(-32,-32,32,32))

    def set_cursor(self,cell):
        old=self.page.cursor_cell
        if old==cell:
            return
        self.page.cursor_cell=cell
        size=self.page.brush_size.currentData()
        for point in (old,cell):
            if point is not None:
                x,y=point
                self.item.update(QRectF((x-size)*32,(y-size)*32,(size*2+1)*32,(size*2+1)*32))

    def leaveEvent(self,event):
        self.set_cursor(None)
        super().leaveEvent(event)

    def wheelEvent(self,event):
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier and event.angleDelta().y():
            zoom=self.page.zoom
            step=1 if event.angleDelta().y()>0 else -1
            zoom.setCurrentIndex(max(0,min(zoom.count()-1,zoom.currentIndex()+step)))
            event.accept()
            return
        super().wheelEvent(event)

    def mouseMoveEvent(self,event):
        x,y = self.cell(event)
        p = self.page
        e = p.doc.entry
        inside = 0<=x<e.width and 0<=y<e.height
        self.set_cursor((x,y) if inside else None)
        if self.anchor is not None and event.buttons() & Qt.MouseButton.LeftButton:
            ax,ay=self.anchor
            x,y=max(0,min(x,e.width-1)),max(0,min(y,e.height-1))
            p.selection=(min(ax,x),min(ay,y),abs(x-ax)+1,abs(y-ay)+1)
            self.item.update()
        if self.last is not None:
            if not event.buttons() & Qt.MouseButton.LeftButton:
                self.finish()
            elif inside:
                px,py = self.last
                steps = max(abs(x-px),abs(y-py),1)
                for i in range(1,steps+1):
                    self.paint_at(round(px+(x-px)*i/steps),round(py+(y-py)*i/steps))
                self.last = (x,y)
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
        if event.button()==Qt.MouseButton.LeftButton and self.anchor is not None:
            self.anchor=None
            self.page.refresh()
            return
        if event.button()==Qt.MouseButton.LeftButton and self.last is not None:
            self.finish()
            return
        super().mouseReleaseEvent(event)


class MapPage(QWidget):
    changed = Signal()
    preview_changed = Signal()
    brush_changed = Signal(int)
    event_requested = Signal(object)
    paste_requested = Signal(int,int)

    def __init__(self,doc):
        super().__init__()
        self.doc = doc
        self.load_metadata()
        self.blocks = []
        self.selection = None
        self.cursor_cell = None
        self.focus_event = None
        self.collision = None
        if isinstance(doc.source,RetailMapSource):
            try:
                self.collision=(doc.source.block_document(doc.entry).t,Collision(doc.source.root,doc.entry.tileset).tiles)
            except (OSError,ValueError,KeyError,IndexError):
                pass
        self.player_image = None
        self.npc_images = {}
        self.player_position = (doc.entry.width,doc.entry.height)
        self.layers = {}
        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        self.mode = QComboBox()
        modes=["Paint","Fill","Select","Paste","Events"]
        if isinstance(doc.source,RetailMapSource) or getattr(doc.source,"profile",None)=="spaceworld_97":
            modes.append("Move event")
        self.mode.addItems([*modes,"Pan"])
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
        self.collision_mode=QComboBox()
        self.collision_mode.addItems(["Off","Tiles","Walking"])
        self.collision_mode.setEnabled(self.collision is not None)
        self.collision_mode.setToolTip("Base walking only: green allowed, red blocked, gray unknown. Scripted restrictions are not shown.")
        self.brush_size=QComboBox()
        for n in (1,2,3,4,5,8):
            self.brush_size.addItem(f"{n}×{n}",n)
        controls.addWidget(QLabel("Brush"))
        controls.addWidget(self.brush_size)
        controls.addWidget(QLabel("Collision"))
        controls.addWidget(self.collision_mode)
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
        for name in ("Grid","Warps","Signs","NPCs","Sprites","Connections","Player"):
            checkbox = QCheckBox(name)
            checkbox.setChecked(name in ("Warps","Signs","NPCs","Sprites","Connections"))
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
        self.brush_size.currentIndexChanged.connect(self.layer_changed)
        self.collision_mode.currentTextChanged.connect(self.layer_changed)
        self.zoom.currentTextChanged.connect(self.set_zoom)
        self.mode.currentTextChanged.connect(self.set_mode)
        self.stage.currentTextChanged.connect(self.reload_preview)
        self.weather.currentTextChanged.connect(self.reload_preview)
        self.set_zoom(self.zoom.currentText())
        self.reload_preview(initial=True)
        if doc.read_only:
            self.mode.setCurrentText("Pan")
            self.mode.setEnabled(False)

    def load_metadata(self):
        self.focus_event=None
        self.events,self.event_note=literal_events(self.doc.entry.events)
        self.event_snapshot=self.doc.entry.events.read_bytes() if self.doc.entry.events.is_file() else None
        self.details,self.connections=self.doc.source.metadata(self.doc.entry)

    def set_zoom(self,value):
        factor = int(value.rstrip("%"))/100
        self.view.resetTransform()
        self.view.scale(factor,factor)
        self.view.viewport_changed.emit()

    def set_mode(self,mode):
        self.view.finish()
        self.view.item.update()
        self.brush_size.setEnabled(mode=="Paint" and not self.doc.read_only)
        self.view.setDragMode(self.view.DragMode.ScrollHandDrag if mode=="Pan" else self.view.DragMode.NoDrag)
        if mode=="Move event":
            self.hover.setText("Select an event, then click an empty event tile to relocate it.")
        elif mode=="Events":
            self.hover.setText("Click a marker to select an event.")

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
        self.npc_images = {}
        try:
            loader = getattr(self.doc.source,"npc_sprites",None)
            if not loader:
                raise ValueError("No NPC sprite adapter for this module.")
            images, sprite_note = loader(self.doc.entry,self.stage.currentText(),self.events)
            self.npc_images = {i:pixmap(image) for i,image in images.items()}
        except (OSError,ValueError,KeyError,IndexError,TypeError,AttributeError,StopIteration) as exc:
            sprite_note = str(exc)
        self.layers["Sprites"].setEnabled(bool(self.npc_images))
        self.layers["Sprites"].setToolTip(sprite_note)
        self.note.setText(note+(" · Read-only: incompatible shared map layout." if self.doc.read_only else ""))
        self.view.item.update()
        self.preview_changed.emit()

    def pick(self,b):
        if 0<=b<self.doc.count:
            self.doc.brush = b
            self.brush_changed.emit(b)

    def center_event(self,x,y):
        self.focus_event=(x,y)
        self.view.centerOn(x*16+8,y*16+8)
        self.view.item.update()

    def refresh(self):
        self.view.item.update()
        self.changed.emit()


class MapWorkspace(QMainWindow,MapTools):
    saved = Signal()
    legacy_requested = Signal()

    def __init__(self,source):
        super().__init__()
        self.setWindowFlags(Qt.WindowType.Widget)
        self.source = source
        self.clip = None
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
            ("Copy",self.copy_selection,"Ctrl+C"),("Paste",self.paste_mode,"Ctrl+V"),
        ):
            action = toolbar.addAction(label,callback)
            action.setShortcut(shortcut)
            action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            self.actions[label] = action
        toolbar.addSeparator()
        self.add_map_tools(toolbar)
        toolbar.addAction("Legacy…",self.legacy_requested.emit)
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
        self.block_search=QLineEdit()
        self.block_search.setPlaceholderText("Block ID (hex)")
        self.block_filter=QComboBox()
        self.block_filter.addItems(["All blocks","Used on map","Unused on map"])
        self.block_search.textChanged.connect(self.filter_blocks)
        self.block_filter.currentIndexChanged.connect(self.filter_blocks)
        self.palette_zoom=QComboBox()
        for z in (32,48,64,96,128):
            self.palette_zoom.addItem(f"{z}px",z)
        self.palette_zoom.setCurrentIndex(1)
        self.palette_zoom.currentIndexChanged.connect(self.resize_palette)
        self.block_info=QLabel()
        block_panel=QWidget()
        block_layout=QVBoxLayout(block_panel)
        block_layout.addWidget(self.block_search)
        block_layout.addWidget(self.block_filter)
        block_layout.addWidget(self.palette_zoom)
        block_layout.addWidget(self.palette,1)
        block_layout.addWidget(self.block_info)
        self.event_list=QListWidget()
        self.event_list.currentRowChanged.connect(self.event_selected)
        self.event_list.itemDoubleClicked.connect(lambda _: self.activate_event_item())
        event_panel=QWidget()
        event_layout=QVBoxLayout(event_panel)
        event_layout.addWidget(self.event_list,1)
        event_buttons=QHBoxLayout()
        self.event_edit=QPushButton("Edit")
        self.event_edit.clicked.connect(self.edit_selected_event)
        self.event_move=QPushButton("Move")
        self.event_move.clicked.connect(self.start_move_event)
        self.event_move.setToolTip("Select an event, then click a new empty tile on the map.")
        self.event_add=QPushButton("Add…")
        self.event_add.clicked.connect(self.add_event_dialog)
        self.event_jump=QPushButton("Go to destination")
        self.event_jump.clicked.connect(self.jump_event)
        event_buttons.addWidget(self.event_edit)
        event_buttons.addWidget(self.event_move)
        event_buttons.addWidget(self.event_add)
        event_layout.addLayout(event_buttons)
        event_layout.addWidget(self.event_jump)
        self.event_details=QLabel()
        self.event_details.setWordWrap(True)
        self.event_details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        event_layout.addWidget(self.event_details)
        self.properties = QPlainTextEdit()
        self.properties.setReadOnly(True)
        self.minimap = MiniMap()
        self.minimap.picked.connect(self.navigate_minimap)
        self.docks = [
            self.add_dock("Map explorer",explorer,Qt.DockWidgetArea.LeftDockWidgetArea),
            self.add_dock("Blocks",block_panel,Qt.DockWidgetArea.RightDockWidgetArea),
            self.add_dock("Map properties",self.properties,Qt.DockWidgetArea.RightDockWidgetArea),
            self.add_dock("Events & connections",event_panel,Qt.DockWidgetArea.RightDockWidgetArea),
            self.add_dock("Minimap",self.minimap,Qt.DockWidgetArea.LeftDockWidgetArea),
        ]
        self.splitDockWidget(self.docks[0],self.docks[4],Qt.Orientation.Vertical)
        self.resizeDocks([self.docks[0],self.docks[4]],[350,170],Qt.Orientation.Vertical)
        self.splitDockWidget(self.docks[1],self.docks[2],Qt.Orientation.Vertical)
        self.resizeDocks([self.docks[0],self.docks[1]],[210,230],Qt.Orientation.Horizontal)
        self.tabifyDockWidget(self.docks[2],self.docks[3])
        self.docks[2].raise_()
        self.resizeDocks(self.docks[1:3],[350,200],Qt.Orientation.Vertical)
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
        page.view.viewport_changed.connect(self.update_minimap_view)
        page.preview_changed.connect(self.current_changed)
        page.collision_mode.currentTextChanged.connect(self.refresh_block_icons)
        page.mode.currentTextChanged.connect(self.update_event_buttons)
        page.brush_changed.connect(self.choose_palette_row)
        page.event_requested.connect(self.select_event_at)
        page.paste_requested.connect(self.paste_at)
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
                item = QListWidgetItem(QIcon(self.block_icon(page,i)),f"${i:02X}")
                item.setToolTip(f"Block {i} (0x{i:02X})")
                self.palette.addItem(item)
            self.palette.setCurrentRow(page.doc.brush)
        self.palette.blockSignals(False)
        self.rebuild_events()
        self.update_state()

    def navigate_minimap(self,x,y):
        page = self.current()
        if page:
            page.view.centerOn(x*16+8,y*16+8)
            self.update_minimap_view()

    def update_minimap_view(self,*_):
        page = self.current()
        if page:
            rect = page.view.mapToScene(page.view.viewport().rect()).boundingRect()
            self.minimap.set_viewport(QRectF(rect.x()/32,rect.y()/32,rect.width()/32,rect.height()/32))

    def update_minimap(self):
        page = self.current()
        if page:
            data = bytes(page.doc.data)
            if (self.minimap.entry != page.doc.entry or self.minimap.data != data
                    or self.minimap.blocks is not page.blocks):
                self.minimap.set_map(page.doc.entry,data,page.blocks)
            self.update_minimap_view()
        else:
            self.minimap.clear("Open a map")

    def validate_project(self):
        from .qt_map_validation import ValidationDialog
        dialog = ValidationDialog(self,self.source)
        if dialog.exec() and dialog.selected:
            issue = dialog.selected
            if issue.map_name in self.source.entries:
                page = self.open_map(issue.map_name)
                if page and page.doc.entry.name == issue.map_name and issue.position:
                    page.center_event(*issue.position)

    def block_icon(self,page,index):
        block=page.blocks[index]
        if page.collision is None or page.collision_mode.currentText()!="Tiles":
            return block
        tiles,allowed=page.collision
        result=block.copy()
        painter=QPainter(result)
        try:
            for i,t in enumerate(tiles[index*16:index*16+16]):
                painter.fillRect(i%4*8,i//4*8,8,8,
                                 QColor(40,200,95,100) if t in allowed else QColor(225,45,55,115))
        finally:
            painter.end()
        return result

    def refresh_block_icons(self,*_):
        page=self.current()
        if page:
            for i in range(min(self.palette.count(),len(page.blocks))):
                self.palette.item(i).setIcon(QIcon(self.block_icon(page,i)))
            self.filter_blocks()

    def resize_palette(self,*_):
        size=self.palette_zoom.currentData()
        self.palette.setIconSize(QSize(size,size))
        self.palette.setGridSize(QSize(size+14,size+28))

    def filter_blocks(self,*_):
        page=self.current()
        if not page:
            self.block_info.setText("")
            return
        usage=Counter(page.doc.data)
        query=self.block_search.text().strip().upper().removeprefix("0X").removeprefix("$")
        mode=self.block_filter.currentIndex()
        visible=0
        for i in range(self.palette.count()):
            item=self.palette.item(i)
            count=usage[i]
            show=(not query or query in f"{i:02X}") and (mode==0 or (count>0 if mode==1 else count==0))
            item.setHidden(not show)
            note=""
            if page.collision:
                tiles,allowed=page.collision
                row=tiles[i*16:i*16+16]
                note=f" · {sum(t in allowed for t in row)}/{len(row)} passable tiles"
            item.setToolTip(f"Block {i} (0x{i:02X}) · {count} occurrences in this map"+note)
            visible+=int(show)
        self.block_info.setText(f"{visible}/{page.doc.count} blocks · Brush ${page.doc.brush:02X}")

    def choose_palette_row(self,index):
        if 0<=index<self.palette.count():
            if self.palette.item(index).isHidden():
                self.block_search.clear()
                self.block_filter.setCurrentIndex(0)
            self.palette.setCurrentRow(index)
            self.filter_blocks()

    def rebuild_events(self):
        page=self.current()
        previous=self.event_list.currentItem()
        key=previous.data(Qt.ItemDataRole.UserRole) if previous and getattr(self,"event_page",None) is page else None
        self.event_page=page
        self.event_list.blockSignals(True)
        self.event_list.clear()
        if page:
            counts=Counter()
            for i,event in enumerate(page.events):
                counts[event.kind]+=1
                label={"warp_event":"Warp","bg_event":"Sign","object_event":"Object"}[event.kind]
                item=QListWidgetItem(f"{label} {counts[event.kind]} · ({event.x}, {event.y})")
                item.setToolTip(event.text)
                item.setData(Qt.ItemDataRole.UserRole,("event",i))
                self.event_list.addItem(item)
            for direction,target in page.connections.items():
                item=QListWidgetItem(f"{direction.title()} → {target}")
                item.setData(Qt.ItemDataRole.UserRole,("connection",target))
                self.event_list.addItem(item)
            if key:
                for i in range(self.event_list.count()):
                    if self.event_list.item(i).data(Qt.ItemDataRole.UserRole)==key:
                        self.event_list.setCurrentRow(i)
                        break
        self.event_list.blockSignals(False)
        self.update_event_buttons()

    def selected_event_key(self):
        item=self.event_list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def update_event_buttons(self,*_):
        key=self.selected_event_key()
        page=self.current()
        event=bool(page and key and key[0]=="event" and key[1]<len(page.events))
        self.event_edit.setEnabled(event and self.event_editable)
        self.event_move.setEnabled(event and self.event_editable and not page.doc.read_only)
        self.event_add.setEnabled(bool(page) and self.retail)
        self.event_move.setText("Moving…" if page and page.mode.currentText()=="Move event" else "Move")
        self.event_details.setText(page.events[key[1]].text if event else
                                   "Select an event or connection." if page else "")
        self.event_jump.setEnabled(bool(page and key and (key[0]=="connection" or
                                   (event and self.retail and page.events[key[1]].kind=="warp_event"))))

    def event_selected(self,*_):
        page=self.current()
        key=self.selected_event_key()
        if page and key and key[0]=="event" and key[1]<len(page.events):
            event=page.events[key[1]]
            page.center_event(event.x,event.y)
        self.update_event_buttons()

    def select_event_at(self,position):
        page=self.current()
        if not page:
            return
        self.docks[3].show()
        self.docks[3].raise_()
        matches=[i for i,e in enumerate(page.events) if (e.x,e.y)==position]
        if matches:
            index=self.event_list.currentRow()
            chosen=matches[(matches.index(index)+1)%len(matches)] if index in matches else matches[0]
            self.event_list.setCurrentRow(chosen)
        elif page.mode.currentText()=="Move event":
            self.move_selected_event(position)
        else:
            self.event_list.setCurrentRow(-1)
            page.center_event(*position)
            self.statusBar().showMessage("No event on this square.",3000)

    def start_move_event(self):
        page=self.current()
        if page and self.event_move.isEnabled():
            page.mode.setCurrentText("Events" if page.mode.currentText()=="Move event" else "Move event")

    def move_selected_event(self,position):
        page=self.current()
        key=self.selected_event_key()
        if not (page and self.event_editable and key and key[0]=="event" and
                0<=key[1]<len(page.events) and not page.doc.read_only):
            self.statusBar().showMessage("Select an event first.",4000)
            return
        index=key[1]
        entry=page.doc.entry
        if not self.prepare_source_edit():
            return
        def move():
            raw=entry.events.read_bytes()
            if raw!=page.event_snapshot:
                raise ValueError("Event source changed externally. Close and reopen this map.")
            changes=move_event_plan(self.source,entry,raw,index,position)
            old=page.events[index]
            if self.commit_plan("Move event",changes,
                                f"({old.x}, {old.y}) → {position}. Review scripted movements."):
                current=self.current()
                if current and current.doc.entry==entry:
                    self.event_list.setCurrentRow(index)
                    current.center_event(*position)
                    current.mode.setCurrentText("Events")
        self.guarded(move)

    def activate_event_item(self):
        key=self.selected_event_key()
        if key and key[0]=="connection":
            self.jump_event()
        else:
            self.edit_selected_event()

    def edit_selected_event(self):
        page=self.current()
        key=self.selected_event_key()
        if page and key and key[0]=="event" and key[1]<len(page.events) and self.event_editable:
            event=page.events[key[1]]
            self.events_dialog((event.x,event.y),event_index=key[1])

    def jump_event(self):
        page=self.current()
        key=self.selected_event_key()
        if not page or not key:
            return
        try:
            if key[0]=="connection":
                if key[1] not in self.source.entries:
                    raise ValueError("Connection target is not registered.")
                self.open_map(key[1])
                return
            if literal_events(page.doc.entry.events)[0]!=page.events:
                raise ValueError("Events changed externally. Reopen the map.")
            target,x,y=warp_destination(self.source,page.doc.entry,key[1])
            destination=self.open_map(target.name)
            if destination and destination.doc.entry.name==target.name:
                destination.center_event(x,y)
            elif destination:
                self.statusBar().showMessage("Close the shared-layout tab and reopen the destination map to inspect its events.",8000)
        except (OSError,ValueError,KeyError,IndexError) as exc:
            self.statusBar().showMessage(str(exc),8000)

    def replace_blocks_dialog(self):
        page=self.current()
        if not page or page.doc.read_only:
            return
        d=MapForm(self,"Replace map blocks","Replaces matching IDs in the selected area or entire current map. One Undo restores the change.")
        old=d.number("Find block ID",page.doc.brush,0,255)
        new=d.number("Replace with",page.doc.brush,0,page.doc.count-1)
        scope=d.choice("Scope",["Entire map","Selection"] if page.selection else ["Entire map"])
        if d.run():
            try:
                n=page.doc.replace_blocks(old.value(),new.value(),page.selection if scope.currentText()=="Selection" else None)
                page.refresh()
                self.statusBar().showMessage(f"Replaced {n} blocks.",5000)
            except ValueError as exc:
                QMessageBox.warning(self,"Replace blocks",str(exc))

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
        self.actions["Copy"].setEnabled(bool(page and page.selection))
        self.actions["Paste"].setEnabled(bool(page and self.clip and not page.doc.read_only))
        self.update_tools()
        self.filter_blocks()
        self.update_minimap()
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
        lines.append("\nUse Map tools to edit source properties and events.")
        self.properties.setPlainText("\n".join(lines))

    def copy_selection(self):
        page=self.current()
        if page and page.selection:
            self.clip=page.doc.copy_rectangle(*page.selection)
            self.statusBar().showMessage(f"Copied {self.clip[1]} × {self.clip[2]} blocks",4000)
            self.update_state()

    def paste_mode(self):
        if self.current() and self.clip and not self.current().doc.read_only:
            self.current().mode.setCurrentText("Paste")

    def paste_at(self,x,y):
        page=self.current()
        if page and self.clip:
            try:
                page.doc.paste_rectangle(x,y,self.clip)
            except ValueError as exc:
                QMessageBox.warning(self,"Paste blocks",str(exc))
                return
            page.refresh()

    def reload_after_plan(self,open_name=None):
        current=self.current().doc.entry.name if self.current() else None
        self.source.refresh_catalog()
        self.populate_tree()
        reopen=[]
        for page in self.pages():
            entry=self.source.entries.get(page.doc.entry.name)
            if entry!=page.doc.entry or (entry and entry.path.read_bytes()!=page.doc.saved):
                index=self.tabs.indexOf(page)
                self.tabs.removeTab(index)
                page.deleteLater()
                if entry:
                    reopen.append(entry.name)
            else:
                page.load_metadata()
                page.reload_preview()
                page.refresh()
        for name in reopen:
            self.open_map(name)
        target=open_name or current
        if target in self.source.entries:
            self.open_map(target)
        self.current_changed()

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
