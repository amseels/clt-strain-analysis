"""
Settings stored as JSON and edited by hand. Profiles are only read; config.json
is also written by the desktop app.

    settings/config.json           default profile + drawing settings shared by every specimen
    settings/profiles/<name>.json  one per specimen (data file, sheet, image, wall, gauges)

Missing files are created with the defaults below.
"""

import json
import os
import sys
from pathlib import Path

from .plot import Layout

# Files shipped with the program: inside the .exe (PyInstaller unpacks them to
# sys._MEIPASS), else the project folder.
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))

CONFIG_DEFAULT = {
    "profile": "default",   # profile used when Enter is pressed at the start
    "scale": 0.1151,        # mm on the drawing per microstrain (same for every specimen)
    "strain_ref": 1000,     # scale bar length (microstrain)
    "margin": 300,          # space around the wall for long arrows (mm)
    "dpi": 300,             # 150 = fast, 300 = for reports
    "head_len": 40,         # arrow head on long arrows (mm on the drawing)
    "head_wid": 28,
    "workers": None,        # CPU processes for rendering; null = all cores
    "fonts": ["Times New Roman", "Nimbus Roman", "Liberation Serif"],  # first one installed is used
    "font_title": 24,
    "font_axis_label": 20,  # "Width (mm)", "Height (mm)"
    "font_tick": 20,        # numbers on the axes
    "font_scale_bar": 20,   # "1000 microstrain" label
}

PROFILE_DEFAULT = {
    "excel": "data/CLT Data List.xlsx",
    "sheet": "EDITFRONT",
    "image": "backgrounds/CLT.png",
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
        raise ValueError(f"{path.name} is not valid JSON (line {e.lineno}): {e.msg}") from None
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
        if set(self.config) != set(read_json(cfg_path, {})):
            write_json(cfg_path, self.config)       # add keys introduced by newer versions
        self.name = None
        self.profile = dict(PROFILE_DEFAULT)
        self.profile_error = ""

    def save_config(self):
        write_json(self.dir / "config.json", self.config)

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
        """Profile path (relative to the project folder unless absolute).

        A relative file missing there is looked up in the files bundled with
        the program (backgrounds/), so a file next to the .exe wins.
        """
        v = self.profile.get(key)
        if not v:
            return None
        p = Path(v)
        if p.is_absolute():
            return p
        if not (self.root / p).exists() and (BUNDLE_DIR / p).exists():
            return BUNDLE_DIR / p        # e.g. backgrounds/ packed inside the .exe
        return self.root / p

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
                      head_len=c["head_len"], head_wid=c["head_wid"], fonts=list(c["fonts"]),
                      font_title=c["font_title"], font_axis_label=c["font_axis_label"],
                      font_tick=c["font_tick"], font_scale_bar=c["font_scale_bar"])
