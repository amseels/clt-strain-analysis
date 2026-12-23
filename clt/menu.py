"""
Interactive text menu: choose a profile once, then preview steps or process
everything. All settings live in settings/*.json (see README).

Only standard input/print, so it works in any terminal (Windows, macOS, Linux).
"""

import os
import subprocess
import sys
import time
from pathlib import Path

from .core import load_rosettes, principal_strain
from .output import copy_cyc_frames, frame_jobs, render_frames, render_step, write_excel
from .plot import QuiverFigure
from .settings import PROFILE_DEFAULT, Settings, read_json

SEC_PER_FRAME_300DPI = 0.6     # measured on one core


# ============================================================
# Session: settings + loaded data
# ============================================================
class Session:
    def __init__(self, root):
        self.root = Path(root)
        self.cfg = Settings(root)
        self.data = None
        self.res = None
        self.error = ""

    @property
    def sheet(self):
        return self.cfg.profile["sheet"]

    @property
    def image(self):
        """Background image to draw, or None when not set / not found."""
        p = self.cfg.path("image")
        return p if p and p.exists() else None

    @property
    def tag(self):
        return self.cfg.profile["tag"]

    @property
    def workers(self):
        return self.cfg.workers

    @property
    def layout(self):
        return self.cfg.layout()

    @property
    def out_dir(self):
        return self.root / "output" / self.cfg.name / self.sheet

    @property
    def ready(self):
        return self.data is not None

    def load(self, profile):
        """Read the profile and its sheet."""
        self.cfg.use(profile)
        self.load_data()

    def load_data(self):
        """Read the sheet named in the current profile."""
        self.data, self.res, self.error = None, None, ""
        if self.cfg.profile_error:
            self.error = self.cfg.profile_error
            return
        excel = self.cfg.path("excel")
        if not excel or not excel.exists():
            self.error = f"file Excel tidak ditemukan: {self.cfg.profile['excel']}"
            return
        print(f"  membaca {excel.name} / {self.sheet} ...")
        try:
            data = load_rosettes(excel, self.sheet, self.cfg.profile["first_strain_col"], self.cfg.n_rosette)
            if len(data.info) == 0:
                raise ValueError("tidak ada baris step")
        except Exception as e:
            self.error = f"sheet '{self.sheet}' tidak bisa dibaca: {e}"
            return
        self.data = data
        self.res = principal_strain(data.Ea, data.Eb, data.Ec)


# ============================================================
# Small helpers
# ============================================================
def line(char="-", n=64):
    print(char * n)


def ask_yes(prompt, default=True):
    d = "Y/n" if default else "y/N"
    ans = input(f"{prompt} [{d}]: ").strip().lower()
    return default if not ans else ans in ("y", "ya", "yes")


def open_file(path):
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)  # noqa: S606
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:  # no viewer: the path is already printed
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
        return Path(path).relative_to(root).as_posix()
    except ValueError:
        return str(path)


# ============================================================
# Start: choose a profile
# ============================================================
def profile_summary(cfg, name):
    try:
        p = read_json(cfg.profile_path(name), PROFILE_DEFAULT)
    except ValueError as e:
        return f"! {e}"
    n = len(p["x_gauge"]) * len(p["y_gauge"])
    return f"{Path(p['excel']).name or '-'} / {p['sheet'] or '-'}, {n} rosette"


def ask_profile(cfg):
    names = cfg.list_profiles()
    default = cfg.default_profile
    if len(names) == 1:
        return names[0]
    width = max(len(n) for n in names)
    print("\nProfil spesimen (settings/profiles/):")
    for k, n in enumerate(names, 1):
        print(f"  {k}) {n:<{width}}  {profile_summary(cfg, n)}")
    while True:
        ans = input(f"Pilih profil [Enter = {default}]: ").strip()
        if not ans:
            return default
        if ans.isdigit() and 1 <= int(ans) <= len(names):
            return names[int(ans) - 1]
        if ans in names:
            return ans
        print("  ! pilihan tidak ada")


# ============================================================
# Actions
# ============================================================
def list_cyc(s):
    rows = s.data.info[s.data.info.cyc != ""]
    items = [f"{r.Step:>4} {r.cyc:<5} {r['Drift (%)']:+6.2f}%" for _, r in rows.iterrows()]
    for k in range(0, len(items), 4):
        print("   " + "   ".join(items[k:k + 4]))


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
        out = save_preview(s, i)
        if ask_yes("  Buka gambarnya?"):
            open_file(out)


