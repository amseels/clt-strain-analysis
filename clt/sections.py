"""
Sections of the equivalent diagonal strut (no plotting, no files).

For one step with main strut angle theta_avg (see core.theta_average):

    sections        the wall is cut by lines perpendicular to the strut
                    (theta_avg + 90 if theta_avg < 90 else theta_avg - 90),
                    `width` apart measured along the strut; one line passes
                    through (start, 0). Numbered 1, 2, ... along the strut.
    reference line  parallel to the strut, through a bottom corner of the wall:
                    bottom-left when the strut falls to the right (90..180 deg),
                    bottom-right when it rises to the right (0..90 deg).
    y_j             distance of rosette j from the reference line.

Per section i (all rosettes in it, and the m "effective" ones that pass the
theta_avg condition: leaning with the shear and emin < emax):

    eps_i  = mean of emin of all rosettes in section i
    Cy_i   = sum(eps_j * y_j) / sum(eps_j)      over the effective rosettes only
    Cy     = sum(eps_i * Cy_i) / sum(eps_i)     over sections that have a Cy_i
    eps_m  = sum(eps_i) / n                     n = sections holding a rosette

Influence regions and the strut width (Fig. 12 of the paper). Along section i
(i.e. along the section lines, measured as y from the reference line) every
rosette of the section owns the part up to halfway to its neighbours; the end
regions run to the wall, taken where the centre line of the section meets it
(the small triangles left between that point and the slanted wall edge are not
counted). We_i is the length of the longest unbroken run of effective
rosettes' regions: a non-effective rosette ends the run.

    We_i   = length of that run                 (NaN if no effective rosette)
    Weq    = sum(eps_i * We_i) / sum(eps_i)     over sections that have a We_i
"""

import numpy as np


def section_angle(theta_avg):
    """Angle of the section lines: perpendicular to the strut, 0..180 deg."""
    return theta_avg + 90 if theta_avg < 90 else theta_avg - 90


def _clip_line(c, n, d, wall_w, wall_h):
    """Part of the line {p : n.p = c} (direction d) inside the wall, lower end first,
    or None if it misses the wall or only touches a corner."""
    p0 = c * n
    lo, hi = -np.inf, np.inf
    for axis, size in ((0, wall_w), (1, wall_h)):
        if abs(d[axis]) < 1e-12:
            if not 0 <= p0[axis] <= size:
                return None
            continue
        a, b = sorted(((0 - p0[axis]) / d[axis], (size - p0[axis]) / d[axis]))
        lo, hi = max(lo, a), min(hi, b)
    if hi - lo <= 1e-6:
        return None
    e1, e2 = p0 + lo * d, p0 + hi * d
    return tuple(map(tuple, (e1, e2) if (e1[1], e1[0]) <= (e2[1], e2[0]) else (e2, e1)))


def _cuts(theta_deg, width, start, wall_w, wall_h, segments=True, max_lines=500):
    """Unit vectors and the positions of the dividing lines of strips at theta_deg.
    Returns (d, n, bounds, lines): d along the lines, n across them, bounds the
    strip limits measured along n (wall extremes included), lines the segments
    (only if segments=True). A line strictly between the extremes always crosses
    the (convex) wall, so the bounds need no clipping."""
    t = np.radians(theta_deg)
    d = np.array([np.cos(t), np.sin(t)])
    n = np.array([np.sin(t), -np.cos(t)])
    c0 = n @ (start, 0.0)
    corners = [n @ p for p in ((0, 0), (wall_w, 0), (0, wall_h), (wall_w, wall_h))]
    cmin, cmax = min(corners), max(corners)
    k0, k1 = int(np.ceil((cmin - c0) / width)), int(np.floor((cmax - c0) / width))
    cuts = c0 + width * np.arange(k0, k1 + 1) if k1 - k0 <= max_lines else np.empty(0)
    cuts = cuts[(cuts - cmin > 1e-6) & (cmax - cuts > 1e-6)]    # on a wall edge or corner: not a cut
    lines = [_clip_line(c, n, d, wall_w, wall_h) for c in cuts] if segments else []
    return d, n, np.r_[cmin, cuts, cmax], lines


