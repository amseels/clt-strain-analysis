"""
Core processing: read rosette data and compute minimum principal strain.

No plotting and no file writing here.

Per rosette (Ea = L, Eb = V, Ec = R, in microstrain; L is 45 deg from the x axis):
    gamma_xy  = 2*Eb - Ea - Ec
    emin      = (Ea+Ec)/2 - sqrt(((Ea-Ec)/2)^2 + (gamma_xy/2)^2)
    theta     = 0.5*atan(gamma_xy / (Ea-Ec))       measured from gauge L, -45..+45 deg
    theta_min = theta + 90 + 45   if Ea > Ec        theta points to emax -> +90 to emin
              = theta + 45        otherwise         theta already points to emin
                (+45 turns the angle from gauge L to the global x axis)
    theta_opp = theta_min + 180

Per step, the main strut angle is the emin-weighted average of theta_min over
the rosettes whose strut leans the way the shear pushes (see theta_average).
"""

import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

FIRST_STRAIN_COL = 31   # 1-based Excel column of the first gauge (AE)
N_ROSETTE = 42          # 7 columns x 6 rows
HEADER_ROWS = 3         # name, column number, unit
COL_STEP, COL_CYC, COL_COMMENT, COL_SHEAR, COL_DRIFT = 2, 3, 4, 5, 6   # 0-based: STEP, cyc, comment1, Shear Strength, drift

# comment1 of a peak row, e.g. "+1/25_2" = +1/25 rad (4.0 %), 2nd cycle
PEAK_RE = re.compile(r"^\s*([+-])\s*1\s*/\s*([\d.]+)\s*_\s*(\d+)\s*$")
DRIFT_TOL = 0.3         # % : comment value further than this from the measured drift -> use measured
EN_DASH = "\u2013"


@dataclass
class RosetteData:
    info: pd.DataFrame  # one row per step: Step, cyc, comment1, Shear (kN), Drift (%), Label
    names: list         # rosette names in sheet order (H1..H6, G1.., ..., A6)
    Ea: np.ndarray      # (steps, rosettes)
    Eb: np.ndarray
    Ec: np.ndarray
    notes: list = field(default_factory=list)   # warnings from the labelling
    source: pd.DataFrame = None  # the sheet columns that were read, headed "AE  H1-L", for checking
    strain_cols: list = None     # per rosette, the Excel letters of its L, V, R columns


def col_letter(i):
    """0-based column index -> Excel letters (0 -> A, 30 -> AE)."""
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def load_rosettes(path, sheet, first_col=FIRST_STRAIN_COL, n_rosette=N_ROSETTE):
    raw = pd.read_excel(path, sheet_name=sheet, header=None)
    header = raw.iloc[0]
    body = raw.iloc[HEADER_ROWS:]
    body = body[pd.to_numeric(body.iloc[:, 2], errors="coerce").notna()].reset_index(drop=True)

    c0 = first_col - 1
    if raw.shape[1] < c0 + 3 * n_rosette:
        raise ValueError(f"sheet has {raw.shape[1]} columns, needs {c0 + 3 * n_rosette} "
                         f"({n_rosette} rosettes x 3 gauges from column {first_col})")
    strain = body.iloc[:, c0:c0 + 3 * n_rosette].apply(pd.to_numeric, errors="coerce")
    strain = strain.to_numpy(float).reshape(len(body), n_rosette, 3)

    info = pd.DataFrame({
        "Step": body.iloc[:, COL_STEP].astype(int),
        "cyc": body.iloc[:, COL_CYC].fillna("").astype(str).str.strip(),
        "comment1": body.iloc[:, COL_COMMENT].fillna("").astype(str).str.strip(),
        "Shear (kN)": pd.to_numeric(body.iloc[:, COL_SHEAR], errors="coerce"),
        "Drift (%)": pd.to_numeric(body.iloc[:, COL_DRIFT], errors="coerce"),
    })
    info["Label"], notes = phase_labels(info)
    names = [str(header[c0 + 3 * n]).rsplit("-", 1)[0] for n in range(n_rosette)]

    used = [COL_STEP, COL_CYC, COL_COMMENT, COL_SHEAR, COL_DRIFT] + list(range(c0, c0 + 3 * n_rosette))
    source = body.iloc[:, used].copy()
    source.columns = [f"{col_letter(c)}  {header[c]}" for c in used]
    strain_cols = [[col_letter(c0 + 3 * n + k) for k in range(3)] for n in range(n_rosette)]
    return RosetteData(info, names, strain[..., 0], strain[..., 1], strain[..., 2], notes,
                       source, strain_cols)


