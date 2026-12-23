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
    font_title: float = 24
    font_axis_label: float = 20
    font_tick: float = 20
    font_scale_bar: float = 20

    def gauge_xy(self):
        rows = len(self.y_gauge)
        x = np.array([self.x_gauge[n // rows] for n in range(rows * len(self.x_gauge))])
        y = np.array([self.y_gauge[n % rows] for n in range(rows * len(self.x_gauge))])
        return x, y


def step_title(label, step):
    """Figure title: the Load/Peak/Unload label, or the step number if there is none."""
    return label if label else f"Step {step}"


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

        # The axes box is the wall itself. Around it the figure keeps empty space
        # (`margin`, in wall mm) so arrows that cross the wall are drawn in full.
        aw = 6.0                                   # axes width (inch)
        s = aw / L.wall_w                          # inch per mm
        ah = L.wall_h * s
        m = L.margin * s
        left, right = max(1.0, m), max(0.3, m)     # room for tick labels / axis labels
        bottom, top = max(0.8, m), max(0.6, m)     # room for x label / title
        W, H = left + aw + right, bottom + ah + top
        self.fig = plt.figure(figsize=(W, H), facecolor="white")
        ax = self.fig.add_axes([left / W, bottom / H, aw / W, ah / H])

        if image is not None and Path(image).exists():
            ax.imshow(plt.imread(image), extent=[0, L.wall_w, 0, L.wall_h],
                      origin="upper", alpha=0.6, zorder=0)

        # arrows are not clipped at the wall
        self.x, self.y = L.gauge_xy()
        self.shafts = ax.add_collection(LineCollection([], colors="k", linewidths=1.5,
                                                       zorder=3, clip_on=False))
        self.heads = ax.add_collection(PolyCollection([], facecolors="k", edgecolors="none",
                                                      zorder=3, clip_on=False))

        # scale bar inside the wall, bottom right (as in CLT.m)
        bar = L.strain_ref * L.scale
        xb, yb = 0.78 * L.wall_w, 0.08 * L.wall_h
        ax.plot([xb, xb + bar], [yb, yb], color="k", lw=1.5, zorder=3)
        ax.text(xb + bar / 2, yb - 0.015 * L.wall_h, rf"{L.strain_ref:g} $\mu\varepsilon$",
                color="r", ha="center", va="top", fontsize=L.font_scale_bar)

        ax.set_xlim(0, L.wall_w)
        ax.set_ylim(0, L.wall_h)
        ax.set_aspect("equal")
        ax.set_xticks([0, L.wall_w], ["", f"{L.wall_w:g}"])    # one "0" at the corner (from the y axis)
        ax.set_yticks(sorted(set(np.arange(0, L.wall_h, 500).tolist() + [L.wall_h])))
        ax.tick_params(direction="in", labelsize=L.font_tick, length=5)
        ax.set_xlabel("Width (mm)", fontsize=L.font_axis_label)
        ax.set_ylabel("Height (mm)", fontsize=L.font_axis_label)
        self.title = ax.set_title("", fontsize=L.font_title, fontweight="bold")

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
