"""Qt workspace preview. Source readers and writers remain in the shared toolkit."""

import sys
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QRunnable, QSettings, Qt, QThreadPool, Signal
from PySide6.QtGui import QAction, QActionGroup, QColor, QPalette
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QDialogButtonBox, QDockWidget, QFileDialog,
    QFormLayout, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMainWindow, QMessageBox, QPushButton, QTabWidget, QTableWidget, QTableWidgetItem,
    QTextEdit, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget, QAbstractItemView,
)

from .capacity import capacity_details, export_capacity, project_capacity
from .profiles import PROFILES, detect_profile, installed_adapters
from .workspace import editor_entries, validate_source_folder


def number(value):
    return "—" if value is None else str(value)


def heading(text):
    label = QLabel(text)
    label.setObjectName("heading")
    return label


class ProjectDialog(QDialog):
    def __init__(self, parent, settings, current=None):
        super().__init__(parent)
        self.settings = settings
        self.selection = None
        self.setWindowTitle("Open source project")
        self.resize(620, 200)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.game = QComboBox()
        self.game.addItem("Detect automatically", None)
        installed_adapters()
        for key, name in PROFILES.items():
            self.game.addItem(name, key)
        form.addRow("Game module", self.game)
        self.path = QLineEdit()
        browse = QPushButton("Browse…")
        browse.clicked.connect(self.browse)
        row = QHBoxLayout()
        row.addWidget(self.path, 1)
        row.addWidget(browse)
        form.addRow("Source folder", row)
        layout.addLayout(form)
        self.error = QLabel("")
        self.error.setWordWrap(True)
        layout.addWidget(self.error)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Open |
                                   QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        buttons.button(QDialogButtonBox.StandardButton.Open).setEnabled(bool(PROFILES))
        self.game.currentIndexChanged.connect(self.restore_folder)
        if current:
            self.path.setText(str(current))
        else:
            self.restore_folder()
        if not PROFILES:
            self.error.setText("No game modules are installed. Install one to open a project.")

    def restore_folder(self):
        key = self.game.currentData() or "auto"
        saved = self.settings.value("folders/" + key, "")
        if saved:
            self.path.setText(saved)

    def browse(self):
        path = QFileDialog.getExistingDirectory(self, "Choose disassembly folder",
                                                self.path.text() or str(Path.home()))
        if path:
            self.path.setText(path)

    def accept(self):
        try:
            if not self.path.text().strip():
                raise ValueError("Choose a source folder.")
            root = Path(self.path.text()).expanduser().resolve()
            profile = self.game.currentData() or detect_profile(root)
            validate_source_folder(root, profile)
        except (OSError, ValueError, KeyError) as exc:
            self.error.setText(str(exc))
            return
        self.selection = root, profile
        super().accept()


class ScanSignals(QObject):
    done = Signal(int, object, str)


class CapacityScan(QRunnable):
    def __init__(self, generation, root, report):
        super().__init__()
        self.generation, self.root, self.report = generation, root, report
        self.signals = ScanSignals()

    def run(self):
        try:
            rows = project_capacity(self.root, self.report)
        except Exception as exc:
            self.signals.done.emit(self.generation, [], str(exc))
        else:
            self.signals.done.emit(self.generation, rows, "")


