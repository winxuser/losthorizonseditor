"""Scrollable regional view of literal map connections, with map navigation."""
from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor,QPen,QPixmap,QPainter,QBrush,QFontMetrics
from PySide6.QtWidgets import (QDialog,QComboBox,QGraphicsScene,QGraphicsView,QGraphicsItem,
    QGraphicsRectItem,QGraphicsPixmapItem,QGraphicsSimpleTextItem,QHBoxLayout,QVBoxLayout,
    QLabel,QPushButton,QDialogButtonBox,QPlainTextEdit)

from .world_connections import WorldConnections


class WorldView(QGraphicsView):
    def __init__(self,scene):
        super().__init__(scene)
        self.setDragMode(self.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(self.ViewportAnchor.AnchorUnderMouse)

    def wheelEvent(self,event):
        factor=1.2 if event.angleDelta().y()>0 else 1/1.2
        scale=self.transform().m11()*factor
        if .001<=scale<=12:
            self.scale(factor,factor)
        event.accept()


class WorldDialog(QDialog):
    def __init__(self,workspace):
        super().__init__(workspace)
        self.workspace=workspace
        self.source=workspace.source
        self.model=WorldConnections(self.source.entries)
        self.chosen=None
        self.edit=False
        self.setWindowTitle("World connections")
        self.resize(1150,780)
        layout=QVBoxLayout(self)
        controls=QHBoxLayout()
        self.anchor=QComboBox()
        self.anchor.setEditable(True)
        self.anchor.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.anchor.addItems(sorted(self.source.entries))
        self.anchor.completer().setFilterMode(Qt.MatchFlag.MatchContains)
        self.stage=QComboBox()
        self.stage.addItems(self.source.stages() or ["DMG grayscale"])
        page=workspace.current()
        if page:
            self.anchor.setCurrentText(page.doc.entry.name)
            self.stage.setCurrentText(page.stage.currentText())
        elif self.source.entries:
            self.anchor.setCurrentText(max(self.source.entries,key=lambda n:len(self.model.layout(n)[0])))
        fit=QPushButton("Fit")
        fit.clicked.connect(self.fit)
        controls.addWidget(QLabel("Connected area"))
        controls.addWidget(self.anchor,1)
        controls.addWidget(QLabel("Preview"))
        controls.addWidget(self.stage)
        controls.addWidget(fit)
        layout.addLayout(controls)
        self.summary=QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.scene=QGraphicsScene(self)
        self.view=WorldView(self.scene)
        layout.addWidget(self.view,1)
        self.warnings=QPlainTextEdit()
        self.warnings.setReadOnly(True)
        self.warnings.setMaximumHeight(100)
        layout.addWidget(self.warnings)
        self.buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.open_button=self.buttons.addButton("Open selected map",QDialogButtonBox.ButtonRole.ActionRole)
        self.edit_button=self.buttons.addButton("Edit selected map connections…",QDialogButtonBox.ButtonRole.ActionRole)
        self.open_button.clicked.connect(lambda:self.choose(False))
        self.edit_button.clicked.connect(lambda:self.choose(True))
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.scene.selectionChanged.connect(self.update_selection)
        self.anchor.currentTextChanged.connect(self.rebuild)
        self.stage.currentTextChanged.connect(self.rebuild)
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.render_next)
        self.pending=[]
        self.items={}
        self.rebuild()

    def rebuild(self,*_):
        name=self.anchor.currentText()
        if name not in self.source.entries:
            self.summary.setText("Choose a registered map.")
            self.open_button.setEnabled(False)
            self.edit_button.setEnabled(False)
            return
        self.timer.stop()
        self.items={}
        self.scene.clear()
        positions,warnings=self.model.layout(name)
        self.warnings.setPlainText("\n".join(warnings) if warnings else "No conflicting geometry detected in this connected area.")
        self.summary.setText(f"{len(positions)} connected maps · {len(warnings)} findings · Scroll to zoom; drag empty space to pan. Saved source, not town-map coordinates.")
        for map_name,(x,y) in positions.items():
            entry=self.source.entries[map_name]
            rect=QRectF(0,0,entry.width*12,entry.height*12)
            item=QGraphicsRectItem(rect)
            item.setPos(x*12,y*12)
            item.setPen(QPen(QColor("#5ec6ff"),1.5))
            item.setBrush(QBrush(Qt.BrushStyle.NoBrush))
            item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
            item.setData(0,map_name)
            item.setToolTip(f"{map_name} · {entry.width} × {entry.height} blocks")
            self.scene.addItem(item)
            image=QGraphicsPixmapItem(item)
            image.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            image.setFlag(QGraphicsItem.GraphicsItemFlag.ItemStacksBehindParent,True)
            placeholder=QPixmap(entry.width*12,entry.height*12)
            placeholder.fill(QColor("#48576a"))
            image.setPixmap(placeholder)
            label=QGraphicsSimpleTextItem(map_name,item)
            label.setText(QFontMetrics(label.font()).elidedText(map_name,Qt.TextElideMode.ElideRight,max(0,int(rect.width()-4))))
            label.setBrush(QBrush(QColor("#ffffff")))
            label.setPen(QPen(QColor("#202631"),.4))
            label.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            label.setPos(2,2)
            label.setZValue(2)
            self.items[map_name]=(item,image)
        self.items[name][0].setSelected(True)
        self.pending=list(positions)
        self.scene.setSceneRect(self.scene.itemsBoundingRect().adjusted(-15,-15,15,15))
        self.fit()
        self.timer.start(0)
        self.update_selection()

    def render_next(self):
        if not self.pending:
            self.timer.stop()
            return
        name=self.pending.pop(0)
        entry=self.source.entries[name]
        item,picture=self.items[name]
        try:
            from .qt_map_workspace import pixmap
            data=entry.path.read_bytes()
            if len(data)!=entry.width*entry.height:
                raise ValueError("Layout changed since opening.")
            blocks,_=self.source.blocks(entry,self.stage.currentText(),"Clear")
            small=[pixmap(im).scaled(12,12) for im in blocks]
            result=QPixmap(entry.width*12,entry.height*12)
            result.fill(QColor("#df39bc"))
            painter=QPainter(result)
            try:
                for i,b in enumerate(data):
                    if b<len(small):
                        painter.drawPixmap(i%entry.width*12,i//entry.width*12,small[b])
            finally:
                painter.end()
            picture.setPixmap(result)
        except (OSError,ValueError,KeyError,IndexError,TypeError) as exc:
            item.setToolTip(name+" · Preview unavailable: "+str(exc))

    def showEvent(self,event):
        super().showEvent(event)
        QTimer.singleShot(0,self.fit)

    def fit(self):
        if self.scene.items():
            self.view.fitInView(self.scene.sceneRect(),Qt.AspectRatioMode.KeepAspectRatio)

    def update_selection(self):
        selected=self.scene.selectedItems()
        if len(selected)==1:
            self.chosen=selected[0].data(0)
        else:
            self.chosen=None
        for name,(item,_) in self.items.items():
            item.setPen(QPen(QColor("#ffca57" if item.isSelected() else "#5ec6ff"),2 if item.isSelected() else 1))
        self.open_button.setEnabled(self.chosen in self.source.entries)
        self.edit_button.setEnabled(self.chosen in self.model.headers)

    def choose(self,edit):
        if self.chosen:
            self.edit=edit
            self.accept()

    def done(self,result):
        self.timer.stop()
        super().done(result)
