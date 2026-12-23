"""
Interactive text menu. Only standard input/print, so it works in any terminal
(Windows cmd/PowerShell, macOS, Linux).
"""

import os
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from .core import load_rosettes, principal_strain
from .output import copy_cyc_frames, frame_jobs, render_frames, render_step, write_excel
from .plot import Layout, QuiverFigure

EXCEL_EXT = (".xlsx", ".xlsm", ".xls")
IMAGE_EXT = (".png", ".jpg", ".jpeg")
SEC_PER_FRAME_300DPI = 0.6     # measured on one core


# ============================================================
# Session state
# ============================================================
@dataclass
class Session:
    root: Path
    excel: Path = None
    sheet: str = None
    image: Path = None
    tag: str = "S"
    workers: int = field(default_factory=lambda: os.cpu_count() or 1)
    layout: Layout = field(default_factory=Layout)
    data: object = None
    res: dict = None

    @property
    def data_dir(self):
        return self.root / "data"

    @property
    def out_dir(self):
        return self.root / "output" / self.sheet

    @property
    def ready(self):
        return self.data is not None


# ============================================================
# Small input helpers
# ============================================================
def line(char="-", n=60):
    print(char * n)


def ask(prompt, default=None):
    suffix = f" [{default}]" if default not in (None, "") else ""
    ans = input(f"{prompt}{suffix}: ").strip()
    return ans if ans else ("" if default is None else str(default))


def ask_yes(prompt, default=True):
    d = "Y/n" if default else "y/N"
    ans = input(f"{prompt} [{d}]: ").strip().lower()
    return default if not ans else ans in ("y", "ya", "yes")


def ask_int(prompt, default, lo=None, hi=None):
    while True:
        ans = ask(prompt, default)
        try:
            v = int(ans)
        except ValueError:
            print("  ! masukkan angka")
            continue
        if (lo is not None and v < lo) or (hi is not None and v > hi):
            print(f"  ! harus antara {lo} dan {hi}")
            continue
        return v


def choose(title, options, allow_other=False):
    """Numbered list. Returns index, 'other' or None (back)."""
    print(f"\n{title}")
    for k, opt in enumerate(options, 1):
        print(f"  {k}) {opt}")
    if allow_other:
        print("  p) ketik path sendiri")
    print("  0) kembali")
    while True:
        ans = input("Pilih: ").strip().lower()
        if ans in ("0", ""):
            return None
        if allow_other and ans == "p":
            return "other"
        if ans.isdigit() and 1 <= int(ans) <= len(options):
            return int(ans) - 1
        print("  ! pilihan tidak ada")


def pause():
    input("\nTekan Enter untuk kembali ke menu...")


def open_file(path):
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)  # noqa: S606
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:  # viewer missing: just report the path
        print(f"  (tidak bisa membuka otomatis: {e})")


def progress_bar(done, total, start):
    w = 30
    fill = int(w * done / total)
    el = time.time() - start
    eta = el / done * (total - done) if done else 0
    print(f"\r  [{'#' * fill}{'.' * (w - fill)}] {done}/{total}  "
          f"{el:5.0f}s  sisa ~{eta:4.0f}s", end="", flush=True)
    if done == total:
        print()


def rel(path, root):
    try:
        return str(Path(path).relative_to(root))
    except ValueError:
        return str(path)


# ============================================================
# Actions
# ============================================================
def pick_excel(s):
    files = sorted(p for p in s.data_dir.glob("*") if p.suffix.lower() in EXCEL_EXT
                   and not p.name.startswith("~$"))
    k = choose("File Excel di folder data/:", [p.name for p in files], allow_other=True)
    if k is None:
        return
    path = Path(ask("Path file Excel")) if k == "other" else files[k]
    if not path.exists():
        print(f"  ! file tidak ditemukan: {path}")
        return
    s.excel, s.sheet, s.data, s.res = path, None, None, None
    print(f"  file: {path.name}")
    pick_sheet(s)


def pick_sheet(s):
    if s.excel is None:
        print("  ! pilih file Excel dulu")
        return
    names = pd.ExcelFile(s.excel).sheet_names
    k = choose(f"Sheet di {s.excel.name}:", names)
    if k is None:
        return
    load_sheet(s, names[k])


def load_sheet(s, sheet):
    print(f"  membaca {sheet} ...")
    try:
        data = load_rosettes(s.excel, sheet)
        if len(data.info) == 0:
            raise ValueError("tidak ada baris step")
    except Exception as e:
        print(f"  ! sheet '{sheet}' tidak bisa dibaca sebagai data rosette: {e}")
        return
    s.sheet, s.data = sheet, data
    s.res = principal_strain(data.Ea, data.Eb, data.Ec)
    print(f"  OK: {len(data.info)} step, {len(data.names)} rosette, "
          f"{(data.info.cyc != '').sum()} step dengan cyc")


