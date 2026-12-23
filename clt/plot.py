"""
Visualization: draw the minimum principal strain arrows of one step.

Knows nothing about Excel or folders; it only turns arrays into a figure.
"""

from dataclasses import dataclass, field
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.collections import LineCollection, PolyCollection
from matplotlib.patches import Rectangle


@dataclass
class Layout:
    # gauge positions (mm), front view; rosette n sits at column n // 6, row n % 6
    x_gauge: list = field(default_factory=lambda: [142.5, 442.5, 742.5, 1042.5, 1342.5, 1642.5, 1942.5])
    y_gauge: list = field(default_factory=lambda: [1315, 1125, 875, 625, 375, 185])
    wall_w: float = 2055        # wall size (mm)
    wall_h: float = 1500
    margin: float = 300         # space around the wall for long arrows (mm)
    scale: float = 0.1151       # mm on the drawing per microstrain (same for all specimens)
    strain_ref: float = 1000    # scale bar (microstrain)
    head_len: float = 40        # arrow head on long arrows (mm on the drawing)
    head_wid: float = 28
    dpi: int = 300
    fonts: list = field(default_factory=lambda: ["Times New Roman", "Nimbus Roman", "Liberation Serif"])

    def gauge_xy(self):
        rows = len(self.y_gauge)
        x = np.array([self.x_gauge[n // rows] for n in range(rows * len(self.x_gauge))])
        y = np.array([self.y_gauge[n % rows] for n in range(rows * len(self.x_gauge))])
        return x, y


def step_title(step, cyc, drift):
    t = f"Step {step}    R = {drift:+.2f}% RAD"
    return f"{t}    [{cyc}]" if cyc else t


def double_arrows(x, y, u, v, head_len, head_wid):
    """Shaft segments and head triangles for arrows of vector (u, v) centred on (x, y),
    with a head at both ends. Heads shrink on short arrows so they do not overlap."""
    length = np.hypot(u, v)
    ok = np.isfinite(length) & (length > 0)
    x, y, u, v, length = x[ok], y[ok], u[ok], v[ok], length[ok]

    d = np.column_stack([u, v]) / length[:, None]
    nrm = np.column_stack([-d[:, 1], d[:, 0]])
    c = np.column_stack([x, y])
    hl = np.minimum(head_len, 0.4 * length)[:, None]
    hw = 0.5 * head_wid / head_len * hl

    tip1, tip2 = c + d * length[:, None] / 2, c - d * length[:, None] / 2
    base1, base2 = tip1 - d * hl, tip2 + d * hl
    shafts = np.stack([base1, base2], axis=1)
    heads = np.concatenate([np.stack([tip, base + nrm * hw, base - nrm * hw], axis=1)
                            for tip, base in ((tip1, base1), (tip2, base2))])
    return shafts, heads


class QuiverFigure:
    """One figure reused for many steps: only the arrows and the title change."""

    def __init__(self, layout, image=None):
        self.L = L = layout
        plt.rcParams.update({"font.family": "serif", "font.serif": L.fonts,
                             "mathtext.fontset": "stix"})

        w, h = L.wall_w + 2 * L.margin, L.wall_h + 2 * L.margin
        self.fig, ax = plt.subplots(figsize=(8, 8 * h / w + 0.9))
        self.fig.patch.set_facecolor((0.94, 0.94, 0.94))

        if image is not None and Path(image).exists():
            ax.imshow(plt.imread(image), extent=[0, L.wall_w, 0, L.wall_h],
                      origin="upper", alpha=0.6, zorder=0)
        ax.add_patch(Rectangle((0, 0), L.wall_w, L.wall_h, fill=False, lw=1.0, ec="0.3", zorder=1))

        self.x, self.y = L.gauge_xy()
        self.shafts = ax.add_collection(LineCollection([], colors="k", linewidths=1.5, zorder=3))
        self.heads = ax.add_collection(PolyCollection([], facecolors="k", edgecolors="none", zorder=3))

        # scale bar in the bottom margin, outside the wall
        bar = L.strain_ref * L.scale
        xb, yb = L.wall_w - bar / 2, -0.45 * L.margin
        ax.plot([xb - bar / 2, xb + bar / 2], [yb, yb], color="r", lw=2, zorder=3)
        ax.text(xb, yb - 40, rf"{L.strain_ref:g} $\mu\varepsilon$", color="r",
                ha="center", va="top", fontsize=11)

        ax.set_xlim(-L.margin, L.wall_w + L.margin)
        ax.set_ylim(-L.margin, L.wall_h + L.margin)
        ax.set_aspect("equal")
        ax.set_xticks([0, L.wall_w])
        ax.set_yticks(sorted(set(np.arange(0, L.wall_h, 500).tolist() + [L.wall_h])))
        ax.tick_params(direction="in", labelsize=16, length=5)
        ax.set_xlabel("Width (mm)", fontsize=14)
        ax.set_ylabel("Height (mm)", fontsize=14)
        self.title = ax.set_title("", fontsize=20, fontweight="bold")
        self.fig.tight_layout()

    def draw(self, eminx, eminy, title):
        shafts, heads = double_arrows(self.x, self.y, eminx * self.L.scale, eminy * self.L.scale,
                                      self.L.head_len, self.L.head_wid)
        self.shafts.set_segments(shafts)
        self.heads.set_verts(heads)
        self.title.set_text(title)

    def save(self, path):
        self.fig.savefig(path, dpi=self.L.dpi, facecolor=self.fig.get_facecolor())

    def close(self):
        plt.close(self.fig)