def strip_geometry(theta_deg, width, start, wall_w, wall_h):
    """Split the wall into strips whose dividing lines run at theta_deg (from x).

    The lines are `width` apart measured across them, and one of them passes
    through (start, 0) on the bottom edge. Returns (lines, strips), in order
    across the lines (left to right):
        lines   dividing lines inside the wall, ((x1, y1), (x2, y2)) lower end first
        strips  per strip (the cut ones at the corners included) its centre line in
                the same form; strip k (1-based) lies between lines k-1 and k
    """
    if not np.isfinite(theta_deg) or width <= 0:
        return [], []
    d, n, bounds, lines = _cuts(theta_deg, width, start, wall_w, wall_h)
    strips = [_clip_line((a + b) / 2, n, d, wall_w, wall_h) for a, b in zip(bounds, bounds[1:])]
    return lines, strips


def reference_frame(theta_avg, wall_w, wall_h):
    """(corner, d, n): the reference line passes through `corner` with direction d
    (along the strut); n is the unit normal pointing into the wall, so the
    distance of a point p from the reference line is (p - corner) . n."""
    t = np.radians(theta_avg)
    d = np.array([np.cos(t), np.sin(t)])
    n = np.array([np.sin(t), -np.cos(t)])
    corners = np.array([(0, 0), (wall_w, 0), (0, wall_h), (wall_w, wall_h)], float)
    if (corners @ n).argmin() >= 2:                    # pick the side that starts at a bottom corner
        n = -n
    return corners[(corners @ n).argmin()], d, n


def section_strain(theta_avg, width, start, wall_w, wall_h, xy, emin, use):
    """Sections of one step.

    xy: (rosettes, 2) gauge positions; emin: (rosettes,); use: (rosettes,) bool,
    True for the effective rosettes. Returns a dict (None if theta_avg is NaN):
        section (k,) 1-based numbers, n_all (k,), m (k,), eps_i (k,), cy_i (k,),
        Cy, eps_m, n (sections holding a rosette), of (rosettes,) 1-based section
        of each rosette, y (rosettes,) distance from the reference line,
        cyi_xy (k, 2) where Cy_i lies on the wall (NaN where there is none).
    """
    if not np.isfinite(theta_avg) or width <= 0:
        return None
    _, n_sec, bounds, _ = _cuts(section_angle(theta_avg), width, start, wall_w, wall_h, segments=False)
    k = len(bounds) - 1
    of = np.clip(np.searchsorted(bounds, xy @ n_sec, side="right") - 1, 0, k - 1)
    corner, d_ref, n_ref = reference_frame(theta_avg, wall_w, wall_h)
    y = (xy - corner) @ n_ref

    ok = np.isfinite(emin)
    eff = ok & use
    n_all = np.bincount(of[ok], minlength=k)
    m = np.bincount(of[eff], minlength=k)
    with np.errstate(divide="ignore", invalid="ignore"):
        eps_i = np.bincount(of[ok], emin[ok], minlength=k) / n_all          # NaN where empty
        se = np.bincount(of[eff], emin[eff], minlength=k)
        cy_i = np.where((m > 0) & (se != 0),
                        np.bincount(of[eff], emin[eff] * y[eff], minlength=k) / se, np.nan)

    has = np.isfinite(eps_i)
    both = has & np.isfinite(cy_i)
    w = eps_i[both].sum()
    cy = (eps_i[both] * cy_i[both]).sum() / w if both.any() and w != 0 else np.nan
    eps_m = eps_i[has].mean() if has.any() else np.nan

    # where to draw Cy_i: Cy_i from the reference line, halfway along section i
    mid = (bounds[:-1] + bounds[1:]) / 2                       # along n_sec (parallel to d_ref)
    t = (mid - corner @ n_sec) / (d_ref @ n_sec)
    cyi_xy = corner + cy_i[:, None] * n_ref + t[:, None] * d_ref

    reg = influence_regions(of, y, eff, mid, n_sec, corner, n_ref, wall_w, wall_h)
    we = reg["we_i"]
    ok_w = has & np.isfinite(we)
    sw = eps_i[ok_w].sum()
    weq = (eps_i[ok_w] * we[ok_w]).sum() / sw if ok_w.any() and sw != 0 else np.nan
    return {"section": np.arange(1, k + 1), "n_all": n_all, "m": m, "eps_i": eps_i, "cy_i": cy_i,
            "Cy": cy, "eps_m": eps_m, "n": int(has.sum()), "of": of + 1, "y": y, "cyi_xy": cyi_xy,
            "eff": eff, "bounds": bounds, "Weq": weq, **reg}


