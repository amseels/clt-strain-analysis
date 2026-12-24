"""
Qt desktop app, in seven tabs that follow the work:

    1 Data      choose the specimen profile and check the sheet columns that were read
    2 Plot      browse the steps with a live preview of the arrows, export the images
    3 Sections  rosette dots, sections perpendicular to the strut, reference line, angle
    4 Eq. Strut effective rosettes, Cy,i, central axis, Cy and the section table
    5 Region    influence region of every rosette, We,i per section
    6 Eq. Width the Weq calculation and the equivalent strut band, Weq wide along Cy
    7 Shear Res. shear resistance Vc = Weq cos(theta) sigma_m t (Eq. 20), sigma_m from the
                stress-strain curve, against the measured shear

Drawing settings are saved to settings/config.json. The preview is drawn by the
same QuiverFigure as the exported images, so what is on screen is what ends up
in the PNG files.
"""

import io
import os
import threading
import time
import traceback
from pathlib import Path

import numpy as np
from PySide6.QtCore import QAbstractTableModel, QObject, QRunnable, Qt, QThreadPool, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QColorDialog, QComboBox, QDoubleSpinBox, QFormLayout,
                               QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow,
                               QMessageBox, QProgressBar, QPushButton, QScrollArea, QSizePolicy, QSlider,
                               QSpinBox, QTableView, QTableWidget, QTableWidgetItem, QTabWidget,
                               QVBoxLayout, QWidget)

from .output import Cancelled, copy_cyc_frames, frame_jobs, render_frames, render_step, write_excel
from .plot import QuiverFigure, ShearFigure
from .session import Session
from .settings import CONFIG_DEFAULT

SEC_PER_FRAME_300DPI = 0.6     # measured on one core
PANEL_WIDTH = 390

# config.json keys shown in a settings panel: (key, label, kind, min, max, decimals)
PLOT_SETTINGS = [
    ("Drawing (all specimens)", [
        ("scale", "Arrow scale (mm per µε)", "float", 0.0001, 10.0, 4),
        ("strain_ref", "Scale bar (µε)", "int", 1, 100000, 0),
        ("margin", "Space around the wall (mm)", "int", 0, 5000, 0),
        ("head_len", "Arrow head length (mm)", "int", 1, 500, 0),
        ("head_wid", "Arrow head width (mm)", "int", 1, 500, 0),
    ]),
    ("Colors (RGB 0–255)", [
        ("color_main", "Arrows, dots, lines (all tabs)", "rgb", None, None, None),
        ("color_scale", "Scale bar label", "rgb", None, None, None),
    ]),
    ("Fonts", [
        ("fonts", "Font family", "list", None, None, None),
        ("font_title", "Title", "int", 4, 96, 0),
        ("font_axis_label", "Axis labels", "int", 4, 96, 0),
        ("font_tick", "Axis numbers", "int", 4, 96, 0),
        ("font_scale_bar", "Scale bar label", "int", 4, 96, 0),
    ]),
    ("Export", [
        ("dpi", "Image resolution (DPI)", "int", 50, 600, 0),
        ("workers", "CPU processes (0 = all)", "int", 0, os.cpu_count() or 1, 0),
    ]),
]
SECTION_SETTINGS = [
    ("Main strut angle θavg (all specimens)", [
        ("emax", "Use rosettes with emin < (µε)", "float", -100000.0, 100000.0, 1),
    ]),
    ("Sections (all specimens)", [
        ("strip_width", "Section width, along strut (mm)", "int", 10, 10000, 0),
        ("strip_start", "Start x on bottom edge (mm)", "int", -10000, 10000, 0),
        ("strip_over", "Lines past the wall (mm)", "int", 0, 2000, 0),
        ("font_strip", "Section number font", "int", 4, 96, 0),
    ]),
    ("Reference line and angle θ", [
        ("ref_len", "Reference line past the corner (mm)", "int", 0, 5000, 0),
        ("theta_arc", "Angle arc radius (mm)", "int", 10, 2000, 0),
        ("font_theta", "θ label font", "int", 4, 96, 0),
    ]),
    ("Colors (RGB 0–255)", [
        ("color_main", "Dots, lines, numbers (all tabs)", "rgb", None, None, None),
    ]),
]
REGION_SETTINGS = [
    ("Region drawing", [
        ("color_strut", "Strut / region color (RGB)", "rgb", None, None, None),
        ("color_main", "Dots, lines, numbers (RGB, all tabs)", "rgb", None, None, None),
    ]),
]
WIDTH_SETTINGS = [
    ("Eq. width drawing", [
        ("color_strut", "Strut / region color (RGB)", "rgb", None, None, None),
        ("color_main", "Dots, lines, numbers (RGB, all tabs)", "rgb", None, None, None),
        ("font_strut", "Cy / Weq / central axis font", "int", 4, 96, 0),
    ]),
]
SHEAR_SETTINGS = [
    ("Wall and material (all specimens)", [
        ("thickness", "Wall thickness t (mm)", "float", 0.1, 10000.0, 1),
        ("prism_curve", "Stress–strain curve", "curve", None, None, None),
    ]),
]
STRUT_SETTINGS = [
    ("Eq. strut drawing", [
        ("color_strut", "Strut / region color (RGB)", "rgb", None, None, None),
        ("color_main", "Dots, lines, numbers (RGB, all tabs)", "rgb", None, None, None),
        ("font_strut", "Cy / central axis font", "int", 4, 96, 0),
    ]),
]
NO_REDRAW = {"dpi", "workers"}   # settings that do not change the picture
TAB_NAMES = ["Data", "Plot", "Sections", "Eq. Strut", "Region", "Eq. Width", "Shear Res."]
STEP_TABS = ["plot", "sections", "strut", "region", "width", "shear"]                 # StepPage styles, in tab order
STRUT_KEYS = {"emax", "strip_width", "strip_start"}   # settings that change θavg / Cy / εm
SHEAR_KEYS = {"thickness", "prism_curve"}               # settings that change σm / Vc


