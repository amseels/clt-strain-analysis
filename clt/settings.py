"""
Settings, edited by hand as JSON. The program only reads them.

    settings/config.json           default profile + drawing settings shared by every specimen
    settings/profiles/<name>.json  one per specimen (data file, sheet, image, wall, gauges)

Missing files are created with the defaults below.
"""

import json
import os
from pathlib import Path

from .plot import Layout

CONFIG_DEFAULT = {
    "profile": "default",   # profile used when Enter is pressed at the start
    "scale": 0.1151,        # mm on the drawing per microstrain (same for every specimen)
    "strain_ref": 1000,     # scale bar length (microstrain)
    "margin": 300,          # space around the wall for long arrows (mm)
    "dpi": 300,             # 150 = fast, 300 = for reports
    "head_len": 40,         # arrow head on long arrows (mm on the drawing)
    "head_wid": 28,
    "workers": None,        # CPU processes for rendering; null = all cores
}

PROFILE_DEFAULT = {
    "excel": "data/CLT Data List.xlsx",
    "sheet": "EDITFRONT",
    "image": "data/CLT.png",
    "tag": "S",                                 # prefix of output file names
    "wall_w": 2055,                             # mm
    "wall_h": 1500,
    "x_gauge": [142.5, 442.5, 742.5, 1042.5, 1342.5, 1642.5, 1942.5],  # gauge columns, left -> right
    "y_gauge": [1315, 1125, 875, 625, 375, 185],                       # gauge rows, top -> bottom
    "first_strain_col": 31,                     # Excel column of the first gauge (AE = 31)
}


def read_json(path, default):
    data = dict(default)
    try:
        with open(path, encoding="utf-8") as f:
            data.update(json.load(f))
    except json.JSONDecodeError as e:
        raise ValueError(f"{path.name} bukan JSON yang valid (baris {e.lineno}): {e.msg}") from None
    return data


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


class Settings:
    def __init__(self, root):
        self.root = Path(root)
        self.dir = self.root / "settings"
        cfg_path = self.dir / "config.json"
        if not cfg_path.exists():
            write_json(cfg_path, CONFIG_DEFAULT)
        if not self.list_profiles():
            write_json(self.profile_path("default"), PROFILE_DEFAULT)

        self.config = read_json(cfg_path, CONFIG_DEFAULT)
        self.name = None
        self.profile = dict(PROFILE_DEFAULT)
        self.profile_error = ""

    @property
    def default_profile(self):
        names = self.list_profiles()
        return self.config["profile"] if self.config["profile"] in names else names[0]

    def profile_path(self, name=None):
        return self.dir / "profiles" / f"{name or self.name}.json"

    def list_profiles(self):
        return sorted(p.stem for p in (self.dir / "profiles").glob("*.json"))

    def use(self, name):
        """Read profile `name`. Errors are kept in profile_error instead of raised."""
        self.name = name
        try:
            self.profile = read_json(self.profile_path(name), PROFILE_DEFAULT)
            self.profile_error = ""
        except (ValueError, OSError) as e:
            self.profile_error = str(e)

    def path(self, key):
        """Profile path (relative to the project folder unless absolute)."""
        v = self.profile.get(key)
        if not v:
            return None
        p = Path(v)
        return p if p.is_absolute() else self.root / p

    @property
    def workers(self):
        return self.config["workers"] or os.cpu_count() or 1

    @property
    def n_rosette(self):
        return len(self.profile["x_gauge"]) * len(self.profile["y_gauge"])

    def layout(self):
        c, p = self.config, self.profile
        return Layout(x_gauge=list(p["x_gauge"]), y_gauge=list(p["y_gauge"]),
                      wall_w=p["wall_w"], wall_h=p["wall_h"], margin=c["margin"],
                      scale=c["scale"], strain_ref=c["strain_ref"], dpi=c["dpi"],
                      head_len=c["head_len"], head_wid=c["head_wid"])