def influence_regions(of, y, eff, mid, n_sec, corner, n_ref, wall_w, wall_h):
    """Influence region of every rosette along its section, and the counted run.

    of: 0-based section of each rosette; y: distance from the reference line;
    eff: effective rosettes; mid: centre of each section along n_sec. Returns
        reg_lo, reg_hi (rosettes,)  region limits in y
        counted (rosettes,)         region is part of the We_i run
        end_lo, end_hi (k,)         where the centre line of the section meets the wall, in y
        we_i, we_lo, we_hi (k,)     the run: length and limits in y (NaN if none)
    """
    k, nr = len(mid), len(y)
    reg_lo, reg_hi = np.full(nr, np.nan), np.full(nr, np.nan)
    counted = np.zeros(nr, bool)
    end_lo, end_hi, we_i, we_lo, we_hi = (np.full(k, np.nan) for _ in range(5))

    # where the centre line of each section meets the wall, as y (vectorized _clip_line)
    d_sec = np.array([-n_sec[1], n_sec[0]])                   # along the section lines (= +-n_ref)
    p0 = mid[:, None] * n_sec                                 # (k, 2)
    lo, hi = np.full(k, -np.inf), np.full(k, np.inf)
    for axis, size in ((0, wall_w), (1, wall_h)):
        if abs(d_sec[axis]) < 1e-12:
            bad = (p0[:, axis] < 0) | (p0[:, axis] > size)
            lo[bad], hi[bad] = np.inf, -np.inf
            continue
        t1, t2 = -p0[:, axis] / d_sec[axis], (size - p0[:, axis]) / d_sec[axis]
        lo, hi = np.maximum(lo, np.minimum(t1, t2)), np.minimum(hi, np.maximum(t1, t2))
    hit = hi - lo > 1e-6
    y0, sgn = (p0 - corner) @ n_ref, d_sec @ n_ref
    ya, yb = y0 + lo * sgn, y0 + hi * sgn
    end_lo[hit], end_hi[hit] = np.minimum(ya, yb)[hit], np.maximum(ya, yb)[hit]

    # walk the rosettes section by section, in order of y (plain Python: small lists)
    order = np.lexsort((y, of))
    idx, secs, ys, es = order.tolist(), of[order].tolist(), y[order].tolist(), eff[order].tolist()
    rl, rh, cnt = reg_lo.tolist(), reg_hi.tolist(), [False] * nr
    elo, ehi = end_lo.tolist(), end_hi.tolist()
    g = 0
    while g < nr:
        s, g2 = secs[g], g
        while g2 + 1 < nr and secs[g2 + 1] == s:
            g2 += 1
        if hit[s]:
            yy = ys[g:g2 + 1]
            cuts = [min(elo[s], yy[0])] + [(u + v) / 2 for u, v in zip(yy, yy[1:])] + [max(ehi[s], yy[-1])]
            for j, r in enumerate(idx[g:g2 + 1]):
                rl[r], rh[r] = cuts[j], cuts[j + 1]
            best, j, e = None, 0, es[g:g2 + 1]                # longest unbroken effective run
            while j < len(e):
                if not e[j]:
                    j += 1
                    continue
                j2 = j
                while j2 + 1 < len(e) and e[j2 + 1]:
                    j2 += 1
                if best is None or cuts[j2 + 1] - cuts[j] > best[0]:
                    best = (cuts[j2 + 1] - cuts[j], j, j2)
                j = j2 + 1
            if best is not None:
                we_i[s], we_lo[s], we_hi[s] = best[0], cuts[best[1]], cuts[best[2] + 1]
                for r in idx[g + best[1]:g + best[2] + 1]:
                    cnt[r] = True
        g = g2 + 1
    reg_lo, reg_hi, counted = np.array(rl), np.array(rh), np.array(cnt)
    return {"reg_lo": reg_lo, "reg_hi": reg_hi, "counted": counted, "end_lo": end_lo,
            "end_hi": end_hi, "we_i": we_i, "we_lo": we_lo, "we_hi": we_hi}


