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

from matplotlib.patches import Arc, FancyArrowPatch

from .sections import (_clip_line, clip_polygon, reference_frame, region_polygons, section_angle,
                       strip_geometry)



def rgb(c):
    """[r, g, b] 0-255 (or a matplotlib color) -> matplotlib color."""
    if isinstance(c, (list, tuple)) and len(c) == 3:
        return tuple(min(255, max(0, float(v))) / 255 for v in c)
    return c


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
    style: str = "plot"         # "plot": arrows with axes; "sections": rosette dots, sections,
                                # reference line and angle; "strut": also Cy_i, central axis, Cy;
                                # "region": sections with the influence regions (We_i);
                                # "width": the equivalent strut, Weq wide around the central axis
    strip_width: float = 300    # distance between the section lines, along the strut (mm)
    strip_start: float = 0      # x on the bottom edge that the first line passes through (mm)
    strip_over: float = 60      # how far the lines run past the wall edge (mm)
    font_strip: float = 12      # section numbers
    ref_len: float = 390        # reference line length past the corner (mm)
    theta_arc: float = 135      # radius of the angle arc (mm)
    font_theta: float = 13      # "theta = ..." label
    font_strut: float = 13      # "Cy = ..." and "central axis" labels
    color_main: list = field(default_factory=lambda: [0, 0, 0])       # RGB 0-255
    color_strut: list = field(default_factory=lambda: [31, 95, 168])
    color_scale: list = field(default_factory=lambda: [255, 0, 0])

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
    """One figure reused for many steps: only the step-dependent parts change.

    layout.style picks what is drawn:
        plot      minimum principal strain arrows, axes and scale bar
        sections  rosette dots, section lines (perpendicular to the strut) numbered
                  around the wall, reference line with the strut angle
        strut     as sections, plus effective (filled) / other (hollow) rosettes,
                  Cy_i points, the central axis and the Cy vector
        region    as sections, plus effective / other rosettes and the influence
                  region of every rosette; the regions counted in We_i filled
        width     effective / other rosettes, reference line and angle, central axis,
                  Cy, and the equivalent strut band Weq wide (measured along Cy)
    """

    def __init__(self, layout, image=None):
        self.L = L = layout
        self.style = L.style
        self.c_main, self.c_strut, self.c_scale = rgb(L.color_main), rgb(L.color_strut), rgb(L.color_scale)
        plt.rcParams.update({"font.family": "serif", "font.serif": L.fonts,
                             "mathtext.fontset": "stix"})

        # The axes box is the wall itself. Around it the figure keeps empty space
        # (`margin`, in wall mm) so arrows / numbers outside the wall are drawn in full.
        aw = 6.0                                   # axes width (inch)
        s = aw / L.wall_w                          # inch per mm
        ah = L.wall_h * s
        m = L.margin * s
        left, right = max(1.0, m), max(0.3, m)     # room for tick labels / axis labels
        bottom, top = max(0.8, m), max(0.6, m)     # room for x label / title
        W, H = left + aw + right, bottom + ah + top
        self.fig = plt.figure(figsize=(W, H), facecolor="white")
        self.ax = ax = self.fig.add_axes([left / W, bottom / H, aw / W, ah / H])

        if image is not None and Path(image).exists():
            ax.imshow(plt.imread(image), extent=[0, L.wall_w, 0, L.wall_h],
                      origin="upper", alpha=0.6, zorder=0)

        self.x, self.y = L.gauge_xy()
        self.dyn = []                              # artists redrawn for every step
        ax.set_xlim(0, L.wall_w)
        ax.set_ylim(0, L.wall_h)
        ax.set_aspect("equal")

        if self.style == "plot":
            # arrows are not clipped at the wall
            self.shafts = ax.add_collection(LineCollection([], colors=[self.c_main], linewidths=1.5,
                                                           zorder=3, clip_on=False))
            self.heads = ax.add_collection(PolyCollection([], facecolors=[self.c_main], edgecolors="none",
                                                          zorder=3, clip_on=False))
            # scale bar inside the wall, bottom right (as in CLT.m)
            bar = L.strain_ref * L.scale
            xb, yb = 0.78 * L.wall_w, 0.08 * L.wall_h
            ax.plot([xb, xb + bar], [yb, yb], color=self.c_main, lw=1.5, zorder=3)
            ax.text(xb + bar / 2, yb - 0.015 * L.wall_h, rf"{L.strain_ref:g} $\mu\varepsilon$",
                    color=self.c_scale, ha="center", va="top", fontsize=L.font_scale_bar)
            ax.set_xticks([0, L.wall_w], ["", f"{L.wall_w:g}"])    # one "0" at the corner (from the y axis)
            ax.set_yticks(sorted(set(np.arange(0, L.wall_h, 500).tolist() + [L.wall_h])))
            ax.tick_params(direction="in", labelsize=L.font_tick, length=5)
            ax.set_xlabel("Width (mm)", fontsize=L.font_axis_label)
            ax.set_ylabel("Height (mm)", fontsize=L.font_axis_label)
            pad = 6
        else:
            # only the wall outline; numbers go around it, so the title sits above them
            self.dots = ax.scatter(self.x, self.y, s=22, facecolors=[self.c_main], edgecolors=[self.c_main],
                                   linewidths=1.0, zorder=5)
            self.strip_coll = ax.add_collection(LineCollection([], colors=[self.c_main], linewidths=0.8,
                                                               linestyles=(0, (6, 4)), zorder=2,
                                                               clip_on=False))
            self.ref_line = ax.plot([], [], color=self.c_main, lw=1.2, zorder=2, clip_on=False)[0]
            self.angle_line = ax.plot([], [], color=self.c_main, lw=0.9, zorder=2, clip_on=False)[0]
            if self.style == "region":
                plt.rcParams["hatch.linewidth"] = 0.6
                self.reg_fill = ax.add_collection(PolyCollection([], zorder=1, linewidths=0.6))
                self.reg_off = ax.add_collection(PolyCollection([], zorder=1, facecolors="none",
                                                                edgecolors=[(*self.c_strut, 0.55)],
                                                                linewidths=0.6, hatch="////"))
            if self.style == "width":
                self.band = ax.add_collection(PolyCollection([], facecolors=[(*self.c_strut, 0.22)],
                                                             edgecolors="none", zorder=1))
                self.band_edges = ax.add_collection(LineCollection([], colors=[self.c_strut], linewidths=1.3,
                                                                   zorder=3, clip_on=False))
            if self.style in ("strut", "width"):
                self.axis_line = ax.plot([], [], color=self.c_strut, lw=2.2, ls=(0, (10, 4)), zorder=3,
                                         clip_on=False)[0]
            if self.style == "strut":
                self.cyi_dots = ax.plot([], [], "o", color=self.c_strut, ms=7, mec="white", mew=1,
                                        zorder=6, clip_on=False)[0]
            ax.set_xticks([])
            ax.set_yticks([])
            for sp in ax.spines.values():
                sp.set_edgecolor(self.c_main)
            pad = (L.strip_over + (self.number_gap() * 2 if self.style != "width" else 0)) * s * 72 + 8
        self.title = ax.set_title("", fontsize=L.font_title, fontweight="bold", pad=pad)

    def draw(self, eminx, eminy, title, strut=None):
        """strut: dict of the step (theta, cy, use, cyi_xy); used by sections / strut."""
        self.title.set_text(title)
        if self.style == "plot":
            shafts, heads = double_arrows(self.x, self.y, eminx * self.L.scale, eminy * self.L.scale,
                                          self.L.head_len, self.L.head_wid)
            self.shafts.set_segments(shafts)
            self.heads.set_verts(heads)
        else:
            self.draw_sections(strut or {})
            self.fit()

    def fit(self, pad=0.12):
        """Resize the figure around everything drawn (numbers, reference line, labels),
        keeping the wall at the same size, so nothing is cut off."""
        fig, ax = self.fig, self.ax
        bb = ax.get_tightbbox(fig.canvas.get_renderer()).transformed(fig.dpi_scale_trans.inverted())
        W, H = fig.get_size_inches()
        pos = ax.get_position()
        x0, y0, aw, ah = pos.x0 * W, pos.y0 * H, pos.width * W, pos.height * H
        left, bottom = x0 - bb.x0 + pad, y0 - bb.y0 + pad
        right, top = bb.x1 - (x0 + aw) + pad, bb.y1 - (y0 + ah) + pad
        W2, H2 = left + aw + right, bottom + ah + top
        fig.set_size_inches(W2, H2)
        ax.set_position([left / W2, bottom / H2, aw / W2, ah / H2])

    def number_gap(self):
        """Distance (mm) from a line end to the centre of its number."""
        inch_per_mm = 6.0 / self.L.wall_w
        return self.L.font_strip / 72 * 0.9 / inch_per_mm

    def text(self, *args, **kw):
        t = self.ax.text(*args, clip_on=False, **kw)
        self.dyn.append(t)
        return t

    def draw_sections(self, st):
        L, ax = self.L, self.ax
        for a in self.dyn:
            a.remove()
        self.dyn = []
        theta = st.get("theta", np.nan)
        strut = self.style == "strut"
        if self.style == "region":
            self.reg_fill.set_verts([])
            self.reg_off.set_verts([])
        if self.style == "width":
            self.band.set_verts([])
            self.band_edges.set_segments([])
        lines_ = [self.ref_line, self.angle_line]
        lines_ += [self.axis_line] if self.style in ("strut", "width") else []
        lines_ += [self.cyi_dots] if strut else []
        if not np.isfinite(theta):
            self.strip_coll.set_segments([])
            for line in lines_:
                line.set_data([], [])
            return
        gap = self.number_gap()

        def ends(seg, dist):
            """The two ends of a wall segment pushed `dist` outwards along it."""
            lo, hi = map(np.asarray, seg)
            u = (hi - lo) / np.hypot(*(hi - lo))
            return lo - u * dist, hi + u * dist

        # section lines (perpendicular to the strut) run a little past the wall;
        # sections numbered along the strut at both ends, outside the wall
        lines, strips = strip_geometry(section_angle(theta), L.strip_width, L.strip_start,
                                       L.wall_w, L.wall_h)
        if self.style == "width":                          # the strut alone, no sections
            lines, strips = [], []
        self.strip_coll.set_segments([ends(seg, L.strip_over) for seg in lines])
        for k, seg in enumerate(strips, 1):
            if seg is None:
                continue
            for x, y in ends(seg, L.strip_over + gap * 0.5):
                self.text(x, y, str(k), ha="center", va="center", fontsize=L.font_strip, zorder=4,
                          color=self.c_main,
                          bbox=dict(boxstyle="circle,pad=0.15", fc="white", ec=self.c_main, lw=0.6))

        # reference line: parallel to the strut through a bottom corner, with the angle
        # theta drawn at its lower end (measured from the +x direction)
        corner, d, n = reference_frame(theta, L.wall_w, L.wall_h)
        reach = L.ref_len
        self.ref_line.set_data(*np.c_[corner - d * reach, corner + d * reach])
        pivot = corner - d * reach if d[1] > 0 else corner + d * reach
        r = L.theta_arc
        self.angle_line.set_data([pivot[0], pivot[0] + 2.0 * r], [pivot[1], pivot[1]])
        arc = Arc(pivot, 2 * r, 2 * r, theta1=0, theta2=theta, color=self.c_main, lw=0.9, clip_on=False)
        ax.add_patch(arc)
        self.dyn.append(arc)
        self.text(pivot[0] + 2.1 * r, pivot[1], rf"$\theta$ = {theta:.1f}°", ha="left", va="center",
                  fontsize=L.font_theta, color=self.c_main)

        if self.style == "sections":
            return
        # effective rosettes filled, the others hollow
        use = np.asarray(st.get("use", np.ones(len(self.x), bool)), bool)
        self.dots.set_facecolors(np.where(use[:, None], (*self.c_main, 1), (1, 1, 1, 1)))
        if self.style == "region":
            self.draw_regions(theta, st.get("sec"))
            return

        cy = st.get("cy", np.nan)
        if strut:
            raw = st.get("cyi_xy")
            cyi = np.empty((0, 2)) if raw is None else np.asarray(raw, float).reshape(-1, 2)
            cyi = cyi[np.isfinite(cyi).all(axis=1)]
            self.cyi_dots.set_data(cyi[:, 0], cyi[:, 1])
        if not np.isfinite(cy):
            self.axis_line.set_data([], [])
            return
        base = corner + cy * n
        # central axis across the wall, running past it like the section lines;
        # "central axis" written horizontally beyond its lower end, outside the wall
        seg = _clip_line(n @ base, n, d, L.wall_w, L.wall_h)
        if seg is None:
            self.axis_line.set_data([], [])
        else:
            lo, hi = map(np.asarray, seg)
            u = (hi - lo) / np.hypot(*(hi - lo))
            self.axis_line.set_data(*np.c_[lo - u * L.strip_over, hi + u * L.strip_over])
            tip = lo - u * (L.strip_over + 0.3 * gap)
            self.text(*tip, "central axis", color=self.c_strut, fontsize=L.font_strut, fontweight="bold",
                      ha="left" if -u[0] > 0.2 else "right" if -u[0] < -0.2 else "center",
                      va="top" if -u[1] < -0.2 else "bottom" if -u[1] > 0.2 else "center")
        # Cy: vector from the reference corner to the central axis
        arrow = FancyArrowPatch(corner, base, arrowstyle="-|>", mutation_scale=14, lw=1.8,
                                color=self.c_strut, zorder=6, clip_on=False)
        ax.add_patch(arrow)
        self.dyn.append(arrow)
        rot = np.degrees(np.arctan2(n[1], n[0]))
        rot = rot - 180 if rot > 90 else rot + 180 if rot < -90 else rot
        label = f"Cy = {cy:.0f} mm"
        side = 1 if d[0] < 0 else -1
        self.text(*self.label_spot(corner, n, d * side, cy, len(label)), rf"$C_y$ = {cy:.0f} mm",
                  color=self.c_strut, ha="center", va="center", rotation=rot, fontsize=L.font_strut,
                  fontweight="bold", zorder=7,
                  bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.8))
        if self.style == "width" and seg is not None:
            self.draw_band(corner, d, n, cy, st.get("weq", np.nan), base, lo, hi, rot)

    def draw_band(self, corner, d, n, cy, weq, base, lo, hi, rot):
        """Equivalent strut: band Weq wide (along n, i.e. along Cy) centred on the central
        axis, with its edges running past the wall and a Weq dimension across it."""
        L, ax = self.L, self.ax
        if not np.isfinite(weq) or weq <= 0:
            return
        c0 = n @ corner
        wall = [(0, 0), (L.wall_w, 0), (L.wall_w, L.wall_h), (0, L.wall_h)]
        band = clip_polygon(clip_polygon(wall, n, c0 + cy - weq / 2), n, c0 + cy + weq / 2, "le")
        self.band.set_verts([band] if len(band) >= 3 else [])
        edges = []
        for off in (-weq / 2, weq / 2):
            seg = _clip_line(c0 + cy + off, n, d, L.wall_w, L.wall_h)
            if seg is not None:
                a, b = map(np.asarray, seg)
                u = (b - a) / np.hypot(*(b - a))
                edges.append((a - u * L.strip_over, b + u * L.strip_over))
        self.band_edges.set_segments(edges)
        # Weq dimension: across the band, on the stretch of the axis away from the Cy arrow
        tb, tl, th = (base @ d), (lo @ d), (hi @ d)
        far = tl if abs(tl - tb) > abs(th - tb) else th
        at = base + d * 0.55 * (far - tb)
        start = at - n * weq / 2
        arrow = FancyArrowPatch(start, at + n * weq / 2, arrowstyle="<|-|>", mutation_scale=14, lw=1.6,
                                color=self.c_strut, zorder=6, clip_on=False, shrinkA=0, shrinkB=0)
        ax.add_patch(arrow)
        self.dyn.append(arrow)
        label = f"Weq = {weq:.0f} mm"
        side = 1 if (far - tb) > 0 else -1
        self.text(*self.label_spot(start, n, d * side, weq, len(label)), rf"$W_{{eq}}$ = {weq:.0f} mm",
                  color=self.c_strut, ha="center", va="center", rotation=rot, fontsize=L.font_strut,
                  fontweight="bold", zorder=7,
                  bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.8))

    def draw_regions(self, theta, sec):
        """Influence regions: counted (We_i run) filled, effective but outside the run
        outlined, not effective hatched; end triangles lightly filled (not counted)."""
        c = self.c_strut
        style = {"counted": ((*c, 0.40), (*c, 0.9)), "effective": ((1, 1, 1, 0), (*c, 0.7)),
                 "end": ((*c, 0.18), (*c, 0.0))}
        polys = region_polygons(theta, self.L.wall_w, self.L.wall_h, sec)
        fill = [(p, k) for p, k in polys if k != "off"]
        self.reg_fill.set_verts([p for p, _ in fill])
        self.reg_fill.set_facecolor([style[k][0] for _, k in fill])
        self.reg_fill.set_edgecolor([style[k][1] for _, k in fill])
        self.reg_off.set_verts([p for p, k in polys if k == "off"])

    def label_spot(self, start, n, d, length, chars):
        """Centre of a label beside the arrow start -> start + n * length, at the place
        along it (and side of it, d first) that covers the fewest rosette / Cy_i dots."""
        mm = self.L.font_strut / 72 * self.L.wall_w / 6.0      # font size in mm on the drawing
        half_len, half_wid = 0.27 * mm * chars, 0.55 * mm
        off = half_wid + 0.6 * mm
        pts = np.c_[self.x, self.y].astype(float)
        if self.style == "strut":
            pts = np.r_[pts, np.c_[self.cyi_dots.get_data()]].astype(float)
        best = None
        for t in (0.5, 0.42, 0.58, 0.34, 0.66, 0.26, 0.74):
            for side in (1, -1):
                c = start + n * length * t + d * off * side
                rel = pts - c
                hits = np.sum((np.abs(rel @ n) < half_len + 15) & (np.abs(rel @ d) < half_wid + 15))
                if best is None or hits < best[0]:
                    best = (hits, c)
                if hits == 0:
                    return c
        return best[1]

    def save(self, path):
        self.fig.savefig(path, dpi=self.L.dpi, facecolor=self.fig.get_facecolor())

    def close(self):
        plt.close(self.fig)