class CapacityPage(QWidget):
    def __init__(self, workspace):
        super().__init__()
        self.workspace = workspace
        self.rows = []
        self.filtered = []
        layout = QVBoxLayout(self)
        layout.addWidget(heading("Engine capacity"))
        tools = QHBoxLayout()
        self.category = QComboBox()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter resources")
        self.states = QComboBox()
        self.states.addItems(["All statuses", "Needs attention", "Numeric ceilings", "Unknown ceilings", "Candidates"])
        self.states.currentIndexChanged.connect(self.populate)
        self.category.currentIndexChanged.connect(self.populate)
        self.search.textChanged.connect(self.populate)
        for name, callback in (("Refresh", workspace.scan), ("Open RGBDS .map…", workspace.choose_report),
                               ("Clear report", workspace.clear_report), ("Export CSV…", self.export)):
            button = QPushButton(name)
            button.clicked.connect(callback)
            tools.addWidget(button)
        tools.addStretch()
        layout.addLayout(tools)
        filters = QHBoxLayout()
        filters.addWidget(self.category)
        filters.addWidget(self.states)
        filters.addWidget(self.search, 1)
        layout.addLayout(filters)
        self.report_label = QLabel()
        self.report_label.setWordWrap(True)
        layout.addWidget(self.report_label)
        self.table = QTableWidget(0, 11)
        self.table.setHorizontalHeaderLabels(
            ["Area", "Resource", "Used", "Allocated", "Ceiling", "Room", "Load %", "Largest gap", "Candidates", "Reserved", "Status"])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().hide()
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setSortingEnabled(True)
        self.table.itemSelectionChanged.connect(self.show_details)
        layout.addWidget(self.table, 1)
        self.details = QTextEdit()
        self.details.setReadOnly(True)
        self.details.setMaximumHeight(150)
        layout.addWidget(self.details)
        self.status = QLabel()
        layout.addWidget(self.status)
        layout.addWidget(QLabel("Saved source only. Candidate IDs and numeric ceilings do not guarantee safe expansion."))

    def set_rows(self, rows, error=""):
        self.rows = rows
        self.error = error
        previous = self.category.currentText()
        self.category.blockSignals(True)
        self.category.clear()
        self.category.addItems(["All areas", *sorted({row.category for row in rows})])
        self.category.setCurrentIndex(max(0, self.category.findText(previous)))
        self.category.blockSignals(False)
        report = self.workspace.report
        if report:
            try:
                from datetime import datetime
                timestamp = datetime.fromtimestamp(report.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
                self.report_label.setText(f"Link report: {report} · modified {timestamp} (may be stale)")
            except OSError:
                self.report_label.setText(f"Link report unavailable: {report}")
        else:
            self.report_label.setText("No link report — ROM/RAM usage is unverified.")
        self.populate()

    def populate(self, *_):
        category, query = self.category.currentText(), self.search.text().casefold()
        mode = self.states.currentText()
        attention = {"Near limit", "At limit", "Over limit", "Invalid references", "Scan incomplete"}
        self.filtered = [row for row in self.rows
                         if (category == "All areas" or row.category == category)
                         and query in (row.category+" "+row.name+" "+row.state+" "+row.source).casefold()
                         and (mode == "All statuses"
                              or mode == "Needs attention" and row.state in attention
                              or mode == "Numeric ceilings" and row.limit is not None
                              or mode == "Unknown ceilings" and row.limit is None
                              or mode == "Candidates" and bool(row.candidates))]
        self.table.blockSignals(True)
        self.table.setSortingEnabled(False)
        self.table.clearContents()
        self.table.setRowCount(len(self.filtered))
        for index, row in enumerate(self.filtered):
            load = round(row.utilization,1) if row.utilization is not None else None
            values = (row.category,row.name,row.used,row.allocated,row.limit,row.headroom,load,
                      row.largest_free,len(row.candidates),len(row.reserved),row.state)
            for column, value in enumerate(values):
                item = QTableWidgetItem()
                item.setData(Qt.ItemDataRole.DisplayRole, value if value is not None else "—")
                item.setData(Qt.ItemDataRole.UserRole, index)
                if 2 <= column <= 9:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if column == 10 and row.state in attention:
                    item.setForeground(QColor("#ff9995" if self.workspace.theme=="dark" else "#a62b27")
                                       if row.state in ("Over limit","Invalid references") else
                                       QColor("#eac279" if self.workspace.theme=="dark" else "#855500"))
                item.setToolTip(f"{row.unit} · {row.basis}")
                self.table.setItem(index,column,item)
        self.table.setSortingEnabled(True)
        self.table.blockSignals(False)
        self.details.clear()
        if self.filtered:
            self.table.selectRow(0)
            self.show_details()
        self.status.setText(self.error or f"{len(self.filtered)} of {len(self.rows)} records · "
                            f"{sum(row.state in attention for row in self.filtered)} need attention")

    def show_details(self):
        item = self.table.item(self.table.currentRow(),0)
        if item is not None:
            index = item.data(Qt.ItemDataRole.UserRole)
            self.details.setPlainText(capacity_details(self.filtered[index]))

    def export(self):
        if not self.filtered:
            return
        path,_ = QFileDialog.getSaveFileName(self,"Export displayed capacity records",
                                            str(Path.home()/"engine-capacity.csv"),"CSV (*.csv)")
        if path:
            try:
                export_capacity(path,self.filtered)
            except OSError as exc:
                QMessageBox.warning(self,"Capacity export",str(exc))
            else:
                self.workspace.statusBar().showMessage(f"Exported {len(self.filtered)} records",5000)


class Overview(QWidget):
    def __init__(self, workspace):
        super().__init__()
        self.workspace = workspace
        layout = QVBoxLayout(self)
        self.title = heading("Open a disassembly")
        layout.addWidget(self.title)
        self.path = QLabel("Choose a project to see the available editors and engine limits.")
        self.path.setWordWrap(True)
        self.path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.path)
        actions = QHBoxLayout()
        open_button = QPushButton("Open project…")
        open_button.clicked.connect(workspace.open_dialog)
        actions.addWidget(open_button)
        self.refresh = QPushButton("Refresh source")
        self.refresh.clicked.connect(workspace.scan)
        actions.addWidget(self.refresh)
        actions.addStretch()
        layout.addLayout(actions)
        cards = QGridLayout()
        self.metrics = {}
        for i, (key, title) in enumerate((
            ("resources", "Resources scanned"), ("unknown", "Unverified / incomplete"),
            ("near", "Near / at ceiling"), ("over", "Over ceiling / invalid"),
        )):
            card = QFrame()
            card.setObjectName("metricCard")
            column = QVBoxLayout(card)
            column.addWidget(QLabel(title))
            value = QLabel("—")
            value.setObjectName("metricValue")
            column.addWidget(value)
            self.metrics[key] = value
            cards.addWidget(card, i // 2, i % 2)
        layout.addLayout(cards)
        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.resources = QTableWidget(0, 6)
        self.resources.setHorizontalHeaderLabels(["Resource", "Used", "Allocated", "Ceiling", "Room", "Candidates"])
        self.resources.verticalHeader().hide()
        self.resources.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.resources.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.resources.setAlternatingRowColors(True)
        self.resources.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.resources.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.resources, 1)
        self.resources.hide()
        self.capacity = QPushButton("Inspect engine capacity")
        self.capacity.clicked.connect(lambda: workspace.open_editor("capacity"))
        layout.addWidget(self.capacity, alignment=Qt.AlignmentFlag.AlignLeft)
        self.refresh.setEnabled(False)
        self.capacity.setEnabled(False)

    def set_project(self, root, profile):
        self.title.setText(PROFILES[profile] if root else "Open a disassembly")
        self.path.setText(str(root) if root else "Choose a project to get started.")
        self.refresh.setEnabled(bool(root))
        self.capacity.setEnabled(bool(root))
        self.set_rows([], "")

    def set_rows(self, rows, error):
        values = (len(rows), sum(row.limit is None or bool(row.issue) for row in rows),
                  sum(row.state in ("Near limit", "At limit") for row in rows),
                  sum(row.state in ("Over limit","Invalid references") for row in rows))
        for label, value in zip(self.metrics.values(), values):
            label.setText(str(value) if rows else "—")
        self.summary.setText(error or (f"{len(rows)} capacity records from saved source."
                                     if rows else ""))
        # Show actual source counts, rather than a guessed universal engine limit.
        selected = []
        for category in ("Pokémon", "Maps", "Tilesets", "Sprites", "Palettes", "Moves", "Items", "Map runtime", "Build memory"):
            matches = [row for row in rows if row.category == category and row.used is not None]
            if category in ("Maps","Build memory"):
                selected.extend(matches)
            elif matches:
                selected.append(matches[0])
        self.resources.setRowCount(len(selected))
        for i, row in enumerate(selected):
            for j, value in enumerate((row.name, number(row.used), number(row.allocated), number(row.limit), number(row.headroom), str(len(row.candidates)))):
                item = QTableWidgetItem(value)
                if j:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.resources.setItem(i, j, item)
        self.resources.setVisible(bool(selected))


