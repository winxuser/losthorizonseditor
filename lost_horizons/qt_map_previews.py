"""Small source-backed map previews for native navigation and connection tools."""
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QLabel, QWidget

from .map_workspace_tools import connection_positions


class MapPreview(QWidget):
    picked=Signal(int,int)

    def __init__(self,parent=None):
        super().__init__(parent)
        self.setMinimumSize(220,145)
        self.entry=None
        self.data=b""
        self.blocks=[]
        self.marker=None
        self.error="No preview"
        self.map_rect=QRectF()

    def set_map(self,entry,data,blocks):
        self.entry,self.data,self.blocks=entry,data,blocks
        self.error=""
        self.update()

    def clear(self,message):
        self.entry=None
        self.error=message
        self.map_rect=QRectF()
        self.update()

    def set_marker(self,x,y):
        self.marker=(x,y)
        self.update()

    def paintEvent(self,event):
        p=QPainter(self)
        p.fillRect(self.rect_for_widget(),self.palette().base())
        if not self.entry:
            p.setPen(self.palette().text().color())
            p.drawText(self.rect_for_widget(),int(Qt.AlignmentFlag.AlignCenter)|int(Qt.TextFlag.TextWordWrap),self.error)
            return
        e=self.entry
        scale=min((self.width()-8)/e.width,(self.height()-8)/e.height)
        r=QRectF((self.width()-e.width*scale)/2,(self.height()-e.height*scale)/2,e.width*scale,e.height*scale)
        self.map_rect=r
        draw_map(p,e,self.data,self.blocks,r)
        if self.marker is not None:
            x,y=self.marker
            p.setPen(QPen(QColor("#ffca57"),2))
            p.drawRect(QRectF(r.x()+x*scale/2,r.y()+y*scale/2,scale/2,scale/2))

    def rect_for_widget(self):
        return QRectF(0,0,self.width(),self.height())

    def mousePressEvent(self,event):
        if self.entry and event.button()==Qt.MouseButton.LeftButton and self.map_rect.contains(event.position()):
            r=self.map_rect
            x=int((event.position().x()-r.x())/r.width()*self.entry.width*2)
            y=int((event.position().y()-r.y())/r.height()*self.entry.height*2)
            if 0<=x<self.entry.width*2 and 0<=y<self.entry.height*2:
                self.picked.emit(x,y)


def draw_map(p,entry,data,blocks,rect):
    sx,sy=rect.width()/entry.width,rect.height()/entry.height
    for i,b in enumerate(data):
        cell=QRectF(rect.x()+(i%entry.width)*sx,rect.y()+(i//entry.width)*sy,sx,sy)
        if b<len(blocks):
            block=blocks[b]
            p.drawPixmap(cell,block,QRectF(block.rect()))
        else:
            p.fillRect(cell,QColor("#df39bc"))


class ConnectionPreview(QWidget):
    def __init__(self,parent=None):
        super().__init__(parent)
        self.setMinimumSize(310,230)
        self.maps=None
        self.direction="north"
        self.offset=0
        self.message="Choose a neighbour"
        self.setToolTip("Blue outline: current map. Amber outline: neighbour. Layout preview only.")

    def set_maps(self,a,b,direction,offset):
        self.maps=(a,b)
        self.direction,self.offset=direction,offset
        self.update()

    def clear(self,message):
        self.maps=None
        self.message=message
        self.update()

    def paintEvent(self,event):
        p=QPainter(self)
        p.fillRect(self.rect(),self.palette().base())
        if not self.maps:
            p.setPen(self.palette().text().color())
            p.drawText(self.rect(),int(Qt.AlignmentFlag.AlignCenter)|int(Qt.TextFlag.TextWordWrap),self.message)
            return
        a,b=self.maps
        e,f=a[0],b[0]
        ap,bp=connection_positions((e.width,e.height),(f.width,f.height),self.direction,self.offset)
        w=max(ap[0]+e.width,bp[0]+f.width)
        h=max(ap[1]+e.height,bp[1]+f.height)
        scale=min((self.width()-12)/w,(self.height()-12)/h)
        left,top=(self.width()-w*scale)/2,(self.height()-h*scale)/2
        for (entry,data,blocks),(x,y),color in ((a,ap,"#42c8ff"),(b,bp,"#ffca57")):
            r=QRectF(left+x*scale,top+y*scale,entry.width*scale,entry.height*scale)
            draw_map(p,entry,data,blocks,r)
            p.setPen(QPen(QColor(color),2))
            p.drawRect(r)


class MiniMap(MapPreview):
    """Overview with a block-coordinate viewport indicator."""

    def __init__(self,parent=None):
        super().__init__(parent)
        self.visible_rect=QRectF()
        self.setToolTip("Click the map to navigate. The outline marks the visible canvas.")

    def set_viewport(self,rect):
        self.visible_rect=rect
        self.update()

    def paintEvent(self,event):
        super().paintEvent(event)
        if not self.entry or self.map_rect.isEmpty():
            return
        r=self.map_rect
        view=self.visible_rect.intersected(QRectF(0,0,self.entry.width,self.entry.height))
        if view.isEmpty():
            return
        sx,sy=r.width()/self.entry.width,r.height()/self.entry.height
        p=QPainter(self)
        box=QRectF(r.x()+view.x()*sx,r.y()+view.y()*sy,view.width()*sx,view.height()*sy)
        p.setPen(QPen(QColor("#222222"),3))
        p.drawRect(box)
        p.setPen(QPen(QColor("#ffca57"),1.5))
        p.drawRect(box)