def pick_image(s):
    files = sorted(p for d in (s.data_dir, s.root) for p in d.glob("*") if p.suffix.lower() in IMAGE_EXT)
    opts = [rel(p, s.root) for p in files] + ["(tanpa gambar background)"]
    k = choose("Gambar background spesimen:", opts, allow_other=True)
    if k is None:
        return
    if k == "other":
        path = Path(ask("Path gambar"))
        if not path.exists():
            print(f"  ! file tidak ditemukan: {path}")
            return
        s.image = path
    else:
        s.image = None if k == len(files) else files[k]
    print(f"  background: {s.image.name if s.image else 'tidak ada'}")


def list_cyc(s):
    rows = s.data.info[s.data.info.cyc != ""]
    items = [f"{r.Step:>4} {r.cyc:<5} {r['Drift (%)']:+6.2f}%" for _, r in rows.iterrows()]
    cols = 4
    for k in range(0, len(items), cols):
        print("   " + "   ".join(items[k:k + cols]))


def find_step(s, text):
    info = s.data.info
    if text.lstrip("+-").isdigit() and not text.upper().endswith("P"):
        idx = info.index[info.Step == int(text)]
    else:
        idx = info.index[info.cyc.str.upper() == text.upper()]
    if len(idx) == 0:
        print(f"  ! step/cyc '{text}' tidak ada")
        return None
    if len(idx) > 1:
        steps = ", ".join(str(info.Step[i]) for i in idx[:12])
        print(f"  '{text}' ada di {len(idx)} step: {steps}{' ...' if len(idx) > 12 else ''}")
        return None
    return int(idx[0])


def preview(s):
    first, last = s.data.info.Step.iloc[0], s.data.info.Step.iloc[-1]
    print(f"\nStep {first}-{last}. Bisa juga ketik label cyc (mis. -17P).")
    print("Ketik 'c' untuk daftar step cyc, Enter untuk kembali.")
    while True:
        text = input("Step: ").strip()
        if not text:
            return
        if text.lower() == "c":
            list_cyc(s)
            continue
        i = find_step(s, text)
        if i is None:
            continue
        step = s.data.info.Step[i]
        out = s.out_dir / "preview" / f"{s.tag}_step_{step:04d}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        fig = QuiverFigure(s.layout, s.image)
        render_step(fig, s.data, s.res, i)
        fig.save(out)
        fig.close()
        print(f"  disimpan: {rel(out, s.root)}")
        if ask_yes("  Buka gambarnya?"):
            open_file(out)


def save_excel(s):
    out = s.out_dir / f"CLT Results {s.sheet}.xlsx"
    print(f"  menulis {rel(out, s.root)} ...")
    try:
        write_excel(out, s.data, s.res)
    except PermissionError:
        print("  ! file sedang dibuka di Excel? Tutup dulu lalu coba lagi.")
        return
    print("  OK: sheet emin, theta_deg, theta_min_deg, theta_opp_deg, eminx, eminy")


def render_all(s, confirm=True):
    n = len(s.data.info)
    est = SEC_PER_FRAME_300DPI * (s.layout.dpi / 300) ** 2 * n / max(1, s.workers)
    print(f"\n  {n} gambar, DPI {s.layout.dpi}, {s.workers} proses, perkiraan ~{est / 60:.0f} menit")
    print(f"  ke: {rel(s.out_dir, s.root)}/{s.tag}_Quiver/  dan  {s.tag}_Quiver_cyc/")
    if confirm and not ask_yes("  Lanjut?"):
        return
    all_dir = s.out_dir / f"{s.tag}_Quiver"
    all_dir.mkdir(parents=True, exist_ok=True)
    start = time.time()
    render_frames(frame_jobs(s.data, s.res, all_dir, s.tag), s.layout, s.image, s.workers,
                  progress=lambda d, t: progress_bar(d, t, start))
    k = copy_cyc_frames(s.data, all_dir, s.out_dir / f"{s.tag}_Quiver_cyc", s.tag)
    print(f"  OK: {n} gambar + {k} salinan cyc, {time.time() - start:.0f} detik")


def run_everything(s):
    n = len(s.data.info)
    if not ask_yes(f"  Tulis Excel lalu render {n} gambar?"):
        return
    save_excel(s)
    render_all(s, confirm=False)


