"""Background project scan with filterable, navigable findings."""
from collections import Counter

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, Signal
from PySide6.QtWidgets import (QComboBox,QDialog,QDialogButtonBox,QHBoxLayout,
    QLabel,QLineEdit,QPushButton,QTableWidget,QTableWidgetItem,QVBoxLayout,QHeaderView,
    QAbstractItemView)

from .map_validation import validate_maps
from .map_workspace_data import native_source


class ScanSignals(QObject):
    finished=Signal(object,str)


class Scan(QRunnable):
    def __init__(self,root,profile):
        super().__init__()
        self.root,self.profile=root,profile
        self.signals=ScanSignals()

    def run(self):
        try:
            source=native_source(self.root,self.profile)
            result=validate_maps(source)
        except Exception as exc:
            self.signals.finished.emit(None,str(exc))
        else:
            self.signals.finished.emit(result,"")


class ValidationDialog(QDialog):
    def __init__(self,parent,source):
        super().__init__(parent)
        self.setWindowTitle("Validate map project")
        self.resize(950,520)
        self.selected=None
        self.issues=[]
        self.visible=[]
        self.names=set(source.entries)
        layout=QVBoxLayout(self)
        self.summary=QLabel("Scanning saved source files… Unsaved map edits are not included.")
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        controls=QHBoxLayout()
        self.filter=QComboBox()
        self.filter.addItems(["All findings","Error","Warning","Unverified"])
        self.search=QLineEdit()
        self.search.setPlaceholderText("Filter maps or findings")
        controls.addWidget(self.filter)
        controls.addWidget(self.search,1)
        layout.addLayout(controls)
        self.table=QTableWidget(0,4)
        self.table.setHorizontalHeaderLabels(["Severity","Map","Check","Detail"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3,QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table,1)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.open_button=QPushButton("Open map")
        self.open_button.setEnabled(False)
        buttons.addButton(self.open_button,QDialogButtonBox.ButtonRole.ActionRole)
        buttons.rejected.connect(self.reject)
        self.open_button.clicked.connect(self.open_map)
        layout.addWidget(buttons)
        self.filter.currentTextChanged.connect(self.populate)
        self.search.textChanged.connect(self.populate)
        self.table.itemSelectionChanged.connect(self.update_selection)
        self.table.cellDoubleClicked.connect(lambda *_:self.open_map())
        self.scan=Scan(source.root,source.profile)
        self.scan.signals.finished.connect(self.scan_finished)
        QThreadPool.globalInstance().start(self.scan)

    def scan_finished(self,result,error):
        if error:
            self.summary.setText("Scan incomplete: "+error)
            return
        count,self.issues=result
        totals=Counter(i.severity for i in self.issues)
        self.summary.setText(f"{count} maps scanned · {totals['Error']} errors · {totals['Warning']} warnings · "
                             f"{totals['Unverified']} unverified. Saved source only; not a ROM build check.")
        self.populate()

    def populate(self,*_):
        severity=self.filter.currentText()
        query=self.search.text().casefold()
        self.visible=[i for i in self.issues if (severity=="All findings" or i.severity==severity)
                      and query in f"{i.map_name} {i.check} {i.detail}".casefold()]
        self.table.setRowCount(len(self.visible))
        for row,issue in enumerate(self.visible):
            for col,value in enumerate((issue.severity,issue.map_name,issue.check,issue.detail)):
                item=QTableWidgetItem(value)
                item.setToolTip(value)
                self.table.setItem(row,col,item)
        self.table.clearSelection()
        self.update_selection()

    def update_selection(self):
        row=self.table.currentRow()
        self.open_button.setEnabled(bool(self.table.selectedItems()) and 0<=row<len(self.visible)
                                    and self.visible[row].map_name in self.names)

    def open_map(self):
        if self.open_button.isEnabled():
            self.selected=self.visible[self.table.currentRow()]
            self.accept()