class ShearFigure:
    """Shear resistance (Eq. 20) of a profile: the stress-strain curve with
    the step's eps_m -> sigma_m, and Vc beside the measured shear over all steps.
    Same save / close / fig interface as QuiverFigure; draw_step(i) moves the marker."""

    def __init__(self, layout, info, res, curve):
        from .shear import clean_curve

        self.L = L = layout
        plt.rcParams.update({"font.family": "serif", "font.serif": L.fonts, "mathtext.fontset": "stix"})
        c_main, c_strut = rgb(L.color_main), rgb(L.color_strut)
        self.info, self.res = info, res
        self.fig, (a1, a2) = plt.subplots(1, 2, figsize=(13, 5.2), facecolor="white",
                                          gridspec_kw={"width_ratios": [1, 1.6], "wspace": 0.25})
        self.fig.subplots_adjust(left=0.07, right=0.98, bottom=0.14, top=0.84)
        self.title = self.fig.suptitle("", fontsize=L.font_title, fontweight="bold")
        for ax in (a1, a2):
            ax.tick_params(direction="in", labelsize=12)
            for side in ("top", "right"):
                ax.spines[side].set_visible(False)

        # stress-strain curve
        self.a1, self.pts = a1, clean_curve(curve)
        if len(self.pts) >= 2:
            a1.plot(self.pts[:, 0], self.pts[:, 1], "-o", color=c_main, lw=1.5, ms=4)
            a1.set_xlim(0, self.pts[:, 0].max() * 1.05)
            a1.set_ylim(0, self.pts[:, 1].max() * 1.15)
        else:
            a1.text(0.5, 0.5, "No stress–strain curve yet.\nEnter it in the panel on the left.",
                    transform=a1.transAxes, ha="center", va="center", fontsize=13, color="0.4")
        a1.set_xlabel(r"$\varepsilon_m$ ($\mu\varepsilon$, compression)", fontsize=14)
        a1.set_ylabel(r"$\sigma_m$ (MPa)", fontsize=14)
        a1.set_title("Stress–strain (Fig. 13)", fontsize=14)
        self.guide = a1.plot([], [], ls=(0, (4, 3)), color=c_strut, lw=1)[0]
        self.point = a1.plot([], [], "o", color=c_strut, ms=8, mec="white", mew=1.2, zorder=5)[0]
        self.point_txt = a1.text(0, 0, "", color=c_strut, fontsize=12, fontweight="bold", ha="left",
                                 va="bottom")                     # on the horizontal guide, near the axis

        # Vc against the measured shear, step by step (Vc takes the sign of the shear)
        self.a2 = a2
        steps = info.Step.to_numpy()
        shear = info["Shear (kN)"].to_numpy(float)
        self.vc_signed = np.sign(shear) * res["Vc"]
        a2.axhline(0, color="0.8", lw=0.8)
        a2.plot(steps, shear, color=c_main, lw=1.0, label="Measured shear")
        a2.plot(steps, self.vc_signed, color=c_strut, lw=1.4, label=r"$V_c$ (Eq. 20)")
        a2.set_xlabel("Step", fontsize=14)
        a2.set_ylabel("Shear (kN)", fontsize=14)
        a2.set_title(r"$V_c = W_{eq} \cdot \cos\theta \cdot \sigma_m \cdot t$", fontsize=14)
        a2.legend(loc="upper left", fontsize=12, frameon=False)
        self.cursor = a2.axvline(np.nan, color="0.5", lw=0.8, ls=(0, (4, 3)))
        self.marks = a2.plot([], [], "o", ms=7, mec="white", mew=1.2, zorder=5)[0]
        self.c_main, self.c_strut = c_main, c_strut

    def draw_step(self, i):
        r, res = self.info.iloc[i], self.res
        self.title.set_text(step_title(r.Label, r.Step))
        em, sm = abs(res["eps_m"][i]), res["sigma_m"][i]
        if np.isfinite(em) and np.isfinite(sm):
            self.guide.set_data([em, em, 0], [0, sm, sm])
            self.point.set_data([em], [sm])
            self.point_txt.set_position((0, sm))
            self.point_txt.set_text(f" $\\sigma_m$ = {sm:.2f} MPa")
        else:
            self.guide.set_data([], [])
            self.point.set_data([], [])
            self.point_txt.set_text("")
        self.cursor.set_xdata([r.Step, r.Step])
        self.marks.set_data([r.Step, r.Step], [r["Shear (kN)"], self.vc_signed[i]])
        self.marks.set_color(self.c_strut)

    def save(self, path):
        self.fig.savefig(path, dpi=self.L.dpi, facecolor="white")

    def close(self):
        plt.close(self.fig)