def phase_labels(info):
    """Label every step as Load / Peak / Unload of a loading half-cycle.

    A row whose comment1 is filled is a peak ("+1/25_2" -> "+4.0% (2) Peak").
    Load   = rows after the previous segment, up to the row before the peak.
    Unload = rows after the peak, up to and including the next row with cyc "E".
    Returns (labels, notes).
    """
    n = len(info)
    steps = info["Step"].tolist()
    cyc = info["cyc"].str.upper().tolist()
    com = info["comment1"].tolist()
    drift = info["Drift (%)"].to_numpy(float)
    labels, notes = [""] * n, []

    peaks = []
    for i in range(n):
        if not com[i]:
            continue
        m = PEAK_RE.match(com[i])
        if m:
            peaks.append((i, m))
        else:
            notes.append(f"step {steps[i]}: comment1 '{com[i]}' not recognised (expected e.g. +1/25_2)")

    start = 0
    for k, (p, m) in enumerate(peaks):
        sign, den, order = m.groups()
        value = 100 / float(den)
        measured = abs(drift[p])
        if np.isfinite(measured) and abs(value - measured) > DRIFT_TOL:
            notes.append(f"step {steps[p]}: comment1 '{com[p]}' = {value:.1f}% but measured drift "
                         f"is {measured:.1f}%; using {measured:.1f}%")
            value = measured
        head = f"{'+' if sign == '+' else EN_DASH}{value:.1f}% ({order})"

        nxt = peaks[k + 1][0] if k + 1 < len(peaks) else n
        end = next((j for j in range(p + 1, nxt) if cyc[j] == "E"), None)
        if end is None:
            end = nxt - 1
            if p + 1 < nxt:
                notes.append(f"step {steps[p]}: no 'E' row before the next peak; "
                             f"Unload runs to step {steps[end]}")
        for j in range(start, p):
            labels[j] = f"{head} Load"
        labels[p] = f"{head} Peak"
        for j in range(p + 1, end + 1):
            labels[j] = f"{head} Unload"
        start = end + 1
    return labels, notes


def principal_strain(Ea, Eb, Ec):
    """Return dict of arrays (same shape as inputs). Angles in radians."""
    gamma = 2 * Eb - Ea - Ec
    radius = np.hypot((Ea - Ec) / 2, gamma / 2)
    emin = (Ea + Ec) / 2 - radius

    with np.errstate(divide="ignore", invalid="ignore"):
        theta = 0.5 * np.arctan(gamma / (Ea - Ec))

    # '>' as in the MATLAB script. Note: when Ea == Ec, atan(+-Inf) gives theta = +-45 deg,
    # which is the emax direction, so those cells point to emax (90 deg off).
    # Use '>=' to send them to the +90 branch instead (47 cells in EDITFRONT).
    # (Ea == Ec and gamma == 0 gives NaN: equal principal strains, no direction.)
    theta_min = theta + np.where(Ea > Ec, np.pi / 2 + np.pi / 4, np.pi / 4)
    theta_opp = theta_min + np.pi

    return {
        "emin": emin,
        "theta": theta,
        "theta_min": theta_min,
        "theta_opp": theta_opp,
        "eminx": emin * np.cos(theta_min),
        "eminy": emin * np.sin(theta_min),
    }


def theta_average(emin, theta_min, shear, emax=np.inf):
    """Main strut angle of each step.

    emin, theta_min: (steps, rosettes), theta_min in radians (0..180 deg from x).
    shear: (steps,) Shear Strength (kN).
    emax: limit set by the user (microstrain); only rosettes with emin < emax count.

    Only rosettes with emin < emax whose emin direction leans with the shear are used:
        shear > 0  ->  theta_min in quadrant 2 (90..180 deg, falling to the right)
        shear < 0  ->  theta_min in quadrant 1 (0..90 deg, rising to the right)
    (In EDITFRONT, front view, about 90 % of the struts lean this way at
    |shear| > 20 kN, so this keeps the main strut.)

        theta_avg = sum(emin * theta_min) / sum(emin)      over those rosettes
        theta_ref = theta_avg + 90 if theta_avg < 90 else theta_avg - 90
                    (direction across the strut, of the reference line)

    Steps with zero shear, or no rosette left, get NaN.
    Returns dict of (steps,) arrays: theta_avg (deg), theta_ref (deg), n_strut, and
    strut_use (steps, rosettes): True for the rosettes used (the effective ones).
    """
    deg = np.degrees(theta_min) % 180
    shear = np.asarray(shear, float)[:, None]
    q1 = deg < 90
    with np.errstate(invalid="ignore"):
        use = (np.where(shear > 0, ~q1, q1) & (shear != 0) & np.isfinite(deg) & np.isfinite(emin)
               & (emin < emax))

    w = np.where(use, emin, 0.0)
    total = w.sum(axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        avg = np.where(total != 0, (w * np.where(use, deg, 0.0)).sum(axis=1) / total, np.nan)
    ref = np.where(avg < 90, avg + 90, avg - 90)
    return {"theta_avg": avg, "theta_ref": ref, "n_strut": use.sum(axis=1), "emax": emax,
            "strut_use": use}