class Workspace(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings("Lost Horizons Dev", "Studio Qt")
        self.root = None
        self.profile = None
        self.report = None
        self.rows = []
        self.error = ""
        self.generation = 0
        self.jobs = {}
        self.process = None
        self.process_output = ""
        self.legacy_page = None
        self.setWindowTitle("Lost Horizons Studio — Qt preview")
        self.resize(1280, 790)
        self.setMinimumSize(850, 550)
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.setCentralWidget(self.tabs)
        self.overview = Overview(self)
        self.tabs.addTab(self.overview, "Overview")
        self.tabs.tabBar().setTabButton(0, self.tabs.tabBar().ButtonPosition.RightSide, None)
        self.capacity_page = None
        self.map_page = None
        self.nav = QTreeWidget()
        self.nav.setHeaderHidden(True)
        self.nav.setIndentation(14)
        self.nav.itemActivated.connect(self.navigate)
        self.dock = QDockWidget("Project explorer", self)
        self.dock.setObjectName("projectExplorer")
        self.dock.setWidget(self.nav)
        self.dock.setMinimumWidth(225)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.dock)
        self.make_menus()
        self.rebuild_navigation()
        self.apply_theme(self.settings.value("theme", "dark"))
        geometry = self.settings.value("geometry")
        if geometry:
            self.restoreGeometry(geometry)
        state = self.settings.value("state")
        if state:
            self.restoreState(state)
        self.statusBar().showMessage("No project open")

    def make_menus(self):
        file = self.menuBar().addMenu("&File")
        self.open_action = file.addAction("Open project…", self.open_dialog, "Ctrl+O")
        self.recent_menu = file.addMenu("Recent projects")
        self.update_recent()
        self.close_action = file.addAction("Close project", self.close_project)
        file.addSeparator()
        file.addAction("Exit", self.close, "Ctrl+Q")
        view = self.menuBar().addMenu("&View")
        view.addAction(self.dock.toggleViewAction())
        self.scan_action = view.addAction("Refresh source", self.scan, "F5")
        themes = view.addMenu("Theme")
        group = QActionGroup(self)
        group.setExclusive(True)
        self.theme_actions = {}
        for theme in ("light", "dark"):
            action = QAction(theme.capitalize(), self, checkable=True)
            group.addAction(action)
            themes.addAction(action)
            action.triggered.connect(lambda checked=False, theme=theme: self.apply_theme(theme))
            self.theme_actions[theme] = action

    def apply_theme(self, theme):
        theme = theme if theme in ("light", "dark") else "dark"
        self.theme = theme
        self.theme_actions[theme].setChecked(True)
        self.settings.setValue("theme", theme)
        app = QApplication.instance()
        app.setStyle("Fusion")
        if theme == "dark":
            bg, panel, ink, field, accent, border = (
                "#202631", "#2c3543", "#e6eaf0", "#242c38", "#55c7ad", "#465367")
        else:
            bg, panel, ink, field, accent, border = (
                "#f2f4f7", "#ffffff", "#202631", "#ffffff", "#16786a", "#c9d1dc")
        palette = QPalette()
        for role, color in (
            (QPalette.ColorRole.Window, bg), (QPalette.ColorRole.WindowText, ink),
            (QPalette.ColorRole.Base, field), (QPalette.ColorRole.AlternateBase, panel),
            (QPalette.ColorRole.Text, ink), (QPalette.ColorRole.Button, panel),
            (QPalette.ColorRole.ButtonText, ink), (QPalette.ColorRole.Highlight, accent),
            (QPalette.ColorRole.HighlightedText, "#101820" if theme == "dark" else "#ffffff"),
            (QPalette.ColorRole.ToolTipBase, panel), (QPalette.ColorRole.ToolTipText, ink),
            (QPalette.ColorRole.PlaceholderText, "#9aa8ba" if theme == "dark" else "#697586"),
        ):
            palette.setColor(role, QColor(color))
        palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor("#788392"))
        palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor("#788392"))
        app.setPalette(palette)
        app.setStyleSheet(f"""
            QLabel#heading {{ font-size: 23px; font-weight: 600; padding: 6px 0; }}
            QFrame#metricCard {{ background: {panel}; border: 1px solid {border}; border-radius: 6px; }}
            QLabel#metricValue {{ font-size: 27px; font-weight: 600; color: {accent}; }}
            QTreeWidget {{ border: 0; padding: 5px; }}
            QTreeWidget::item {{ padding: 6px 3px; }}
            QPushButton {{ padding: 7px 12px; }}
            QTabBar::tab {{ padding: 9px 15px; }}
            QDockWidget::title {{ padding: 8px; background: {panel}; }}
        """)
        if self.capacity_page is not None:
            self.capacity_page.populate()

    def update_recent(self):
        self.recent_menu.clear()
        paths = self.settings.value("recent", [], type=list)
        for path in paths:
            self.recent_menu.addAction(str(path), lambda checked=False, path=path: self.load_project(Path(path)))
        self.recent_menu.setEnabled(bool(paths) and self.process is None)

    def rebuild_navigation(self):
        self.nav.clear()
        overview = QTreeWidgetItem(["Overview"])
        overview.setData(0, Qt.ItemDataRole.UserRole, "overview")
        self.nav.addTopLevelItem(overview)
        if self.root:
            groups = {}
            for entry in editor_entries(self.root, self.profile):
                if entry.group not in groups:
                    group = QTreeWidgetItem([entry.group])
                    group.setFlags(group.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                    self.nav.addTopLevelItem(group)
                    groups[entry.group] = group
                item = QTreeWidgetItem([entry.label])
                item.setData(0, Qt.ItemDataRole.UserRole, entry.key)
                groups[entry.group].addChild(item)
            self.nav.expandAll()
        elif not installed_adapters():
            self.nav.addTopLevelItem(QTreeWidgetItem(["No game modules installed"]))
        self.nav.setCurrentItem(overview)
        self.close_action.setEnabled(bool(self.root) and self.process is None)
        self.scan_action.setEnabled(bool(self.root))

    def navigate(self, item, column):
        key = item.data(0, Qt.ItemDataRole.UserRole)
        if key:
            self.open_editor(key)

    def open_dialog(self):
        if not self.can_switch():
            return
        dialog = ProjectDialog(self, self.settings, self.root)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.load_project(*dialog.selection)

    def can_switch(self):
        if self.process is not None:
            QMessageBox.information(self, "Editor open", "Close the existing editor window before switching projects.")
            return False
        return True

    def load_project(self, root, profile=None):
        if not self.can_switch():
            return False
        try:
            root = Path(root).expanduser().resolve()
            profile = profile or detect_profile(root)
            validate_source_folder(root, profile)
        except (OSError, ValueError, KeyError) as exc:
            QMessageBox.warning(self, "Open project", str(exc))
            return False
        if not self.close_project():
            return False
        self.root, self.profile = root, profile
        self.settings.setValue("folders/" + profile, str(root))
        self.settings.setValue("folders/auto", str(root))
        paths = self.settings.value("recent", [], type=list)
        self.settings.setValue("recent", [str(root), *[p for p in paths if p != str(root)]][:8])
        self.update_recent()
        self.overview.set_project(root, profile)
        self.rebuild_navigation()
        self.setWindowTitle(f"{root.name} — Lost Horizons Studio (Qt preview)")
        self.scan()
        return True

    def close_project(self):
        if not self.can_switch() or not self.close_map_workspace():
            return False
        self.generation += 1
        self.root = self.profile = self.report = None
        self.rows, self.error = [], ""
        while self.tabs.count() > 1:
            self.close_tab(1)
        self.overview.set_project(None, None)
        self.rebuild_navigation()
        self.setWindowTitle("Lost Horizons Studio — Qt preview")
        self.statusBar().showMessage("No project open")
        return True

    def close_map_workspace(self):
        if self.map_page is None:
            return True
        return self.close_tab(self.tabs.indexOf(self.map_page))

    def close_tab(self, index):
        if index <= 0:
            return
        page = self.tabs.widget(index)
        if page is self.legacy_page and self.process is not None:
            QMessageBox.information(self, "Editor open", "Close the editor window first to avoid losing changes.")
            return
        if page is self.map_page:
            if not page.confirm_close_all():
                return False
            self.map_page = None
        if page is self.capacity_page:
            self.capacity_page = None
        if page is self.legacy_page:
            self.legacy_page = None
        self.tabs.removeTab(index)
        page.deleteLater()
        return True

    def open_editor(self, key):
        if key == "overview":
            self.tabs.setCurrentWidget(self.overview)
            return
        if not self.root:
            return
        entries = {entry.key: entry for entry in editor_entries(self.root, self.profile)}
        if key not in entries:
            return
        if key == "capacity":
            if self.capacity_page is None:
                self.capacity_page = CapacityPage(self)
                self.tabs.addTab(self.capacity_page, "Engine Capacity")
                self.capacity_page.set_rows(self.rows, self.error)
            self.tabs.setCurrentWidget(self.capacity_page)
        elif self.process is not None:
            self.tabs.setCurrentWidget(self.legacy_page)
            QMessageBox.information(self, "Editor open", "Close the current editor before opening another.")
        elif key == "map":
            if self.map_page is not None:
                self.tabs.setCurrentWidget(self.map_page)
                return
            from .map_workspace_data import native_source
            from .qt_map_workspace import MapWorkspace
            try:
                source = native_source(self.root, self.profile)
            except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
                QMessageBox.warning(self, "Native map editor", str(exc) + "\nOpening legacy map tools.")
                source = None
            if source is None or not source.entries:
                self.open_legacy(entries[key])
                return
            self.map_page = MapWorkspace(source)
            self.map_page.saved.connect(self.scan)
            self.map_page.legacy_requested.connect(lambda: self.open_legacy(entries[key]))
            self.tabs.addTab(self.map_page, "Map Editor")
            self.tabs.setCurrentWidget(self.map_page)
        else:
            self.open_legacy(entries[key])

    def open_legacy(self, entry):
        if not self.close_map_workspace():
            return
        if self.legacy_page is not None:
            self.close_tab(self.tabs.indexOf(self.legacy_page))
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(heading(entry.label))
        label = QLabel("This editor opens in its existing window while its Qt interface is being migrated. "
                       "Save and close that window to return to the workspace.")
        label.setWordWrap(True)
        layout.addWidget(label)
        self.legacy_status = QLabel("Starting editor…")
        self.legacy_status.setWordWrap(True)
        layout.addWidget(self.legacy_status)
        layout.addStretch()
        self.legacy_page = page
        self.tabs.addTab(page, entry.label)
        self.tabs.setCurrentWidget(page)
        self.process = QProcess(self)
        self.process_output = ""
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self.read_process)
        self.process.started.connect(lambda: self.legacy_status.setText("Editor window open."))
        self.process.finished.connect(self.editor_finished)
        self.process.errorOccurred.connect(self.editor_error)
        args = [] if getattr(sys, "frozen", False) else [
            str(Path(__file__).resolve().parents[1] / "lost_horizons_editor.py")]
        args += ["--legacy-editor", entry.key, "--profile", self.profile,
                 "--theme", self.theme, str(self.root)]
        self.process.setProgram(sys.executable)
        self.process.setArguments(args)
        self.process.start()
        self.open_action.setEnabled(False)
        self.close_action.setEnabled(False)
        self.update_recent()

    def read_process(self):
        if self.process is not None:
            self.process_output = (self.process_output + bytes(
                self.process.readAllStandardOutput()).decode(errors="replace"))[-6000:]

    def editor_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.finish_editor("Could not start the editor: " + self.process.errorString())

    def editor_finished(self, code, status):
        self.read_process()
        message = "Editor closed. Saved source is being refreshed."
        if code or status != QProcess.ExitStatus.NormalExit:
            message = f"Editor exited unexpectedly ({code}).\n{self.process_output}"
        self.finish_editor(message)

    def finish_editor(self, message):
        if self.process is None:
            return
        self.process.deleteLater()
        self.process = None
        self.legacy_status.setText(message)
        self.open_action.setEnabled(True)
        self.close_action.setEnabled(bool(self.root))
        self.update_recent()
        self.scan()

    def choose_report(self):
        if not self.root:
            return
        path, _ = QFileDialog.getOpenFileName(self, "Open RGBDS link report", str(self.root),
                                               "RGBDS map (*.map);;All files (*)")
        if path:
            self.report = Path(path)
            self.scan()

    def clear_report(self):
        self.report = None
        self.scan()

    def scan(self):
        if not self.root:
            return
        self.generation += 1
        self.rows, self.error = [], ""
        self.overview.set_rows([], "Scanning saved source…")
        if self.capacity_page:
            self.capacity_page.set_rows([], "Scanning saved source…")
        self.statusBar().showMessage("Scanning saved source…")
        job = CapacityScan(self.generation, self.root, self.report)
        self.jobs[self.generation] = job
        job.signals.done.connect(self.scan_finished)
        QThreadPool.globalInstance().start(job)

    def scan_finished(self, generation, rows, error):
        self.jobs.pop(generation, None)
        if generation != self.generation:
            return
        self.rows, self.error = rows, error
        self.overview.set_rows(rows, error)
        if self.capacity_page:
            self.capacity_page.set_rows(rows, error)
        self.statusBar().showMessage(error or f"{self.root.name} · {len(rows)} capacity records")

    def closeEvent(self, event):
        if not self.can_switch() or (self.map_page is not None and not self.map_page.confirm_close_all()):
            event.ignore()
            return
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("state", self.saveState())
        self.settings.sync()
        super().closeEvent(event)


def launch_workspace(project=None):
    app = QApplication([sys.argv[0]])
    app.setApplicationName("Lost Horizons Studio")
    workspace = Workspace()
    workspace.show()
    if project:
        workspace.load_project(Path(project))
    app.exec()