def clip_polygon(poly, n, c, keep="ge"):
    """Part of the polygon (list of points) with n.p >= c (keep="ge") or <= c."""
    sign = 1 if keep == "ge" else -1
    out = []
    pts = [np.asarray(p, float) for p in poly]
    for a, b in zip(pts, pts[1:] + pts[:1]):
        fa, fb = sign * (n @ a - c), sign * (n @ b - c)
        if fa >= 0:
            out.append(a)
        if fa * fb < 0:
            out.append(a + (b - a) * fa / (fa - fb))
    return out


def region_polygons(theta_avg, wall_w, wall_h, sec):
    """Polygons to draw the influence regions of one step (sec from section_strain).
    Returns a list of (points, kind), kind one of:
        "counted"   region in the We_i run
        "effective" effective rosette outside the run
        "off"       rosette that is not effective
        "end"       triangle between the centre-line wall point and the slanted
                    wall edge, next to a counted region (drawn, not counted)
    """
    if sec is None:
        return []
    _, n_sec, _, _ = _cuts(section_angle(theta_avg), 1e9, 0, wall_w, wall_h, segments=False)
    corner, _, n_ref = reference_frame(theta_avg, wall_w, wall_h)
    c0 = n_ref @ corner
    wall = [(0, 0), (wall_w, 0), (wall_w, wall_h), (0, wall_h)]
    bounds, of = sec["bounds"], sec["of"] - 1
    out = []
    for s in range(len(bounds) - 1):
        strip = clip_polygon(clip_polygon(wall, n_sec, bounds[s]), n_sec, bounds[s + 1], "le")
        for r in np.flatnonzero(of == s):
            if not np.isfinite(sec["reg_lo"][r]):
                continue
            poly = clip_polygon(clip_polygon(strip, n_ref, c0 + sec["reg_lo"][r]),
                                n_ref, c0 + sec["reg_hi"][r], "le")
            kind = "counted" if sec["counted"][r] else "effective" if sec["eff"][r] else "off"
            if len(poly) >= 3:
                out.append((poly, kind))
        if np.isfinite(sec["we_lo"][s]):
            for lim, keep, end in ((sec["we_lo"][s], "le", sec["end_lo"][s]),
                                   (sec["we_hi"][s], "ge", sec["end_hi"][s])):
                if lim == end:                                # the run reaches this end
                    tri = clip_polygon(strip, n_ref, c0 + lim, keep)
                    if len(tri) >= 3:
                        out.append((tri, "end"))
    return out


def strut_sections(res, xy, width, start, wall_w, wall_h):
    """section_strain for every step. Returns (per_step, Cy, eps_m, n, Weq): per_step
    is a list of dicts (or None), the others (steps,) arrays."""
    per_step = [section_strain(res["theta_avg"][i], width, start, wall_w, wall_h, xy,
                               res["emin"][i], res["strut_use"][i])
                for i in range(len(res["theta_avg"]))]
    cy = np.array([np.nan if r is None else r["Cy"] for r in per_step])
    eps_m = np.array([np.nan if r is None else r["eps_m"] for r in per_step])
    n = np.array([0 if r is None else r["n"] for r in per_step])
    weq = np.array([np.nan if r is None else r["Weq"] for r in per_step])
    return per_step, cy, eps_m, n, weq
