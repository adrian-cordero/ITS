"""
Elongation of a discharging queue: how the group of queue members spreads
out while it crosses.

Every member's position between its line passes is interpolated linearly
(start line, the N lines, end line). At every time step the group's
length is its spread along x (longitudinal, across the start line, the
direction of travel) and along y (transversal, along the start line). The
elongation is that length divided by the base length: the members' spread
at the trigger event's snapshot (the moment the queue is released).

x and y may be in local_frame() or start_line_frame(): both have the same
axes, and a spread does not depend on the origin.

    from its.analysis.elongation import base_lengths, elongation
    base = base_lengths(snapshot, members)
    e = elongation(passes, base)
"""

import numpy as np
import pandas as pd
import shapely

ELONGATION_COLUMNS = ["time", "n", "length_long", "length_transv",
                      "elongation_long", "elongation_transv", "hull_area"]

# time step (s) of the elongation curves
ELONGATION_DT = 0.1


def base_lengths(snapshot, members) -> dict:
    """
    The members' spread at the base moment.

    snapshot  positions of one event (track_id, x, y), e.g. the trigger
              event's rows of _event_positions.csv
    members   the queue members' track ids

    Returns {"long", "transv", "n", "missing"}: the spreads in metres
    (NaN with fewer than two members in the snapshot), how many members
    the snapshot has and how many it misses.
    """
    members = set(members)
    s = snapshot[snapshot["track_id"].isin(members)]
    n = len(s)
    if n < 2:
        long = transv = np.nan
    else:
        long = float(s["x"].max() - s["x"].min())
        transv = float(s["y"].max() - s["y"].min())
    return {"long": long, "transv": transv, "n": n, "missing": len(members) - n}


def elongation(passes, base, dt=ELONGATION_DT) -> pd.DataFrame:
    """
    Group length and elongation over time for one discharge.

    passes  the discharge's line passes (track_id, time, x, y)
    base    base_lengths() of the same discharge

    One row per time step from the first to the last pass at which at least
    two members are between their first and last pass (ELONGATION_COLUMNS).
    An elongation is NaN when its base length is 0 or unknown; hull_area
    (m², convex hull of the members) needs three members.
    """
    if passes.empty:
        return pd.DataFrame(columns=ELONGATION_COLUMNS)
    tracks = [(g["time"].to_numpy(), g["x"].to_numpy(), g["y"].to_numpy())
              for _, g in passes.sort_values("time").groupby("track_id")]
    times = np.arange(passes["time"].min(), passes["time"].max() + dt / 2, dt)

    # positions[k, j]: member k at times[j], NaN outside its first..last pass
    xs = np.full((len(tracks), len(times)), np.nan)
    ys = np.full_like(xs, np.nan)
    for k, (t, x, y) in enumerate(tracks):
        on = (times >= t[0]) & (times <= t[-1])
        xs[k, on] = np.interp(times[on], t, x)
        ys[k, on] = np.interp(times[on], t, y)

    n = np.sum(~np.isnan(xs), axis=0)
    keep = n >= 2
    with np.errstate(all="ignore"):
        long = np.nanmax(xs[:, keep], axis=0) - np.nanmin(xs[:, keep], axis=0)
        transv = np.nanmax(ys[:, keep], axis=0) - np.nanmin(ys[:, keep], axis=0)
    hull = [shapely.MultiPoint(np.column_stack([xs[ok, j], ys[ok, j]])).convex_hull.area
            if ok.sum() >= 3 else np.nan
            for j in np.flatnonzero(keep) for ok in [~np.isnan(xs[:, j])]]

    def ratio(length, b):
        return length / b if b and np.isfinite(b) else np.full_like(length, np.nan)

    return pd.DataFrame({
        "time": times[keep], "n": n[keep], "length_long": long, "length_transv": transv,
        "elongation_long": ratio(long, base["long"]),
        "elongation_transv": ratio(transv, base["transv"]),
        "hull_area": hull,
    }, columns=ELONGATION_COLUMNS)