def save_preview(s, i):
    """Draw row i to output/<profile>/<sheet>/preview/ and return the path."""
    step = s.data.info.Step[i]
    out = s.out_dir / "preview" / f"{s.tag}_step_{step:04d}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    fig = QuiverFigure(s.layout, s.image)
    render_step(fig, s.data, s.res, i)
    fig.save(out)
    fig.close()
    print(f"  disimpan: {rel(out, s.root)}")
    return out


def preview_step(s, step):
    """Batch mode: draw one step by its number."""
    idx = s.data.info.index[s.data.info.Step == step]
    if len(idx) == 0:
        sys.exit(f"! step {step} tidak ada")
    return save_preview(s, int(idx[0]))


def process_all(s, confirm=True):
    """Excel results + one image per step + copies of the cyc steps."""
    n = len(s.data.info)
    dpi = s.cfg.config["dpi"]
    est = SEC_PER_FRAME_300DPI * (dpi / 300) ** 2 * n / max(1, s.workers)
    print(f"\n  Excel + {n} gambar, DPI {dpi}, {s.workers} proses, perkiraan ~{max(1, round(est / 60))} menit")
    print(f"  ke: {rel(s.out_dir, s.root)}/")
    if s.image is None:
        print("  (tanpa gambar background)")
    if confirm and not ask_yes("  Lanjut?"):
        return

    xlsx = s.out_dir / f"CLT Results {s.sheet}.xlsx"
    try:
        write_excel(xlsx, s.data, s.res)
    except PermissionError:
        print(f"  ! {xlsx.name} sedang dibuka di Excel? Tutup dulu lalu coba lagi.")
        return
    print(f"  Excel: {rel(xlsx, s.root)}")

    all_dir = s.out_dir / f"{s.tag}_Quiver"
    all_dir.mkdir(parents=True, exist_ok=True)
    start = time.time()
    render_frames(frame_jobs(s.data, s.res, all_dir, s.tag), s.layout, s.image, s.workers,
                  progress=lambda d, t: progress_bar(d, t, start))
    k = copy_cyc_frames(s.data, all_dir, s.out_dir / f"{s.tag}_Quiver_cyc", s.tag)
    print(f"  Gambar: {n} di {s.tag}_Quiver/, {k} salinan di {s.tag}_Quiver_cyc/ "
          f"({time.time() - start:.0f} detik)")


# ============================================================
# Main loop
# ============================================================
def header(s):
    cfg = s.cfg
    line("=")
    print(" CLT Strain Analysis - regangan utama minimum")
    line("=")
    print(f" Profil : {cfg.name}   (settings/profiles/{cfg.name}.json)")
    if s.ready:
        info = s.data.info
        im = cfg.path("image")
        im_txt = "(tanpa gambar)" if not im else (im.name if im.exists() else f"(belum ada: {cfg.profile['image']})")
        print(f" Data   : {cfg.path('excel').name} / {s.sheet}")
        print(f"          {len(info)} step, {len(s.data.names)} rosette, {(info.cyc != '').sum()} step cyc")
        print(f" Gambar : {im_txt}")
        print(f" Output : {rel(s.out_dir, s.root)}")
        print(f" DPI {cfg.config['dpi']} | {s.workers} proses | prefix '{s.tag}'   (settings/config.json)")
    line()


def main_menu(root):
    s = Session(root)
    (s.root / "data").mkdir(exist_ok=True)
    s.load(ask_profile(s.cfg))

    if not s.ready:
        print()
        header(s)
        print(f" ! {s.error}")
        print(f"   Perbaiki settings/profiles/{s.cfg.name}.json lalu jalankan lagi.")
        return

    while True:
        print()
        header(s)
        print("  1) Preview satu step")
        print("  2) Proses semua (Excel + gambar semua step)")
        print("  0) Keluar")
        ans = input("Pilih: ").strip()
        try:
            if ans == "1":
                preview(s)
            elif ans == "2":
                process_all(s)
                input("\nTekan Enter untuk kembali ke menu...")
            elif ans == "0":
                print("Selesai.")
                return
        except KeyboardInterrupt:
            print("\n  dibatalkan")
        except Exception as e:
            print(f"\n  ! error: {e}")
