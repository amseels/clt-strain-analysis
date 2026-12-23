"""
Qt desktop app: choose a specimen profile, browse the steps with a live preview,
change the drawing settings (saved to settings/config.json) and export.

The preview is drawn by the same QuiverFigure as the exported images, so what
is on screen is what ends up in the PNG files.
"""

import io
import os
import threading
import time
import traceback
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QApplication, QComboBox, QDoubleSpinBox, QFormLayout, QGroupBox,
                               QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox,
                               QProgressBar, QPushButton, QScrollArea, QSizePolicy, QSlider,
                               QSpinBox, QVBoxLayout, QWidget)

from .output import Cancelled, copy_cyc_frames, frame_jobs, render_frames, write_excel
from .plot import QuiverFigure, step_title
from .session import Session
from .settings import CONFIG_DEFAULT

SEC_PER_FRAME_300DPI = 0.6     # measured on one core

# config.json keys shown in the settings panel: (key, label, kind, min, max, decimals)
SETTING_GROUPS = [
    ("Drawing (all specimens)", [
        ("scale", "Arrow scale (mm per µε)", "float", 0.0001, 10.0, 4),
        ("strain_ref", "Scale bar (µε)", "int", 1, 100000, 0),
        ("margin", "Space around the wall (mm)", "int", 0, 5000, 0),
        ("head_len", "Arrow head length (mm)", "int", 1, 500, 0),
        ("head_wid", "Arrow head width (mm)", "int", 1, 500, 0),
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
NO_REDRAW = {"dpi", "workers"}   # settings that do not change the picture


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
# Preview area
# ============================================================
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
# Main window
# ============================================================
class MainWindow(QMainWindow):
    def __init__(self, root):
        super().__init__()
        self.s = Session(root, log=self.log)
        self.root = Path(root)
        self.fig = None             # QuiverFigure for the preview, rebuilt when settings change
        self.index = 0              # current row in data.info
        self.task = None
        self.pool = QThreadPool.globalInstance()
        self.setting_widgets = {}

        self.redraw_timer = QTimer(self, singleShot=True, interval=40)
        self.redraw_timer.timeout.connect(self.render_preview)

        self.build_ui()
        self.resize(1400, 860)
        self.load_profile(self.s.cfg.default_profile)

    # ---------- layout ----------
    def build_ui(self):
        panel = QWidget()
        col = QVBoxLayout(panel)
        col.addWidget(self.build_profile_box())
        col.addWidget(self.build_step_box())
        for title, fields in SETTING_GROUPS:
            col.addWidget(self.build_settings_box(title, fields))
        reset = QPushButton("Reset drawing settings to defaults")
        reset.clicked.connect(self.reset_settings)
        col.addWidget(reset)
        col.addWidget(self.build_export_box())
        col.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidget(panel)
        scroll.setWidgetResizable(True)
        scroll.setFixedWidth(390)

        self.preview = PreviewLabel()
        self.preview.resized.connect(self.schedule_redraw)

        central = QWidget()
        row = QHBoxLayout(central)
        row.addWidget(scroll)
        row.addWidget(self.preview, 1)
        self.setCentralWidget(central)

        for key, delta in (("Left", -1), ("Right", 1), ("Shift+Left", -10), ("Shift+Right", 10)):
            QShortcut(QKeySequence(key), self, lambda d=delta: self.step_by(d))
        QShortcut(QKeySequence("PgUp"), self, lambda: self.jump_peak(-1))
        QShortcut(QKeySequence("PgDown"), self, lambda: self.jump_peak(1))

    def build_profile_box(self):
        box = QGroupBox("Specimen profile")
        lay = QVBoxLayout(box)
        row = QHBoxLayout()
        self.profile_combo = QComboBox()
        self.profile_combo.activated.connect(lambda _: self.load_profile(self.profile_combo.currentText()))
        reload = QPushButton("Reload")
        reload.setToolTip("Read the profile JSON and the Excel file again")
        reload.clicked.connect(lambda: self.load_profile(self.s.cfg.name))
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
        open_settings.setToolTip("Profiles are edited as JSON files in settings/profiles/")
        open_settings.clicked.connect(lambda: self.open_folder(self.s.cfg.dir))
        lay.addWidget(open_settings)
        return box

    def build_step_box(self):
        box = QGroupBox("Step")
        lay = QVBoxLayout(box)
        self.step_label = QLabel()
        f = QFont()
        f.setPointSize(f.pointSize() + 3)
        f.setBold(True)
        self.step_label.setFont(f)
        lay.addWidget(self.step_label)
        self.step_detail = QLabel()
        self.step_detail.setStyleSheet("color: #555;")
        lay.addWidget(self.step_detail)

        self.slider = QSlider(Qt.Horizontal)
        self.slider.valueChanged.connect(self.set_index)
        lay.addWidget(self.slider)

        row = QHBoxLayout()
        prev_b, next_b = QPushButton("◀"), QPushButton("▶")
        prev_b.setFixedWidth(36)
        next_b.setFixedWidth(36)
        prev_b.clicked.connect(lambda: self.step_by(-1))
        next_b.clicked.connect(lambda: self.step_by(1))
        self.step_spin = QSpinBox()
        self.step_spin.setPrefix("Step ")
        self.step_spin.valueChanged.connect(self.spin_changed)
        row.addWidget(prev_b)
        row.addWidget(self.step_spin, 1)
        row.addWidget(next_b)
        lay.addLayout(row)

        self.peak_combo = QComboBox()
        self.peak_combo.activated.connect(self.peak_chosen)
        lay.addWidget(self.peak_combo)
        hint = QLabel("Keys: ← → step, Shift+← → 10 steps, PgUp/PgDn peaks")
        hint.setStyleSheet("color: #777; font-size: 11px;")
        lay.addWidget(hint)
        return box

    def build_settings_box(self, title, fields):
        box = QGroupBox(title)
        form = QFormLayout(box)
        cfg = self.s.cfg.config
        for key, label, kind, lo, hi, dec in fields:
            if kind == "list":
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
            if not isinstance(w, QLineEdit):
                w.setKeyboardTracking(False)       # apply on Enter / arrows, not every keystroke
            self.setting_widgets[key] = w
            form.addRow(label, w)
        return box

    def build_export_box(self):
        box = QGroupBox("Export")
        lay = QVBoxLayout(box)
        self.save_btn = QPushButton("Save this image")
        self.save_btn.clicked.connect(self.save_current)
        self.all_btn = QPushButton("Process all  (Excel + image of every step)")
        self.all_btn.clicked.connect(self.process_all)
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        self.progress_text = QLabel()
        self.progress_text.setWordWrap(True)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setVisible(False)
        self.cancel_btn.clicked.connect(self.cancel_task)
        open_out = QPushButton("Open output folder")
        open_out.clicked.connect(self.open_output)
        for w in (self.save_btn, self.all_btn, self.progress, self.progress_text, self.cancel_btn, open_out):
            lay.addWidget(w)
        return box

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

        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        self.profile_combo.addItems(cfg.list_profiles())
        self.profile_combo.setCurrentText(name)
        self.profile_combo.blockSignals(False)
        self.setWindowTitle(f"CLT Strain Analysis - {name}")

        self.close_fig()
        if not self.s.ready:
            self.info_label.setText(f"settings/profiles/{name}.json")
            self.note_label.setText("")
            self.preview.setPixmap(QPixmap())
            self.preview.setText(f"Cannot load the data of profile '{name}':\n\n{self.s.error}\n\n"
                                 f"Edit settings/profiles/{name}.json (button 'Open settings folder'),\n"
                                 "then press Reload.")
            self.set_enabled(False)
            return

        info = self.s.data.info
        n_peak = (info.Label.str.endswith("Peak")).sum()
        img = cfg.path("image")
        img_txt = "none" if not img else (img.name if img.exists() else f"not found ({cfg.profile['image']})")
        self.info_label.setText(
            f"<b>{cfg.path('excel').name}</b> / {self.s.sheet}<br>"
            f"{len(info)} steps, {len(self.s.data.names)} rosettes, {n_peak} peaks<br>"
            f"Background: {img_txt}<br>"
            f"Output: {self.rel(self.s.out_dir)}")
        self.note_label.setText("\n".join(f"Note: {n}" for n in self.s.data.notes))

        self.slider.blockSignals(True)
        self.slider.setRange(0, len(info) - 1)
        self.slider.blockSignals(False)
        self.step_spin.blockSignals(True)
        self.step_spin.setRange(int(info.Step.min()), int(info.Step.max()))
        self.step_spin.blockSignals(False)
        self.step_rows = {int(st): i for i, st in enumerate(info.Step)}
        self.peaks = [i for i, lab in enumerate(info.Label) if lab.endswith("Peak")]
        self.peak_combo.clear()
        self.peak_combo.addItem("Jump to peak ...")
        for i in self.peaks:
            self.peak_combo.addItem(f"{info.Label.iloc[i]}   (step {info.Step.iloc[i]})", i)
        self.set_enabled(True)
        self.set_index(min(self.index, len(info) - 1), force=True)

    def set_enabled(self, on):
        busy = self.task is not None
        for w in (self.slider, self.step_spin, self.peak_combo, self.save_btn):
            w.setEnabled(on)
        self.all_btn.setEnabled(on and not busy)

    # ---------- steps ----------
    def set_index(self, i, force=False):
        if not self.s.ready:
            return
        i = max(0, min(int(i), len(self.s.data.info) - 1))
        if i == self.index and not force:
            return
        self.index = i
        r = self.s.data.info.iloc[i]
        for w, v in ((self.slider, i), (self.step_spin, int(r.Step))):
            w.blockSignals(True)
            w.setValue(v)
            w.blockSignals(False)
        self.step_label.setText(r.Label or f"Step {r.Step}")
        extra = f"   cyc {r.cyc}" if r.cyc else ""
        self.step_detail.setText(f"Step {r.Step}   drift {r['Drift (%)']:+.2f}%{extra}")
        self.schedule_redraw()

    def step_by(self, d):
        if self.s.ready:
            self.set_index(self.index + d)

    def spin_changed(self, step):
        if step in self.step_rows:
            self.set_index(self.step_rows[step])

    def peak_chosen(self, k):
        if k > 0:
            self.set_index(self.peak_combo.itemData(k))
        self.peak_combo.setCurrentIndex(0)

    def jump_peak(self, direction):
        if not self.s.ready or not self.peaks:
            return
        if direction > 0:
            nxt = [p for p in self.peaks if p > self.index]
            self.set_index(nxt[0] if nxt else self.peaks[-1])
        else:
            prv = [p for p in self.peaks if p < self.index]
            self.set_index(prv[-1] if prv else self.peaks[0])

    # ---------- preview ----------
    def close_fig(self):
        if self.fig is not None:
            self.fig.close()
            self.fig = None

    def schedule_redraw(self):
        self.redraw_timer.start()

    def render_preview(self):
        if not self.s.ready:
            return
        if self.fig is None:
            self.fig = QuiverFigure(self.s.layout, self.s.image)
        r = self.s.data.info.iloc[self.index]
        self.fig.draw(self.s.res["eminx"][self.index], self.s.res["eminy"][self.index],
                      step_title(r.Label, r.Step))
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

    # ---------- settings ----------
    def setting_changed(self, key, value):
        cfg = self.s.cfg
        if key == "workers":
            value = value or None                  # 0 -> all cores
        if cfg.config.get(key) == value:
            return
        cfg.config[key] = value
        cfg.save_config()
        if key not in NO_REDRAW:
            self.close_fig()
            self.schedule_redraw()

    def reset_settings(self):
        cfg = self.s.cfg
        for key, w in self.setting_widgets.items():
            v = CONFIG_DEFAULT[key]
            cfg.config[key] = v
            w.blockSignals(True)
            if isinstance(w, QLineEdit):
                w.setText(", ".join(v))
            else:
                w.setValue(v or 0)
            w.blockSignals(False)
        cfg.save_config()
        self.close_fig()
        self.schedule_redraw()
        self.log("Drawing settings reset to defaults.")

    # ---------- export ----------
    def save_current(self):
        s = self.s
        r = s.data.info.iloc[self.index]
        out = s.out_dir / "preview" / f"{s.tag}_step_{r.Step:04d}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        fig = QuiverFigure(s.layout, s.image)
        fig.draw(s.res["eminx"][self.index], s.res["eminy"][self.index], step_title(r.Label, r.Step))
        try:
            fig.save(out)
        except PermissionError:
            QMessageBox.warning(self, "Save image", f"Cannot write {out.name}. Is it open somewhere?")
            return
        finally:
            fig.close()
        self.log(f"Saved {self.rel(out)}")

    def process_all(self):
        s = self.s
        n = len(s.data.info)
        dpi = s.cfg.config["dpi"]
        est = SEC_PER_FRAME_300DPI * (dpi / 300) ** 2 * n / max(1, s.workers)
        ans = QMessageBox.question(
            self, "Process all",
            f"Write the Excel results and {n} images ({dpi} DPI, {s.workers} processes, "
            f"about {max(1, round(est / 60))} min) to\n{self.rel(s.out_dir)}/ ?\n\n"
            "Existing files there are overwritten.")
        if ans != QMessageBox.Yes:
            return

        data, res, layout, image, workers = s.data, s.res, s.layout, s.image, s.workers
        out_dir, tag, sheet = s.out_dir, s.tag, s.sheet

        def job(progress, cancelled):
            start = time.time()
            progress(0, n, "Writing Excel ...")
            write_excel(out_dir / f"CLT Results {sheet}.xlsx", data, res)
            all_dir = out_dir / f"{tag}_Quiver"
            all_dir.mkdir(parents=True, exist_ok=True)
            render_frames(frame_jobs(data, res, all_dir, tag), layout, image, workers,
                          progress=lambda d, t: progress(d, t, f"Images {d} / {t}"), cancelled=cancelled)
            k = copy_cyc_frames(data, all_dir, out_dir / f"{tag}_Quiver_cyc", tag)
            return f"Done: Excel + {n} images + {k} cyc copies in {time.time() - start:.0f} s."

        self.task = Task(job)
        self.task.signals.progress.connect(self.task_progress)
        self.task.signals.done.connect(lambda m: self.task_finished(m, ok=True))
        self.task.signals.failed.connect(lambda m: self.task_finished(m, ok=False))
        self.progress.setRange(0, n)
        self.progress.setValue(0)
        self.progress.setVisible(True)
        self.cancel_btn.setVisible(True)
        self.cancel_btn.setEnabled(True)
        self.all_btn.setEnabled(False)
        self.profile_combo.setEnabled(False)
        self.progress_text.setText("Starting ...")
        self.pool.start(self.task)

    def task_progress(self, done, total, msg):
        self.progress.setMaximum(total)
        self.progress.setValue(done)
        self.progress_text.setText(msg)

    def cancel_task(self):
        if self.task:
            self.task.cancel_event.set()
            self.cancel_btn.setEnabled(False)
            self.progress_text.setText("Cancelling ...")

    def task_finished(self, msg, ok):
        self.task = None
        self.progress.setVisible(False)
        self.cancel_btn.setVisible(False)
        self.profile_combo.setEnabled(True)
        self.set_enabled(self.s.ready)
        self.progress_text.setText(msg)
        self.progress_text.setStyleSheet("" if ok else "color: #b00020;")
        self.log(msg)

    def closeEvent(self, event):
        if self.task:
            ans = QMessageBox.question(self, "Quit", "Processing is still running. Stop it and quit?")
            if ans != QMessageBox.Yes:
                event.ignore()
                return
            self.task.cancel_event.set()
            self.pool.waitForDone(10000)
        self.close_fig()
        event.accept()


def main(root):
    app = QApplication.instance() or QApplication([])
    app.setApplicationName("CLT Strain Analysis")
    win = MainWindow(root)
    win.show()
    app.exec()
