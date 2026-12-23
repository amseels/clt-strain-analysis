"""
Output handling: write the Excel results and export frames to folders.
"""

import shutil
from concurrent.futures import ProcessPoolExecutor, as_completed

import numpy as np
import pandas as pd

from .plot import QuiverFigure, step_title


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
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        for name, arr in sheets.items():
            df = pd.concat([data.info, pd.DataFrame(arr, columns=data.names)], axis=1)
            df.to_excel(xw, sheet_name=name, index=False)


def frame_path(out_dir, tag, step):
    return out_dir / f"{tag}_{step:04d}.png"


def render_step(fig, data, res, i):
    r = data.info.iloc[i]
    fig.draw(res["eminx"][i], res["eminy"][i], step_title(r.Step, r.cyc, r["Drift (%)"]))


def frame_jobs(data, res, out_dir, tag):
    """One (path, eminx, eminy, title) per step."""
    return [(frame_path(out_dir, tag, r.Step), res["eminx"][i], res["eminy"][i],
             step_title(r.Step, r.cyc, r["Drift (%)"]))
            for i, r in data.info.iterrows()]


def _render(jobs, layout, image):
    fig = QuiverFigure(layout, image)
    for path, ex, ey, title in jobs:
        fig.draw(ex, ey, title)
        fig.save(path)
    fig.close()
    return len(jobs)


def render_frames(jobs, layout, image, workers=1, progress=None):
    """Render jobs on `workers` processes (each keeps its own figure).
    progress(done, total) is called as frames finish."""
    total = len(jobs)
    if workers <= 1:
        fig = QuiverFigure(layout, image)
        for k, (path, ex, ey, title) in enumerate(jobs, 1):
            fig.draw(ex, ey, title)
            fig.save(path)
            if progress:
                progress(k, total)
        fig.close()
        return

    n_chunks = min(total, workers * 8)
    chunks = [jobs[k::n_chunks] for k in range(n_chunks)]
    done = 0
    with ProcessPoolExecutor(workers) as pool:
        futures = [pool.submit(_render, c, layout, image) for c in chunks]
        for f in as_completed(futures):
            done += f.result()
            if progress:
                progress(done, total)


def copy_cyc_frames(data, out_dir, cyc_dir, tag):
    """Duplicate frames of steps whose cyc cell is not blank."""
    cyc_dir.mkdir(parents=True, exist_ok=True)
    rows = data.info[data.info.cyc != ""]
    for _, r in rows.iterrows():
        shutil.copy2(frame_path(out_dir, tag, r.Step), cyc_dir / f"{tag}_{r.Step:04d}_{r.cyc}.png")
    return len(rows)