def settings(s):
    while True:
        L = s.layout
        k = choose("Pengaturan:", [
            f"Prefix nama file        : {s.tag}",
            f"DPI gambar              : {L.dpi}",
            f"Jumlah proses (CPU)     : {s.workers}  (komputer ini punya {os.cpu_count()})",
            f"Margin di luar dinding  : {L.margin:g} mm",
        ])
        if k is None:
            return
        if k == 0:
            s.tag = ask("Prefix", s.tag) or s.tag
        elif k == 1:
            L.dpi = ask_int("DPI (150 = cepat, 300 = untuk laporan)", L.dpi, 50, 600)
        elif k == 2:
            s.workers = ask_int("Jumlah proses", s.workers, 1, os.cpu_count() or 1)
        elif k == 3:
            L.margin = ask_int("Margin (mm)", int(L.margin), 0, 2000)


def show_info(s):
    info, res = s.data.info, s.res
    print(f"\n  Sheet {s.sheet}: step {info.Step.iloc[0]}-{info.Step.iloc[-1]} ({len(info)} step)")
    print(f"  Rosette: {', '.join(s.data.names)}")
    print(f"  Drift: {info['Drift (%)'].min():+.2f}% s/d {info['Drift (%)'].max():+.2f}%")
    emin = res["emin"]
    i, j = np.unravel_index(np.nanargmin(emin), emin.shape)
    print(f"  emin terkecil: {emin[i, j]:.0f} microstrain (step {info.Step[i]}, {s.data.names[j]}), "
          f"panah {abs(emin[i, j]) * s.layout.scale:.0f} mm")
    n_tie = int(((s.data.Ea == s.data.Ec) & np.isfinite(res["theta"])).sum())
    n_nan = int(np.isnan(res["theta"]).sum())
    print(f"  Sel dengan Ea = Ec: {n_tie}  (arah mengikuti aturan MATLAB 'Ea > Ec')")
    if n_nan:
        print(f"  Sel tanpa arah (Ea = Ec dan gamma = 0): {n_nan}, tidak digambar")
    print("\n  Step dengan cyc:")
    list_cyc(s)


# ============================================================
# Main loop
# ============================================================
def header(s):
    line("=")
    print(" CLT Strain Analysis - regangan utama minimum")
    line("=")
    ex = s.excel.name if s.excel else "(belum dipilih)"
    sh = (f"{s.sheet}  ({len(s.data.info)} step)" if s.ready else "(belum dipilih)")
    im = s.image.name if s.image else "(tanpa gambar)"
    print(f" File   : {ex}")
    print(f" Sheet  : {sh}")
    print(f" Gambar : {im}")
    print(f" Output : {rel(s.out_dir, s.root) if s.sheet else '-'}")
    print(f" DPI {s.layout.dpi} | {s.workers} proses | prefix '{s.tag}'")
    line()


def auto_select(s):
    """Pick the only Excel in data/ (and EDITFRONT if present) so a fresh start is one step."""
    files = [p for p in s.data_dir.glob("*") if p.suffix.lower() in EXCEL_EXT and not p.name.startswith("~$")]
    if len(files) == 1:
        s.excel = files[0]
        names = pd.ExcelFile(s.excel).sheet_names
        if "EDITFRONT" in names:
            load_sheet(s, "EDITFRONT")
    images = [p for p in s.data_dir.glob("*") if p.suffix.lower() in IMAGE_EXT]
    if len(images) == 1:
        s.image = images[0]


def main_menu(root):
    s = Session(Path(root))
    s.data_dir.mkdir(exist_ok=True)
    auto_select(s)

    need = " (pilih sheet dulu)"
    while True:
        print()
        header(s)
        items = [
            ("Pilih file Excel", pick_excel, False),
            ("Pilih sheet", pick_sheet, False),
            ("Pilih gambar background", pick_image, False),
            ("Info data", show_info, True),
            ("Preview satu step", preview, True),
            ("Simpan hasil ke Excel", save_excel, True),
            ("Render semua step (+ salin step cyc)", render_all, True),
            ("Jalankan semua (Excel + render)", run_everything, True),
            ("Pengaturan", settings, False),
        ]
        for k, (label, _, needs_data) in enumerate(items, 1):
            print(f"  {k}) {label}{need if needs_data and not s.ready else ''}")
        print("  0) Keluar")
        ans = input("Pilih menu: ").strip()
        if ans == "0":
            print("Selesai.")
            return
        if not ans.isdigit() or not 1 <= int(ans) <= len(items):
            continue
        label, action, needs_data = items[int(ans) - 1]
        if needs_data and not s.ready:
            print("  ! pilih file Excel dan sheet dulu (menu 1/2)")
            pause()
            continue
        try:
            action(s)
        except KeyboardInterrupt:
            print("\n  dibatalkan")
        except Exception as e:
            print(f"\n  ! error: {e}")
        if action not in (preview, settings):
            pause()