class RgbEdit(QWidget):
    """'r, g, b' text box (0-255) with a swatch that opens a color picker."""
    changed = Signal(list)

    def __init__(self, value):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit()
        self.edit.setToolTip("Red, green, blue, each 0–255 (e.g. 0, 0, 0 = black)")
        self.edit.editingFinished.connect(self.text_done)
        self.swatch = QPushButton()
        self.swatch.setFixedSize(26, 22)
        self.swatch.setToolTip("Pick a color")
        self.swatch.clicked.connect(self.pick)
        lay.addWidget(self.edit, 1)
        lay.addWidget(self.swatch)
        self.value = None
        self.setValue(value)

    def setValue(self, value):
        self.value = [int(v) for v in value]
        self.edit.setText(", ".join(map(str, self.value)))
        self.swatch.setStyleSheet("background-color: rgb({}, {}, {}); border: 1px solid #888;"
                                  .format(*self.value))

    def set(self, value):
        if value != self.value:
            self.setValue(value)
            self.changed.emit(list(self.value))

    def text_done(self):
        try:
            v = [int(round(float(x))) for x in self.edit.text().replace(";", ",").split(",")]
            if len(v) != 3:
                raise ValueError
            self.set([min(255, max(0, x)) for x in v])
        except ValueError:
            self.setValue(self.value)               # bad text: show the old value again

    def pick(self):
        c = QColorDialog.getColor(QColor(*self.value), self, "Color")
        if c.isValid():
            self.set([c.red(), c.green(), c.blue()])


class CurveEdit(QWidget):
    """Table of (strain µε, stress MPa) points; Paste takes two columns copied from Excel."""
    changed = Signal(list)

    def __init__(self, value):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["εm (µε)", "σm (MPa)"])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.verticalHeader().setDefaultSectionSize(20)
        self.table.setMinimumHeight(180)
        self.table.itemChanged.connect(self.emit_value)
        lay.addWidget(self.table)
        row = QHBoxLayout()
        for text, fn in (("Add", self.add_row), ("Remove", self.remove_row),
                         ("Paste", self.paste), ("Clear", self.clear)):
            b = QPushButton(text)
            b.setMinimumWidth(10)
            b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)
        self.setValue(value)

    def setValue(self, value):
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        for e, s in value or []:
            self._append(f"{e:g}", f"{s:g}")
        self.table.blockSignals(False)

    def _append(self, e="", s=""):
        r = self.table.rowCount()
        self.table.insertRow(r)
        for c, v in enumerate((e, s)):
            item = QTableWidgetItem(v)
            item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(r, c, item)

    def value(self):
        out = []
        for r in range(self.table.rowCount()):
            try:
                out.append([float(self.table.item(r, c).text().replace(",", ".")) for c in (0, 1)])
            except (AttributeError, ValueError):
                continue                                # incomplete row: skipped
        return out

    def emit_value(self, *_):
        self.changed.emit(self.value())

    def add_row(self):
        self.table.blockSignals(True)
        self._append()
        self.table.blockSignals(False)
        self.table.editItem(self.table.item(self.table.rowCount() - 1, 0))

    def remove_row(self):
        r = self.table.currentRow()
        if r < 0:
            r = self.table.rowCount() - 1
        if r >= 0:
            self.table.removeRow(r)
            self.emit_value()

    def clear(self):
        self.table.setRowCount(0)
        self.emit_value()

    def paste(self):
        """Rows of 'strain<TAB>stress' (or ';' / spaces) from the clipboard, added at the end."""
        rows = []
        for line in QApplication.clipboard().text().splitlines():
            parts = [x for x in line.replace(";", "\t").replace(" ", "\t").split("\t") if x.strip()]
            if len(parts) >= 2:
                rows.append((parts[0].strip(), parts[1].strip()))
        if not rows:
            return
        self.table.blockSignals(True)
        for e, s in rows:
            self._append(e, s)
        self.table.blockSignals(False)
        self.emit_value()


def hint(text):
    lab = QLabel(text)
    lab.setWordWrap(True)
    lab.setStyleSheet("color: #666; font-size: 11px;")
    return lab


def bold(label, extra=0):
    f = QFont()
    f.setPointSize(f.pointSize() + extra)
    f.setBold(True)
    label.setFont(f)
    return label


def scroll_panel(widget):
    scroll = QScrollArea()
    scroll.setWidget(widget)
    scroll.setWidgetResizable(True)
    scroll.setFixedWidth(PANEL_WIDTH)
    return scroll


# ============================================================
# Background task (Process all)
# ============================================================
class TaskSignals(QObject):
    progress = Signal(int, int, str)
    done = Signal(str)
    failed = Signal(str)


class Task(QRunnable):
    """Runs fn(progress, cancelled) in the thread pool."""

    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.signals = TaskSignals()
        self.cancel_event = threading.Event()

    def run(self):
        try:
            msg = self.fn(lambda d, t, m: self.signals.progress.emit(d, t, m), self.cancel_event.is_set)
            self.signals.done.emit(msg)
        except Cancelled:
            self.signals.failed.emit("Cancelled.")
        except PermissionError as e:
            self.signals.failed.emit(f"Cannot write {Path(e.filename).name if e.filename else 'a file'}. "
                                     "Is it open in Excel or an image viewer? Close it and try again.")
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self.signals.failed.emit(f"{type(e).__name__}: {e}")


# ============================================================
# Widgets
# ============================================================
class FrameModel(QAbstractTableModel):
    """Read-only table of a pandas DataFrame."""

    def __init__(self, df=None):
        super().__init__()
        self.set_frame(df)

    def set_frame(self, df):
        self.beginResetModel()
        self.df = df
        self.values = None if df is None else df.to_numpy(object)
        self.endResetModel()

    def rowCount(self, parent=None):
        return 0 if self.df is None else len(self.df)

    def columnCount(self, parent=None):
        return 0 if self.df is None else self.df.shape[1]

    def data(self, index, role=Qt.DisplayRole):
        if role == Qt.DisplayRole:
            v = self.values[index.row(), index.column()]
            if v is None or (isinstance(v, float) and v != v):
                return ""
            if isinstance(v, float):
                return f"{v:.4g}"
            return str(v)
        if role == Qt.TextAlignmentRole and not isinstance(self.values[index.row(), index.column()], str):
            return int(Qt.AlignRight | Qt.AlignVCenter)
        return None

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role != Qt.DisplayRole or self.df is None:
            return None
        if orientation == Qt.Horizontal:
            return str(self.df.columns[section]).replace("  ", "\n", 1)
        return str(section + 1)


