"""
Shear resistance of the infill wall from the equivalent diagonal strut
(paper section 4.7, Eq. 20; no plotting, no files):

    Vc = Weq * cos(theta) * sigma_m * t

    Weq      equivalent strut width (mm), see sections.py
    theta    main strut angle, taken from the horizontal (0..90 deg):
             theta_avg if theta_avg <= 90 else 180 - theta_avg
    sigma_m  compressive stress (MPa) at the mean principal compressive strain
             eps_m, read from the stress-strain curve (Fig. 13) by linear
             interpolation; (0, 0) is the start of the curve, and a strain past
             the last point gives no value
    t        wall thickness (mm)

Strains and stresses are used as magnitudes (compression positive). Vc in kN.
"""

import numpy as np


def clean_curve(curve):
    """Stress-strain curve [[strain (microstrain), stress (MPa)], ...] -> sorted magnitudes,
    starting at (0, 0). Rows that are not two numbers are dropped."""
    pts = []
    for row in curve or []:
        try:
            e, s = float(row[0]), float(row[1])
        except (TypeError, ValueError, IndexError):
            continue
        if np.isfinite(e) and np.isfinite(s):
            pts.append((abs(e), abs(s)))
    pts = sorted(set(pts))
    if pts and pts[0][0] > 0:
        pts.insert(0, (0.0, 0.0))
    return np.array(pts, float).reshape(-1, 2)


def stress_at(eps_m, curve):
    """sigma_m (MPa) for each |eps_m| (microstrain); NaN without a curve or past its end."""
    pts = clean_curve(curve)
    e = np.abs(np.asarray(eps_m, float))
    if len(pts) < 2:
        return np.full(e.shape, np.nan)
    return np.interp(e, pts[:, 0], pts[:, 1], left=np.nan, right=np.nan)


def strut_angle(theta_avg):
    """Main strut angle from the horizontal, 0..90 deg."""
    th = np.asarray(theta_avg, float)
    return np.where(th <= 90, th, 180 - th)


def shear_resistance(res, curve, thickness):
    """Per step: strut angle (deg), sigma_m (MPa) and Vc (kN)."""
    angle = strut_angle(res["theta_avg"])
    sigma = stress_at(res["eps_m"], curve)
    vc = res["Weq"] * np.cos(np.radians(angle)) * sigma * thickness / 1000
    return {"strut_angle": angle, "sigma_m": sigma, "Vc": vc}
