"""
CLT strain analysis.

    python run_clt.py                     menu: preview / proses semua
    python run_clt.py --step 871          tanpa menu: satu gambar
    python run_clt.py --all               tanpa menu: Excel + semua gambar

Pengaturan ada di settings/config.json dan settings/profiles/<nama>.json.
Opsi di bawah hanya berlaku untuk run itu saja (file JSON tidak diubah).
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def batch(args):
    from clt.menu import Session, preview_step, process_all

    s = Session(ROOT)
    cfg = s.cfg
    name = args.profile or cfg.default_profile
    if name not in cfg.list_profiles():
        sys.exit(f"! profil '{name}' tidak ada. Ada: {', '.join(cfg.list_profiles())}")
    cfg.use(name)
    if cfg.profile_error:
        sys.exit(f"! {cfg.profile_error}")
    # one-off overrides
    for key in ("excel", "image"):
        v = getattr(args, key)
        if v is not None:
            cfg.profile[key] = str(Path(v).resolve()) if v else ""
    if args.sheet:
        cfg.profile["sheet"] = args.sheet
    if args.dpi:
        cfg.config["dpi"] = args.dpi
    if args.workers:
        cfg.config["workers"] = args.workers

    print(f"profil: {cfg.name}")
    s.load_data()
    if not s.ready:
        sys.exit(f"! {s.error}")

    if args.step is not None:
        preview_step(s, args.step)
    else:
        process_all(s, confirm=False)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--step", type=int, help="buat satu gambar untuk step ini")
    p.add_argument("--all", action="store_true", help="tulis Excel dan render semua step")
    p.add_argument("--profile", help="nama profil di settings/profiles/")
    p.add_argument("--excel")
    p.add_argument("--sheet")
    p.add_argument("--image", help="gambar background ('' = tanpa gambar)")
    p.add_argument("--dpi", type=int)
    p.add_argument("--workers", type=int)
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
