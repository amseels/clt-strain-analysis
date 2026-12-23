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

from .output import copy_cyc_frames, frame_jobs, render_frames, render_step, write_excel
from .plot import QuiverFigure
from .session import Session
from .settings import PROFILE_DEFAULT, read_json

SEC_PER_FRAME_300DPI = 0.6     # measured on one core


# ============================================================
# Small helpers
# ============================================================
def line(char="-", n=64):
    print(char * n)


def ask_yes(prompt, default=True):
    d = "Y/n" if default else "y/N"
    ans = input(f"{prompt} [{d}]: ").strip().lower()
    return default if not ans else ans in ("y", "yes")


def open_file(path):
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)  # noqa: S606
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:  # no viewer: the path is already printed
        print(f"  (could not open it automatically: {e})")


def progress_bar(done, total, start):
    w = 30
    fill = int(w * done / total)
    el = time.time() - start
    eta = el / done * (total - done) if done else 0
    print(f"\r  [{'#' * fill}{'.' * (w - fill)}] {done}/{total}  "
          f"{el:5.0f}s  left ~{eta:4.0f}s", end="", flush=True)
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
    return f"{Path(p['excel']).name or '-'} / {p['sheet'] or '-'}, {n} rosettes"


def ask_profile(cfg):
    names = cfg.list_profiles()
    default = cfg.default_profile
    if len(names) == 1:
        return names[0]
    width = max(len(n) for n in names)
    print("\nSpecimen profiles (settings/profiles/):")
    for k, n in enumerate(names, 1):
        print(f"  {k}) {n:<{width}}  {profile_summary(cfg, n)}")
    while True:
        ans = input(f"Choose a profile [Enter = {default}]: ").strip()
        if not ans:
            return default
        if ans.isdigit() and 1 <= int(ans) <= len(names):
            return names[int(ans) - 1]
        if ans in names:
            return ans
        print("  ! no such option")


# ============================================================
# Actions
# ============================================================
def list_cyc(s):
    rows = s.data.info[s.data.info.cyc != ""]
    items = [f"{r.Step:>4} {r.cyc:<5} {r.Label:<20}" for _, r in rows.iterrows()]
    for k in range(0, len(items), 3):
        print("   " + "   ".join(items[k:k + 3]).rstrip())


def find_step(s, text):
    info = s.data.info
    if text.lstrip("+-").isdigit() and not text.upper().endswith("P"):
        idx = info.index[info.Step == int(text)]
    else:
        idx = info.index[info.cyc.str.upper() == text.upper()]
    if len(idx) == 0:
        print(f"  ! no step/cyc '{text}'")
        return None
    if len(idx) > 1:
        steps = ", ".join(str(info.Step[i]) for i in idx[:12])
        print(f"  '{text}' matches {len(idx)} steps: {steps}{' ...' if len(idx) > 12 else ''}")
        return None
    return int(idx[0])


def preview(s):
    first, last = s.data.info.Step.iloc[0], s.data.info.Step.iloc[-1]
    print(f"\nSteps {first}-{last}. You can also type a cyc label (e.g. -17P).")
    print("Type 'c' to list the cyc steps, Enter to go back.")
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
        if ask_yes("  Open the image?"):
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
    print(f"  saved: {rel(out, s.root)}")
    return out


def preview_step(s, step):
    """Batch mode: draw one step by its number."""
    idx = s.data.info.index[s.data.info.Step == step]
    if len(idx) == 0:
        sys.exit(f"! no step {step}")
    return save_preview(s, int(idx[0]))


def process_all(s, confirm=True):
    """Excel results + one image per step + copies of the cyc steps."""
    n = len(s.data.info)
    dpi = s.cfg.config["dpi"]
    est = SEC_PER_FRAME_300DPI * (dpi / 300) ** 2 * n / max(1, s.workers)
    print(f"\n  Excel + {n} images, DPI {dpi}, {s.workers} processes, about {max(1, round(est / 60))} min")
    print(f"  to: {rel(s.out_dir, s.root)}/")
    if s.image is None:
        print("  (no background image)")
    if confirm and not ask_yes("  Continue?"):
        return

    xlsx = s.out_dir / f"CLT Results {s.sheet}.xlsx"
    try:
        write_excel(xlsx, s.data, s.res)
    except PermissionError:
        print(f"  ! is {xlsx.name} open in Excel? Close it and try again.")
        return
    print(f"  Excel: {rel(xlsx, s.root)}")

    all_dir = s.out_dir / f"{s.tag}_Quiver"
    all_dir.mkdir(parents=True, exist_ok=True)
    start = time.time()
    render_frames(frame_jobs(s.data, s.res, all_dir, s.tag), s.layout, s.image, s.workers,
                  progress=lambda d, t: progress_bar(d, t, start))
    k = copy_cyc_frames(s.data, all_dir, s.out_dir / f"{s.tag}_Quiver_cyc", s.tag)
    print(f"  Images: {n} in {s.tag}_Quiver/, {k} copies in {s.tag}_Quiver_cyc/ "
          f"({time.time() - start:.0f} s)")


# ============================================================
# Main loop
# ============================================================
def header(s):
    cfg = s.cfg
    line("=")
    print(" CLT Strain Analysis - minimum principal strain")
    line("=")
    print(f" Profile: {cfg.name}   (settings/profiles/{cfg.name}.json)")
    if s.ready:
        info = s.data.info
        im = cfg.path("image")
        im_txt = "(none)" if not im else (im.name if im.exists() else f"(not found: {cfg.profile['image']})")
        print(f" Data   : {cfg.path('excel').name} / {s.sheet}")
        print(f"          {len(info)} steps, {len(s.data.names)} rosettes, {(info.cyc != '').sum()} cyc steps")
        print(f" Image  : {im_txt}")
        print(f" Output : {rel(s.out_dir, s.root)}")
        print(f" DPI {cfg.config['dpi']} | {s.workers} processes | prefix '{s.tag}'   (settings/config.json)")
    line()


def main_menu(root):
    s = Session(root)
    (s.root / "data").mkdir(exist_ok=True)
    s.load(ask_profile(s.cfg))

    if not s.ready:
        print()
        header(s)
        print(f" ! {s.error}")
        print(f"   Fix settings/profiles/{s.cfg.name}.json and run again.")
        return

    while True:
        print()
        header(s)
        print("  1) Preview one step")
        print("  2) Process all (Excel + image of every step)")
        print("  0) Exit")
        ans = input("Choose: ").strip()
        try:
            if ans == "1":
                preview(s)
            elif ans == "2":
                process_all(s)
                input("\nPress Enter to return to the menu...")
            elif ans == "0":
                print("Done.")
                return
        except KeyboardInterrupt:
            print("\n  cancelled")
        except Exception as e:
            print(f"\n  ! error: {e}")
