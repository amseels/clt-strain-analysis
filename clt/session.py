"""
Session: the active profile, its settings and the loaded data. Shared by the
text menu, the command line and the desktop app.
"""

from pathlib import Path

from .core import load_rosettes, principal_strain
from .settings import Settings


class Session:
    def __init__(self, root, log=print):
        self.root = Path(root)
        self.log = log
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
            self.error = f"Excel file not found: {self.cfg.profile['excel']}"
            return
        self.log(f"  reading {excel.name} / {self.sheet} ...")
        try:
            data = load_rosettes(excel, self.sheet, self.cfg.profile["first_strain_col"], self.cfg.n_rosette)
            if len(data.info) == 0:
                raise ValueError("no step rows")
        except Exception as e:
            self.error = f"cannot read sheet '{self.sheet}': {e}"
            return
        self.data = data
        self.res = principal_strain(data.Ea, data.Eb, data.Ec)
        for note in data.notes:
            self.log(f"  note: {note}")
