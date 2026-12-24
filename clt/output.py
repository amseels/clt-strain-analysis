"""
Output handling: write the Excel results and export frames to folders.
"""

import shutil
from concurrent.futures import ProcessPoolExecutor, as_completed

import numpy as np
import pandas as pd

from .plot import QuiverFigure, step_title

try:                                    # xlsxwriter writes ~4x faster; openpyxl as fallback
    import xlsxwriter  # noqa: F401
    EXCEL_ENGINE = "xlsxwriter"
except ImportError:
    EXCEL_ENGINE = "openpyxl"


def write_excel(path, data, res):
    sheets = {
        "emin": res["emin"],
        "theta_deg": np.degrees(res["theta"]),
        "theta_min_deg": np.degrees(res["theta_min"]),
        "theta_opp_deg": np.degrees(res["theta_opp"]),
        "eminx": res["eminx"],
        "eminy": res["eminy"],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(path, engine=EXCEL_ENGINE) as xw:
        for name, arr in sheets.items():
            df = pd.concat([data.info, pd.DataFrame(arr, columns=data.names)], axis=1)
            df.to_excel(xw, sheet_name=name, index=False)
        strut = data.info.assign(theta_avg_deg=res["theta_avg"], section_angle_deg=res["theta_ref"],
                                 n_rosettes_used=res["n_strut"], emax_limit=res["emax"],
                                 Cy_mm=res["Cy"], eps_m=res["eps_m"], n_sections=res["n_sections"],
                                 Weq_mm=res["Weq"], strut_angle_deg=res["strut_angle"],
                                 sigma_m_MPa=res["sigma_m"], Vc_kN=res["Vc"])
        strut.to_excel(xw, sheet_name="strut", index=False)
        section_table(data, res).to_excel(xw, sheet_name="sections", index=False)


def section_table(data, res):
    """One row per step and section: rosettes (all / effective), eps_i, Cy_i, We_i."""
    rows = []
    for i, sec in enumerate(res["sections"]):
        if sec is None:
            continue
        r = data.info.iloc[i]
        for k in range(len(sec["section"])):
            rows.append((r.Step, r.Label, sec["section"][k], sec["n_all"][k], sec["m"][k],
                         sec["eps_i"][k], sec["cy_i"][k], sec["we_i"][k]))
    return pd.DataFrame(rows, columns=["Step", "Label", "section", "n_rosettes", "m_effective",
                                       "eps_i", "Cy_i_mm", "We_i_mm"])


def frame_path(out_dir, tag, step):
    return out_dir / f"{tag}_{step:04d}.png"


def render_step(fig, data, res, i):
    r = data.info.iloc[i]
    fig.draw(res["eminx"][i], res["eminy"][i], step_title(r.Label, r.Step), strut_of(res, i))


def strut_of(res, i):
    """What the sections / strut drawings need of step i (see QuiverFigure.draw)."""
    sec = res["sections"][i]
    return {"theta": res["theta_avg"][i], "cy": res["Cy"][i], "use": res["strut_use"][i],
            "cyi_xy": None if sec is None else sec["cyi_xy"], "sec": sec,
            "weq": res["Weq"][i]}


def frame_jobs(data, res, out_dir, tag):
    """One (path, eminx, eminy, title, strut) per step."""
    return [(frame_path(out_dir, tag, r.Step), res["eminx"][i], res["eminy"][i],
             step_title(r.Label, r.Step), strut_of(res, i))
            for i, r in data.info.iterrows()]


def _render(jobs, layout, image):
    fig = QuiverFigure(layout, image)
    for path, ex, ey, title, strut in jobs:
        fig.draw(ex, ey, title, strut)
        fig.save(path)
    fig.close()
    return len(jobs)


class Cancelled(Exception):
    pass


def render_frames(jobs, layout, image, workers=1, progress=None, cancelled=None):
    """Render jobs on `workers` processes (each keeps its own figure).
    progress(done, total) is called as frames finish; cancelled() -> True stops
    early and raises Cancelled."""
    total = len(jobs)
    cancelled = cancelled or (lambda: False)
    if workers <= 1:
        fig = QuiverFigure(layout, image)
        try:
            for k, (path, ex, ey, title, strut) in enumerate(jobs, 1):
                if cancelled():
                    raise Cancelled()
                fig.draw(ex, ey, title, strut)
                fig.save(path)
                if progress:
                    progress(k, total)
        finally:
            fig.close()
        return

    n_chunks = min(total, workers * 8)
    chunks = [jobs[k::n_chunks] for k in range(n_chunks)]
    done = 0
    pool = ProcessPoolExecutor(workers)
    stopped = False
    try:
        futures = [pool.submit(_render, c, layout, image) for c in chunks]
        for f in as_completed(futures):
            done += f.result()
            if progress:
                progress(done, total)
            if cancelled():
                stopped = True
                raise Cancelled()
    finally:
        # on cancel: drop queued chunks and return now (running ones finish in the background)
        pool.shutdown(wait=not stopped, cancel_futures=stopped)


def copy_cyc_frames(data, out_dir, cyc_dir, tag):
    """Duplicate frames of steps whose cyc cell is not blank."""
    cyc_dir.mkdir(parents=True, exist_ok=True)
    rows = data.info[data.info.cyc != ""]
    for _, r in rows.iterrows():
        shutil.copy2(frame_path(out_dir, tag, r.Step), cyc_dir / f"{tag}_{r.Step:04d}_{r.cyc}.png")
    return len(rows)
