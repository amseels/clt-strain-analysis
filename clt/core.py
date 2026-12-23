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
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

FIRST_STRAIN_COL = 31   # 1-based Excel column of the first gauge (AE)
N_ROSETTE = 42          # 7 columns x 6 rows
HEADER_ROWS = 3         # name, column number, unit


@dataclass
class RosetteData:
    info: pd.DataFrame  # one row per step: Step, cyc, Drift (%)
    names: list         # rosette names in sheet order (H1..H6, G1.., ..., A6)
    Ea: np.ndarray      # (steps, rosettes)
    Eb: np.ndarray
    Ec: np.ndarray


def load_rosettes(path, sheet, first_col=FIRST_STRAIN_COL, n_rosette=N_ROSETTE):
    raw = pd.read_excel(path, sheet_name=sheet, header=None)
    header = raw.iloc[0]
    body = raw.iloc[HEADER_ROWS:]
    body = body[pd.to_numeric(body.iloc[:, 2], errors="coerce").notna()].reset_index(drop=True)

    c0 = first_col - 1
    if raw.shape[1] < c0 + 3 * n_rosette:
        raise ValueError(f"sheet punya {raw.shape[1]} kolom, butuh {c0 + 3 * n_rosette} "
                         f"({n_rosette} rosette x 3 gauge mulai kolom {first_col})")
    strain = body.iloc[:, c0:c0 + 3 * n_rosette].apply(pd.to_numeric, errors="coerce")
    strain = strain.to_numpy(float).reshape(len(body), n_rosette, 3)

    info = pd.DataFrame({
        "Step": body.iloc[:, 2].astype(int),
        "cyc": body.iloc[:, 3].fillna("").astype(str).str.strip(),
        "Drift (%)": pd.to_numeric(body.iloc[:, 6], errors="coerce"),
    })
    names = [str(header[c0 + 3 * n]).rsplit("-", 1)[0] for n in range(n_rosette)]
    return RosetteData(info, names, strain[..., 0], strain[..., 1], strain[..., 2])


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
