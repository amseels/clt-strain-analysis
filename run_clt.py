"""
CLT strain analysis.

    python run_clt.py                     menu interaktif
    python run_clt.py --step 871          tanpa menu: satu gambar
    python run_clt.py --all               tanpa menu: Excel + semua gambar

Opsi lain: --excel, --sheet, --image, --tag, --dpi, --workers (lihat --help).
"""

import argparse
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def batch(args):
    from clt.menu import Session, load_sheet, progress_bar
    from clt.output import copy_cyc_frames, frame_jobs, render_frames, render_step, write_excel
    from clt.plot import QuiverFigure

    s = Session(ROOT, tag=args.tag, workers=args.workers)
    s.layout.dpi = args.dpi
    s.excel = Path(args.excel)
    s.image = Path(args.image) if args.image else None
    if s.image and not s.image.exists():
        print(f"! gambar tidak ditemukan: {s.image} (tanpa background)")
        s.image = None
    load_sheet(s, args.sheet)
    if not s.ready:
        sys.exit(1)

    if args.step is not None:
        idx = s.data.info.index[s.data.info.Step == args.step]
        if len(idx) == 0:
            sys.exit(f"! step {args.step} tidak ada")
        out = s.out_dir / "preview" / f"{s.tag}_step_{args.step:04d}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        fig = QuiverFigure(s.layout, s.image)
        render_step(fig, s.data, s.res, int(idx[0]))
        fig.save(out)
        print(f"disimpan: {out.relative_to(ROOT)}")
        return

    out_xlsx = s.out_dir / f"CLT Results {s.sheet}.xlsx"
    write_excel(out_xlsx, s.data, s.res)
    print(f"disimpan: {out_xlsx.relative_to(ROOT)}")
    all_dir = s.out_dir / f"{s.tag}_Quiver"
    all_dir.mkdir(parents=True, exist_ok=True)
    start = time.time()
    render_frames(frame_jobs(s.data, s.res, all_dir, s.tag), s.layout, s.image, s.workers,
                  progress=lambda d, t: progress_bar(d, t, start))
    k = copy_cyc_frames(s.data, all_dir, s.out_dir / f"{s.tag}_Quiver_cyc", s.tag)
    print(f"disimpan: {all_dir.relative_to(ROOT)}/ dan {k} salinan cyc")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--step", type=int, help="buat satu gambar untuk step ini")
    p.add_argument("--all", action="store_true", help="tulis Excel dan render semua step")
    p.add_argument("--excel", default=str(ROOT / "data" / "CLT Data List.xlsx"))
    p.add_argument("--sheet", default="EDITFRONT")
    p.add_argument("--image", default=str(ROOT / "data" / "CLT.png"), help="gambar background")
    p.add_argument("--tag", default="S", help="prefix nama file")
    p.add_argument("--dpi", type=int, default=300)
    p.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    args = p.parse_args()

    if args.step is None and not args.all:
        from clt.menu import main_menu
        try:
            main_menu(ROOT)
        except (KeyboardInterrupt, EOFError):
            print("\nSelesai.")
    else:
        batch(args)


if __name__ == "__main__":
    main()
