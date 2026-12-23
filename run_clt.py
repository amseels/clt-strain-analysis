"""
CLT strain analysis.

    python run_clt.py                     menu: preview / process all
    python run_clt.py --step 871          no menu: one image
    python run_clt.py --all               no menu: Excel + every image

Settings live in settings/config.json and settings/profiles/<name>.json.
The options below apply to this run only (the JSON files are not changed).
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def batch(args):
    from clt.menu import preview_step, process_all
    from clt.session import Session

    s = Session(ROOT)
    cfg = s.cfg
    name = args.profile or cfg.default_profile
    if name not in cfg.list_profiles():
        sys.exit(f"! no profile '{name}'. Available: {', '.join(cfg.list_profiles())}")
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

    print(f"profile: {cfg.name}")
    s.load_data()
    if not s.ready:
        sys.exit(f"! {s.error}")

    if args.step is not None:
        preview_step(s, args.step)
    else:
        process_all(s, confirm=False)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--step", type=int, help="draw one image for this step")
    p.add_argument("--all", action="store_true", help="write the Excel results and render every step")
    p.add_argument("--profile", help="profile name in settings/profiles/")
    p.add_argument("--excel")
    p.add_argument("--sheet")
    p.add_argument("--image", help="background image ('' = none)")
    p.add_argument("--dpi", type=int)
    p.add_argument("--workers", type=int)
    args = p.parse_args()

    if args.step is None and not args.all:
        from clt.menu import main_menu
        try:
            main_menu(ROOT)
        except (KeyboardInterrupt, EOFError):
            print("\nDone.")
    else:
        batch(args)


if __name__ == "__main__":
    main()