class PreviewLabel(QLabel):
    resized = Signal()

    def __init__(self):
        super().__init__()
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(400, 300)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setStyleSheet("background: white; color: #555;")
        self.setWordWrap(True)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.resized.emit()


# ============================================================
# Tab 1: Data
# ============================================================
class DataPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        panel = QWidget()
        col = QVBoxLayout(panel)

        box = QGroupBox("Specimen profile")
        lay = QVBoxLayout(box)
        row = QHBoxLayout()
        self.profile_combo = QComboBox()
        self.profile_combo.activated.connect(lambda _: win.load_profile(self.profile_combo.currentText()))
        reload = QPushButton("Reload")
        reload.setToolTip("Read the profile JSON and the Excel file again")
        reload.clicked.connect(lambda: win.load_profile(win.s.cfg.name))
        row.addWidget(self.profile_combo, 1)
        row.addWidget(reload)
        lay.addLayout(row)
        self.info_label = QLabel()
        self.info_label.setWordWrap(True)
        self.info_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.info_label)
        self.note_label = QLabel()
        self.note_label.setWordWrap(True)
        self.note_label.setStyleSheet("color: #b35c00;")
        lay.addWidget(self.note_label)
        open_settings = QPushButton("Open settings folder")
        open_settings.setToolTip("Profiles are edited as JSON files in settings/profiles/; press Reload after")
        open_settings.clicked.connect(lambda: win.open_folder(win.s.cfg.dir))
        lay.addWidget(open_settings)
        col.addWidget(box)

        box = QGroupBox("Rosettes on the wall (front view)")
        lay = QVBoxLayout(box)
        self.map = QTableWidget()
        self.map.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.map.setSelectionMode(QAbstractItemView.NoSelection)
        self.map.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.map.verticalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.map.setMinimumHeight(300)
        lay.addWidget(self.map)
        lay.addWidget(hint("Each cell: rosette name and its Excel columns (L to R; hover for each). "
                           "Columns are gauge x (mm), rows gauge y (mm). Check that the names sit where "
                           "the gauges are on the specimen."))
        col.addWidget(box)
        col.addStretch(1)

        self.next_btn = QPushButton("Next: Plot  →")
        self.next_btn.setMinimumHeight(36)
        self.next_btn.clicked.connect(lambda: win.tabs.setCurrentIndex(1))
        col.addWidget(self.next_btn)

        right = QGroupBox("Data read from the sheet")
        rl = QVBoxLayout(right)
        self.table_title = bold(QLabel(), 1)
        rl.addWidget(self.table_title)
        rl.addWidget(hint("These are the columns the program uses, headed with their Excel column "
                          "letter and the name in row 1: STEP, cyc, comment1, Shear Strength, drift, "
                          "then 3 strain gauges (L, V, R) per rosette. If a name is not what you expect, "
                          "fix 'excel', 'sheet' or 'first_strain_col' in the profile."))
        self.model = FrameModel()
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setDefaultSectionSize(84)
        self.table.verticalHeader().setDefaultSectionSize(22)
        rl.addWidget(self.table, 1)

        row = QHBoxLayout(self)
        row.addWidget(scroll_panel(panel))
        row.addWidget(right, 1)

    def show_profile(self, s, profiles, name, rel):
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        self.profile_combo.addItems(profiles)
        self.profile_combo.setCurrentText(name)
        self.profile_combo.blockSignals(False)

        cfg = s.cfg
        if not s.ready:
            self.info_label.setText(f"settings/profiles/{name}.json<br><br>"
                                    f"<span style='color:#b00020'><b>Cannot load the data:</b><br>{s.error}</span>"
                                    "<br><br>Edit the profile (Open settings folder), then press Reload.")
            self.note_label.setText("")
            self.model.set_frame(None)
            self.map.clear()
            self.map.setRowCount(0)
            self.map.setColumnCount(0)
            self.table_title.setText("No data")
            self.next_btn.setEnabled(False)
            return

        d = s.data
        n_peak = d.info.Label.str.endswith("Peak").sum()
        img = cfg.path("image")
        img_txt = "none" if not img else (img.name if img.exists() else f"not found ({cfg.profile['image']})")
        self.info_label.setText(
            f"<b>{cfg.path('excel').name}</b><br>sheet <b>{s.sheet}</b><br>"
            f"{len(d.info)} steps, {len(d.names)} rosettes, {n_peak} peaks<br>"
            f"Background: {img_txt}<br>Output: {rel(s.out_dir)}")
        self.note_label.setText("\n".join(f"Note: {n}" for n in d.notes))
        self.table_title.setText(f"{cfg.path('excel').name}  /  {s.sheet}   —   "
                                 f"{len(d.info)} steps × {d.source.shape[1]} columns")
        self.model.set_frame(d.source)

        for c in range(5):                       # STEP .. drift: wide enough for their names
            self.table.resizeColumnToContents(c)
        xs, ys = cfg.profile["x_gauge"], cfg.profile["y_gauge"]
        small = QFont()
        small.setPointSize(max(6, small.pointSize() - 1))
        self.map.clear()
        self.map.setColumnCount(len(xs))
        self.map.setRowCount(len(ys))
        self.map.setHorizontalHeaderLabels([f"{x:g}" for x in xs])
        self.map.setVerticalHeaderLabels([f"{y:g}" for y in ys])
        for n, name_ in enumerate(d.names):
            cols = d.strain_cols[n]
            item = QTableWidgetItem(f"{name_}\n{cols[0]}–{cols[-1]}")
            item.setToolTip(f"{name_}: L = {cols[0]}, V = {cols[1]}, R = {cols[2]}")
            item.setTextAlignment(Qt.AlignCenter)
            item.setFont(small)
            self.map.setItem(n % len(ys), n // len(ys), item)
        self.next_btn.setEnabled(True)


# ============================================================
# Tabs 2 and 3: Plot / Sections
# ============================================================
class StepPage(QWidget):
    """Step navigation, settings and export on the left, preview on the right.
    The current step is shared between the pages (MainWindow.index)."""

    def __init__(self, win, style):
        super().__init__()
        self.win = win
        self.style = style                      # "plot", "sections", "strut" or "region"
        self.sections = style == "sections"
        self.strut = style == "strut"
        self.region = style == "region"
        self.width = style == "width"
        self.shear = style == "shear"
        self.fig = None
        self.redraw_timer = QTimer(self, singleShot=True, interval=40)
        self.redraw_timer.timeout.connect(self.render_preview)

        panel = QWidget()
        col = QVBoxLayout(panel)
        col.addWidget(self.build_step_box())
        if self.strut:
            col.addWidget(self.build_section_box())
            col.addWidget(hint("Filled dots: effective rosettes (they give Cy,i); hollow: the others. "
                               "Colored dots: Cy,i of each section. Dashed line: central axis at Cy "
                               "from the reference line (parallel to the strut through a bottom "
                               "corner). Section settings are in the Sections tab."))
        if self.region:
            col.addWidget(self.build_section_box())
            col.addWidget(hint("Each rosette owns the part of its section up to halfway to its "
                               "neighbours (borders perpendicular to the section lines); the end "
                               "regions run to where the centre line of the section meets the wall. "
                               "Filled: the longest unbroken run of effective rosettes = We,i "
                               "(a non-effective rosette ends the run). Outlined: effective but "
                               "outside that run. Hatched: not effective. Light triangles at the "
                               "wall: drawn, not counted. Weq = Σ(εi·We,i) / Σεi."))
        if self.shear:
            box = QGroupBox("Shear resistance of this step (Eq. 20)")
            lay = QVBoxLayout(box)
            self.vc_calc = QLabel()
            self.vc_calc.setWordWrap(True)
            self.vc_calc.setTextInteractionFlags(Qt.TextSelectableByMouse)
            lay.addWidget(self.vc_calc)
            col.addWidget(box)
            col.addWidget(hint("Vc = Weq · cos θ · σm · t. θ is the main strut angle from the "
                               "horizontal (θavg, or 180° − θavg). σm is read from the "
                               "stress–strain curve at |εm| (straight lines between the points, "
                               "starting at 0); past the last point there is no σm. Copy two "
                               "columns (strain in µε, stress in MPa) from Excel and press Paste. "
                               "Vc takes the sign of the measured shear in the chart."))
        if self.width:
            col.addWidget(self.build_section_box())
            col.addWidget(hint("Weq = Σ(εi·We,i) / Σεi over the sections that have a We,i (see the "
                               "Region tab). The band is Weq wide measured along Cy (perpendicular "
                               "to the central axis) and centred on the central axis."))
        if self.sections:
            col.addWidget(hint("θavg: emin-weighted mean of θmin over the effective rosettes "
                               "(emin < emax, leaning with the shear: shear > 0 → 90–180°, "
                               "shear < 0 → 0–90°). Dashed section lines are perpendicular to the "
                               "strut, 'width' apart along it, one through the start x. The "
                               "reference line is parallel to the strut through a bottom "
                               "corner; θ is measured from the +x direction."))
        groups = {"plot": PLOT_SETTINGS, "sections": SECTION_SETTINGS, "strut": STRUT_SETTINGS,
                  "region": REGION_SETTINGS, "width": WIDTH_SETTINGS, "shear": SHEAR_SETTINGS}[style]
        for title, fields in groups:
            col.addWidget(win.build_settings_box(title, fields))
        if groups:
            reset = QPushButton({"plot": "Reset drawing settings to defaults",
                                 "sections": "Reset section settings to defaults",
                                 "strut": "Reset eq. strut settings to defaults",
                                 "region": "Reset region settings to defaults",
                                 "width": "Reset eq. width settings to defaults",
                                 "shear": "Reset thickness and curve to defaults"}[style])
            keys = [f[0] for _, fields in groups for f in fields]
            reset.clicked.connect(lambda: win.reset_settings(keys))
            col.addWidget(reset)
        col.addWidget(self.build_export_box())
        col.addStretch(1)

        nav = QHBoxLayout()
        here = STEP_TABS.index(style) + 1                  # tab index of this page
        back = QPushButton("←  " + TAB_NAMES[here - 1])
        back.clicked.connect(lambda: win.tabs.setCurrentIndex(here - 1))
        nav.addWidget(back)
        if here < len(TAB_NAMES) - 1:
            nxt = QPushButton(f"Next: {TAB_NAMES[here + 1]}  →")
            nxt.clicked.connect(lambda: win.tabs.setCurrentIndex(here + 1))
            nav.addWidget(nxt, 1)
        col.addLayout(nav)

        self.preview = PreviewLabel()
        self.preview.resized.connect(self.schedule_redraw)
        row = QHBoxLayout(self)
        row.addWidget(scroll_panel(panel))
        row.addWidget(self.preview, 1)

    @property
    def folder(self):
        return {"plot": "Quiver", "sections": "Sections", "strut": "EqStrut", "region": "Region",
                "width": "EqWidth", "shear": "ShearRes"}[self.style]

    def build_step_box(self):
        win = self.win
        box = QGroupBox("Step")
        lay = QVBoxLayout(box)
        self.step_label = bold(QLabel(), 3)
        lay.addWidget(self.step_label)
        self.step_detail = QLabel()
        self.step_detail.setStyleSheet("color: #555;")
        lay.addWidget(self.step_detail)

        self.slider = QSlider(Qt.Horizontal)
        self.slider.valueChanged.connect(win.set_index)
        lay.addWidget(self.slider)

        row = QHBoxLayout()
        prev_b, next_b = QPushButton("◀"), QPushButton("▶")
        for b, d in ((prev_b, -1), (next_b, 1)):
            b.setFixedWidth(36)
            b.clicked.connect(lambda _=False, d=d: win.step_by(d))
        self.step_spin = QSpinBox()
        self.step_spin.setPrefix("Step ")
        self.step_spin.valueChanged.connect(win.spin_changed)
        row.addWidget(prev_b)
        row.addWidget(self.step_spin, 1)
        row.addWidget(next_b)
        lay.addLayout(row)

        self.peak_combo = QComboBox()
        self.peak_combo.activated.connect(self.peak_chosen)
        lay.addWidget(self.peak_combo)
        lay.addWidget(hint("Keys: ← → step, Shift+← → 10 steps, PgUp/PgDn peaks"))
        return box

    def build_export_box(self):
        box = QGroupBox("Export")
        lay = QVBoxLayout(box)
        what = {"plot": "arrows", "sections": "sections", "strut": "eq. strut",
                "region": "regions", "width": "eq. width", "shear": ""}[self.style]
        self.save_btn = QPushButton("Save this image")
        self.save_btn.clicked.connect(lambda: self.win.save_current(self))
        self.all_btn = QPushButton("Write Excel  (σm and Vc of every step)" if self.shear
                                   else f"Process all  (Excel + every step with {what})")
        self.all_btn.clicked.connect(lambda: self.win.process_all(self))
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        self.progress_text = QLabel()
        self.progress_text.setWordWrap(True)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setVisible(False)
        self.cancel_btn.clicked.connect(self.win.cancel_task)
        open_out = QPushButton("Open output folder")
        open_out.clicked.connect(self.win.open_output)
        for w in (self.save_btn, self.all_btn, self.progress, self.progress_text, self.cancel_btn, open_out):
            lay.addWidget(w)
        return box

    # ---------- data ----------
    def set_profile(self, s, peaks):
        info = s.data.info
        for w, lo, hi in ((self.slider, 0, len(info) - 1),
                          (self.step_spin, int(info.Step.min()), int(info.Step.max()))):
            w.blockSignals(True)
            w.setRange(lo, hi)
            w.blockSignals(False)
        self.peak_combo.clear()
        self.peak_combo.addItem("Jump to peak ...")
        for i in peaks:
            self.peak_combo.addItem(f"{info.Label.iloc[i]}   (step {info.Step.iloc[i]})", i)

    def show_step(self, s, i):
        r = s.data.info.iloc[i]
        for w, v in ((self.slider, i), (self.step_spin, int(r.Step))):
            w.blockSignals(True)
            w.setValue(v)
            w.blockSignals(False)
        self.step_label.setText(r.Label or f"Step {r.Step}")
        extra = f"   cyc {r.cyc}" if r.cyc else ""
        text = (f"Step {r.Step}   drift {r['Drift (%)']:+.2f}%   "
                f"shear {r['Shear (kN)']:+.1f} kN{extra}")
        if self.style != "plot":
            th, n = s.res["theta_avg"][i], s.res["n_strut"][i]
            if np.isfinite(th):
                text += f"\nθavg {th:.1f}° from {n} rosettes,  sections at {s.res['theta_ref'][i]:.1f}°"
                if self.strut:
                    text += (f"\nCy {s.res['Cy'][i]:.0f} mm    εm {s.res['eps_m'][i]:.1f} µε"
                             f"    (n = {s.res['n_sections'][i]} sections)")
                if self.region or self.width:
                    text += f"\nWeq {s.res['Weq'][i]:.0f} mm    (n = {s.res['n_sections'][i]} sections)"
                if self.width:
                    text += f"    Cy {s.res['Cy'][i]:.0f} mm"
            else:
                text += "\nθavg: none (no shear or no rosette)  → no sections"
            if self.shear:
                self.show_vc(s, i)
            if self.strut or self.region or self.width:
                self.show_sections(s.res["sections"][i])
        self.step_detail.setText(text)

    def build_section_box(self):
        box = QGroupBox("Sections of this step")
        lay = QVBoxLayout(box)
        if self.width:
            heads = ["Sec.", "εi (µε)", "We,i (mm)", "εi·We,i"]
        else:
            heads = ["Sec.", "Ros.", "Eff. m", "εi (µε)", "We,i (mm)" if self.region else "Cy,i (mm)"]
        self.sec_table = QTableWidget(0, len(heads))
        self.sec_table.setHorizontalHeaderLabels(heads)
        self.sec_table.verticalHeader().setVisible(False)
        self.sec_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.sec_table.setSelectionMode(QAbstractItemView.NoSelection)
        self.sec_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.sec_table.verticalHeader().setDefaultSectionSize(20)
        self.sec_table.setMinimumHeight(230)
        lay.addWidget(self.sec_table)
        if self.width:
            self.weq_calc = QLabel()
            self.weq_calc.setWordWrap(True)
            self.weq_calc.setTextInteractionFlags(Qt.TextSelectableByMouse)
            lay.addWidget(self.weq_calc)
        if self.strut:
            lay.addWidget(hint("Ros. = rosettes in the section (all used for εi); Eff. m = those that "
                               "pass the θavg condition (only these give Cy,i). Empty sections are "
                               "left out of εm and Cy."))
        return box

    def show_sections(self, sec):
        if self.width:
            return self.show_weq(sec)
        t = self.sec_table
        t.setRowCount(0 if sec is None else len(sec["section"]))
        if sec is None:
            return
        for r in range(len(sec["section"])):
            vals = (sec["section"][r], sec["n_all"][r], sec["m"][r], sec["eps_i"][r],
                    sec["we_i" if self.region else "cy_i"][r])
            for c, v in enumerate(vals):
                txt = "–" if isinstance(v, float) and not np.isfinite(v) else (
                    f"{v:.1f}" if c == 3 else f"{v:.0f}" if c == 4 else str(v))
                item = QTableWidgetItem(txt)
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if sec["n_all"][r] == 0:
                    item.setForeground(Qt.gray)
                t.setItem(r, c, item)

    def show_vc(self, s, i):
        res, c = s.res, s.cfg.config
        weq, th, ang = res["Weq"][i], res["theta_avg"][i], res["strut_angle"][i]
        em, sm, vc = res["eps_m"][i], res["sigma_m"][i], res["Vc"][i]
        t = c["thickness"]
        meas = s.data.info["Shear (kN)"].iloc[i]
        f = lambda v, fmt: "–" if not np.isfinite(v) else format(v, fmt)
        cos = np.cos(np.radians(ang)) if np.isfinite(ang) else np.nan
        if np.isfinite(em) and not np.isfinite(sm):
            why = ("no stress–strain curve yet" if len(c["prism_curve"]) < 1 else "εm is past the end of the curve")
            sm_txt = f"– ({why})"
        else:
            sm_txt = f(sm, ".2f") + " MPa"
        lines = [f"Weq = {f(weq, '.1f')} mm",
                 f"θ = {f(ang, '.1f')}°  (θavg {f(th, '.1f')}°),  cos θ = {f(cos, '.3f')}",
                 f"εm = {f(em, '.1f')} µε  →  σm = {sm_txt}",
                 f"t = {t:g} mm"]
        if np.isfinite(vc):
            lines.append(f"Vc = Weq · cos θ · σm · t = {weq:.1f} × {cos:.3f} × {sm:.2f} × {t:g}"
                         f" = {vc * 1000:,.0f} N = <b>{vc:.1f} kN</b>")
            ratio = f"   (Vc / |measured| = {vc / abs(meas):.2f})" if meas else ""
            lines.append(f"Measured shear: {meas:+.1f} kN{ratio}")
        else:
            lines.append("Vc = –")
            lines.append(f"Measured shear: {meas:+.1f} kN")
        self.vc_calc.setText("<br>".join(lines))

    def show_weq(self, sec):
        """The Weq calculation: εi, We,i and εi·We,i per section, the sums and the result."""
        t = self.sec_table
        if sec is None:
            t.setRowCount(0)
            self.weq_calc.setText("No sections in this step.")
            return
        eps, we = sec["eps_i"], sec["we_i"]
        ok = np.isfinite(eps) & np.isfinite(we)
        rows = [k for k in range(len(eps)) if np.isfinite(eps[k])]
        t.setRowCount(len(rows) + 1)

        def put(r, c, txt, gray=False, bold_=False):
            item = QTableWidgetItem(txt)
            item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            if gray:
                item.setForeground(Qt.gray)
            if bold_:
                f = item.font()
                f.setBold(True)
                item.setFont(f)
            t.setItem(r, c, item)

        for r, k in enumerate(rows):
            used = ok[k]
            put(r, 0, str(sec["section"][k]), not used)
            put(r, 1, f"{eps[k]:.1f}", not used)
            put(r, 2, f"{we[k]:.1f}" if np.isfinite(we[k]) else "–", not used)
            put(r, 3, f"{eps[k] * we[k]:,.0f}" if used else "–", not used)
        se, sew = eps[ok].sum(), (eps[ok] * we[ok]).sum()
        r = len(rows)
        put(r, 0, "Σ", bold_=True)
        put(r, 1, f"{se:.1f}", bold_=True)
        put(r, 2, "")
        put(r, 3, f"{sew:,.0f}", bold_=True)
        if ok.any() and se != 0:
            self.weq_calc.setText(f"Weq = Σ(εi·We,i) / Σεi = {sew:,.0f} / {se:.1f} = <b>{sew / se:.1f} mm</b>"
                                  + ("" if ok.sum() == len(rows) else
                                     "<br><span style='color:#888'>Gray rows have no We,i "
                                     "(no effective rosette) and are left out.</span>"))
        else:
            self.weq_calc.setText("Weq: no section with a We,i in this step.")

    def peak_chosen(self, k):
        if k > 0:
            self.win.set_index(self.peak_combo.itemData(k))
        self.peak_combo.setCurrentIndex(0)

    def set_enabled(self, on, busy):
        for w in (self.slider, self.step_spin, self.peak_combo, self.save_btn):
            w.setEnabled(on)
        self.all_btn.setEnabled(on and not busy)

    # ---------- preview ----------
    def close_fig(self):
        if self.fig is not None:
            self.fig.close()
            self.fig = None

    def schedule_redraw(self):
        if self.isVisible():
            self.redraw_timer.start()

    def new_figure(self):
        s = self.win.s
        if self.shear:
            return ShearFigure(s.cfg.layout(), s.data.info, s.res, s.cfg.config["prism_curve"])
        return QuiverFigure(s.cfg.layout(style=self.style), s.image)

    def draw_step(self, fig, i):
        s = self.win.s
        if self.shear:
            fig.draw_step(i)
        else:
            render_step(fig, s.data, s.res, i)

    def render_preview(self):
        s = self.win.s
        if not s.ready:
            self.preview.setPixmap(QPixmap())
            self.preview.setText("No data. Choose a profile in the Data tab.")
            return
        if self.fig is None:
            self.fig = self.new_figure()
        self.draw_step(self.fig, self.win.index)
        w_in, h_in = self.fig.fig.get_size_inches()
        dpr = self.preview.devicePixelRatioF()
        size = self.preview.size()
        dpi = max(20.0, min(size.width() / w_in, size.height() / h_in) * dpr)
        buf = io.BytesIO()
        self.fig.fig.savefig(buf, format="png", dpi=dpi, facecolor=self.fig.fig.get_facecolor())
        pm = QPixmap()
        pm.loadFromData(buf.getvalue())
        pm.setDevicePixelRatio(dpr)
        self.preview.setPixmap(pm)

    # ---------- task ----------
    def task_started(self, n):
        self.progress.setRange(0, n)
        self.progress.setValue(0)
        self.progress.setVisible(True)
        self.cancel_btn.setVisible(True)
        self.cancel_btn.setEnabled(True)
        self.progress_text.setStyleSheet("")
        self.progress_text.setText("Starting ...")

    def task_progress(self, done, total, msg):
        self.progress.setMaximum(total)
        self.progress.setValue(done)
        self.progress_text.setText(msg)

    def task_finished(self, msg, ok):
        self.progress.setVisible(False)
        self.cancel_btn.setVisible(False)
        self.progress_text.setText(msg)
        self.progress_text.setStyleSheet("" if ok else "color: #b00020;")


# ============================================================
# Main window
# ============================================================
class MainWindow(QMainWindow):
    def __init__(self, root):
        super().__init__()
        self.s = Session(root, log=self.log)
        self.root = Path(root)
        self.index = 0              # current row in data.info, shared by Plot and Sections
        self.peaks = []
        self.step_rows = {}
        self.task = None
        self.task_page = None
        self.pool = QThreadPool.globalInstance()
        self.setting_widgets = {}
        self.strut_timer = QTimer(self, singleShot=True, interval=300)
        self.strut_timer.timeout.connect(self.strut_changed)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        f = self.tabs.font()
        f.setPointSize(f.pointSize() + 1)
        self.tabs.tabBar().setFont(f)
        self.data_page = DataPage(self)
        self.plot_page = StepPage(self, "plot")
        self.section_page = StepPage(self, "sections")
        self.strut_page = StepPage(self, "strut")
        self.region_page = StepPage(self, "region")
        self.width_page = StepPage(self, "width")
        self.shear_page = StepPage(self, "shear")
        self.tabs.addTab(self.data_page, "1   Data")
        self.tabs.addTab(self.plot_page, "2   Plot")
        self.tabs.addTab(self.section_page, "3   Sections")
        self.tabs.addTab(self.strut_page, "4   Eq. Strut")
        self.tabs.addTab(self.region_page, "5   Region")
        self.tabs.addTab(self.width_page, "6   Eq. Width")
        self.tabs.addTab(self.shear_page, "7   Shear Res.")
        self.tabs.currentChanged.connect(self.tab_changed)
        self.setCentralWidget(self.tabs)

        for key, delta in (("Left", -1), ("Right", 1), ("Shift+Left", -10), ("Shift+Right", 10)):
            QShortcut(QKeySequence(key), self, lambda d=delta: self.step_by(d))
        QShortcut(QKeySequence("PgUp"), self, lambda: self.jump_peak(-1))
        QShortcut(QKeySequence("PgDown"), self, lambda: self.jump_peak(1))

        self.resize(1400, 880)
        self.load_profile(self.s.cfg.default_profile)

    @property
    def step_pages(self):
        return (self.plot_page, self.section_page, self.strut_page, self.region_page, self.width_page,
                self.shear_page)

    def current_step_page(self):
        w = self.tabs.currentWidget()
        return w if isinstance(w, StepPage) else None

    # ---------- helpers ----------
    def log(self, msg):
        self.statusBar().showMessage(msg.strip(), 8000)

    def open_folder(self, path):
        path = Path(path)
        path.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def open_output(self):
        self.open_folder(self.s.out_dir if self.s.cfg.name else self.root / "output")

    def rel(self, p):
        try:
            return Path(p).relative_to(self.root).as_posix()
        except ValueError:
            return str(p)

    def build_settings_box(self, title, fields):
        box = QGroupBox(title)
        form = QFormLayout(box)
        cfg = self.s.cfg.config
        for key, label, kind, lo, hi, dec in fields:
            if kind == "curve":
                w = CurveEdit(cfg[key])
                w.changed.connect(lambda v, k=key: self.setting_changed(k, v))
                form.addRow(QLabel(label))
                form.addRow(w)
                self.setting_widgets.setdefault(key, []).append(w)
                continue
            if kind == "rgb":
                w = RgbEdit(cfg[key])
                w.changed.connect(lambda v, k=key: self.setting_changed(k, v))
            elif kind == "list":
                w = QLineEdit(", ".join(cfg[key]))
                w.setToolTip("Comma separated; the first font installed is used")
                w.editingFinished.connect(lambda k=key, w=w: self.setting_changed(
                    k, [x.strip() for x in w.text().split(",") if x.strip()]))
            elif kind == "float":
                w = QDoubleSpinBox()
                w.setDecimals(dec)
                w.setRange(lo, hi)
                w.setSingleStep(10 ** -dec * 10)
                w.setValue(cfg[key])
                w.valueChanged.connect(lambda v, k=key: self.setting_changed(k, v))
            else:
                w = QSpinBox()
                w.setRange(lo, hi)
                w.setValue(int(cfg[key] or 0))
                w.valueChanged.connect(lambda v, k=key: self.setting_changed(k, v))
            if isinstance(w, (QSpinBox, QDoubleSpinBox)):
                w.setKeyboardTracking(False)       # apply on Enter / arrows, not every keystroke
            self.setting_widgets.setdefault(key, []).append(w)   # a key may be in several tabs
            form.addRow(label, w)
        return box

    # ---------- profile ----------
    def load_profile(self, name):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.s.load(name)
        finally:
            QApplication.restoreOverrideCursor()
        cfg = self.s.cfg
        if cfg.config.get("profile") != name:
            cfg.config["profile"] = name          # remember the last profile
            cfg.save_config()
        self.setWindowTitle(f"CLT Strain Analysis - {name}")

        self.data_page.show_profile(self.s, cfg.list_profiles(), name, self.rel)
        for p in self.step_pages:
            p.close_fig()
        ready = self.s.ready
        for k in range(1, self.tabs.count()):
            self.tabs.setTabEnabled(k, ready)
        if not ready:
            self.tabs.setCurrentIndex(0)
            self.set_enabled(False)
            return

        info = self.s.data.info
        self.step_rows = {int(st): i for i, st in enumerate(info.Step)}
        self.peaks = [i for i, lab in enumerate(info.Label) if lab.endswith("Peak")]
        for p in self.step_pages:
            p.set_profile(self.s, self.peaks)
        self.set_enabled(True)
        self.set_index(min(self.index, len(info) - 1), force=True)

    def set_enabled(self, on):
        for p in self.step_pages:
            p.set_enabled(on, self.task is not None)
        self.data_page.profile_combo.setEnabled(self.task is None)

    def tab_changed(self, _):
        page = self.current_step_page()
        if page is not None and self.s.ready:
            page.show_step(self.s, self.index)
            page.schedule_redraw()

    # ---------- steps ----------
    def set_index(self, i, force=False):
        if not self.s.ready:
            return
        i = max(0, min(int(i), len(self.s.data.info) - 1))
        if i == self.index and not force:
            return
        self.index = i
        for p in self.step_pages:
            p.show_step(self.s, i)
            p.schedule_redraw()

    def step_by(self, d):
        if self.s.ready and self.current_step_page() is not None:
            self.set_index(self.index + d)

    def spin_changed(self, step):
        if step in self.step_rows:
            self.set_index(self.step_rows[step])

    def jump_peak(self, direction):
        if not self.s.ready or not self.peaks or self.current_step_page() is None:
            return
        if direction > 0:
            nxt = [p for p in self.peaks if p > self.index]
            self.set_index(nxt[0] if nxt else self.peaks[-1])
        else:
            prv = [p for p in self.peaks if p < self.index]
            self.set_index(prv[-1] if prv else self.peaks[0])

    # ---------- settings ----------
    def redraw_all(self):
        for p in self.step_pages:
            p.close_fig()
            p.schedule_redraw()

    def setting_changed(self, key, value):
        cfg = self.s.cfg
        if key == "workers":
            value = value or None                  # 0 -> all cores
        if cfg.config.get(key) == value:
            return
        cfg.config[key] = value
        cfg.save_config()
        self.show_setting(key, value, edited=True)
        if key in SHEAR_KEYS:
            self.shear_changed()
        elif key in STRUT_KEYS:
            self.strut_timer.start()          # recompute once the clicking stops
        elif key not in NO_REDRAW:
            self.redraw_all()

    def strut_changed(self):
        """emax or the sections changed: recompute θavg, sections, Cy, εm and redraw."""
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.s.update_strut()
        finally:
            QApplication.restoreOverrideCursor()
        if self.s.ready:
            for p in self.step_pages:
                p.show_step(self.s, self.index)
        self.redraw_all()

    def show_setting(self, key, v, edited=False):
        """Put a value in every widget of that key (without signals). edited: the value
        comes from a widget, so a curve table (shown once, maybe with blank rows) is left alone."""
        for w in self.setting_widgets.get(key, []):
            if edited and isinstance(w, CurveEdit):
                continue
            w.blockSignals(True)
            if isinstance(w, QLineEdit):
                w.setText(", ".join(v))
            elif isinstance(w, (RgbEdit, CurveEdit)):
                w.setValue(v)
            else:
                w.setValue(v or 0)
            w.blockSignals(False)

    def shear_changed(self):
        """Thickness or stress-strain curve changed: recompute σm and Vc (fast) and redraw."""
        if not self.s.ready:
            return
        self.s.update_shear()
        for p in self.step_pages:
            p.show_step(self.s, self.index)
        self.shear_page.close_fig()
        self.shear_page.schedule_redraw()

    def reset_settings(self, keys):
        cfg = self.s.cfg
        for key in keys:
            cfg.config[key] = CONFIG_DEFAULT[key]
            self.show_setting(key, CONFIG_DEFAULT[key])
        cfg.save_config()
        if STRUT_KEYS & set(keys):
            self.strut_changed()
        elif SHEAR_KEYS & set(keys):
            self.shear_changed()
        else:
            self.redraw_all()
        self.log("Settings reset to defaults.")

    # ---------- export ----------
    def save_current(self, page):
        s = self.s
        r = s.data.info.iloc[self.index]
        suffix = {"plot": "", "sections": "_sections", "strut": "_eqstrut", "region": "_region",
                  "width": "_eqwidth", "shear": "_shear"}[page.style]
        out = s.out_dir / "preview" / f"{s.tag}_step_{r.Step:04d}{suffix}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        fig = page.new_figure()
        page.draw_step(fig, self.index)
        try:
            fig.save(out)
        except PermissionError:
            QMessageBox.warning(self, "Save image", f"Cannot write {out.name}. Is it open somewhere?")
            return
        finally:
            fig.close()
        self.log(f"Saved {self.rel(out)}")

    def write_excel_only(self, page):
        s = self.s
        out = s.out_dir / f"CLT Results {s.sheet}.xlsx"
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            write_excel(out, s.data, s.res)
        except PermissionError:
            QMessageBox.warning(self, "Write Excel", f"Cannot write {out.name}. Is it open in Excel?")
            return
        finally:
            QApplication.restoreOverrideCursor()
        self.log(f"Saved {self.rel(out)} (sheet strut: sigma_m_MPa, Vc_kN)")

    def process_all(self, page):
        if page.shear:
            return self.write_excel_only(page)
        s = self.s
        n = len(s.data.info)
        dpi = s.cfg.config["dpi"]
        folder = f"{s.tag}_{page.folder}"
        est = SEC_PER_FRAME_300DPI * (dpi / 300) ** 2 * n / max(1, s.workers)
        ans = QMessageBox.question(
            self, "Process all",
            f"Write the Excel results and {n} images ({dpi} DPI, {s.workers} processes, "
            f"about {max(1, round(est / 60))} min) to\n{self.rel(s.out_dir)}/  ({folder}/) ?\n\n"
            "Existing files there are overwritten.")
        if ans != QMessageBox.Yes:
            return

        data, res, image, workers = s.data, s.res, s.image, s.workers
        layout = s.cfg.layout(style=page.style)
        out_dir, tag, sheet = s.out_dir, s.tag, s.sheet

        def job(progress, cancelled):
            start = time.time()
            progress(0, n, "Writing Excel ...")
            write_excel(out_dir / f"CLT Results {sheet}.xlsx", data, res)
            all_dir = out_dir / folder
            all_dir.mkdir(parents=True, exist_ok=True)
            render_frames(frame_jobs(data, res, all_dir, tag), layout, image, workers,
                          progress=lambda d, t: progress(d, t, f"Images {d} / {t}"), cancelled=cancelled)
            k = copy_cyc_frames(data, all_dir, out_dir / f"{folder}_cyc", tag)
            return f"Done: Excel + {n} images + {k} cyc copies in {time.time() - start:.0f} s."

        self.task = Task(job)
        self.task_page = page
        self.task.signals.progress.connect(page.task_progress)
        self.task.signals.done.connect(lambda m: self.task_finished(m, ok=True))
        self.task.signals.failed.connect(lambda m: self.task_finished(m, ok=False))
        page.task_started(n)
        self.set_enabled(True)
        self.pool.start(self.task)

    def cancel_task(self):
        if self.task:
            self.task.cancel_event.set()
            self.task_page.cancel_btn.setEnabled(False)
            self.task_page.progress_text.setText("Cancelling ...")

    def task_finished(self, msg, ok):
        self.task = None
        self.task_page.task_finished(msg, ok)
        self.set_enabled(self.s.ready)
        self.log(msg)

    def closeEvent(self, event):
        if self.task:
            ans = QMessageBox.question(self, "Quit", "Processing is still running. Stop it and quit?")
            if ans != QMessageBox.Yes:
                event.ignore()
                return
            self.task.cancel_event.set()
            self.pool.waitForDone(10000)
        for p in self.step_pages:
            p.close_fig()
        event.accept()


def main(root):
    app = QApplication.instance() or QApplication([])
    app.setApplicationName("CLT Strain Analysis")
    win = MainWindow(root)
    win.show()
    app.exec()
