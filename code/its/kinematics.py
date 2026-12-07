"""
Cleaned positions, and the velocity and acceleration derived from them.

clean_positions() repairs tracking glitches in translation_x/y first: a
step between two samples faster than MAX_STEP_SPEED is a jump the
cyclist can't have made (e.g. the tracker briefly puts the id on another
object). If the track comes back within GLITCH_MAX_DURATION, to a position
reachable from before the jump at no more than MAX_STEP_SPEED, the
samples in between are wrong: they are replaced by a straight line in time
between the good positions before and after. A jump that doesn't come
back is left as it is, and derive_kinematics() doesn't differentiate
across it (the track is split there).

The dataset's own velocity_* and acceleration_* columns are not used: the
velocity and acceleration are the first and second time derivatives of the
position (translation_x/y, metres), each track on its own.

Differentiating twice over 0.08 s turns position errors of a few
centimetres into several m/s², so the derivatives are taken with a
Savitzky-Golay filter: a quadratic is fitted over a window of
KINEMATICS_WINDOW seconds around every sample, and its slope and curvature
give the velocity and acceleration. Near the ends of a track the window
is fitted on the first / last samples, so those values are less certain.

Tracks are split where the sampling isn't regular (a step other than the
usual one) and at jumps clean_positions() left, and each piece is
differentiated on its own. A piece shorter
than the window uses the largest window that fits (at least 3 samples);
pieces of 1-2 samples get NaN.

Always differentiate complete tracks: cutting a track first (to a time
window, an area or one part) gives wrong values at the cut.

    from its.kinematics import clean_positions, derive_kinematics
    df = clean_positions(df)        # repairs translation_x/y (out-and-back glitches)
    df = derive_kinematics(df)      # overwrites velocity_x/y, acceleration_x/y
"""

import numpy as np
import pandas as pd
from scipy.signal import savgol_filter

from its.config import GLITCH_MAX_DURATION, KINEMATICS_WINDOW, MAX_STEP_SPEED

KINEMATIC_COLUMNS = ("velocity_x", "velocity_y", "acceleration_x", "acceleration_y")
POLYORDER = 2           # quadratic fit: the lowest order that has an acceleration


def window_samples(window: float, dt: float) -> int:
    """Odd number of samples covering about `window` seconds (at least 3)."""
    return max(3, 2 * int(np.floor(window / (2 * dt) + 1e-9)) + 1)


def metadata(dt: float, window: float = KINEMATICS_WINDOW) -> dict:
    """How the columns were made, for file metadata and checks."""
    return {"method": "savgol", "source": "translation_x/y", "window_s": float(window),
            "window_samples": window_samples(window, dt), "polyorder": POLYORDER,
            "dt": float(dt), "columns": list(KINEMATIC_COLUMNS),
            "split_above_step_speed": float(MAX_STEP_SPEED)}


def _track_order(df):
    """Row order sorting by track, then time; and its inverse."""
    order = np.lexsort((df["timestamp"].to_numpy(), df["track_id"].to_numpy()))
    inverse = np.empty_like(order)
    inverse[order] = np.arange(len(order))
    return order, inverse


def clean_positions(df: pd.DataFrame, max_step_speed: float = MAX_STEP_SPEED,
                    max_duration: float = GLITCH_MAX_DURATION) -> pd.DataFrame:
    """
    Repair out-and-back glitches in translation_x/y (see the module docstring),
    per track. The rows keep their order; translation_x/y are overwritten.
    Returns df, with df.attrs["position_cleaning"] = what was done.
    """
    info = {"max_step_speed": float(max_step_speed), "max_duration_s": float(max_duration),
            "jumps": 0, "glitches_repaired": 0, "samples_repaired": 0, "jumps_kept": 0}
    if len(df) < 2:
        df.attrs["position_cleaning"] = info
        return df
    order, inverse = _track_order(df)
    tid = df["track_id"].to_numpy()[order]
    t = df["timestamp"].to_numpy(dtype=float)[order]
    x = df["translation_x"].to_numpy(dtype=float)[order].copy()
    y = df["translation_y"].to_numpy(dtype=float)[order].copy()

    with np.errstate(divide="ignore", invalid="ignore"):
        step = np.hypot(np.diff(x), np.diff(y)) / np.diff(t)
    jump = np.flatnonzero((tid[1:] == tid[:-1]) & (step > max_step_speed)) + 1   # row after it
    info["jumps"] = int(len(jump))

    done = -1                                   # rows up to here are already repaired
    for i in jump:
        if i <= done:
            continue
        a = i - 1                               # last good sample before the jump
        k = i
        found = None
        while k < len(t) and tid[k] == tid[a] and t[k] - t[a] <= max_duration + 1e-9:
            if np.hypot(x[k] - x[a], y[k] - y[a]) <= max_step_speed * (t[k] - t[a]):
                found = k                       # back where it could be: a glitch
                break
            k += 1
        if found is None:
            info["jumps_kept"] += 1
            continue
        f = (t[i:found] - t[a]) / (t[found] - t[a])
        x[i:found] = x[a] + f * (x[found] - x[a])
        y[i:found] = y[a] + f * (y[found] - y[a])
        info["glitches_repaired"] += 1
        info["samples_repaired"] += int(found - i)
        done = int(found)

    df["translation_x"] = x[inverse]
    df["translation_y"] = y[inverse]
    df.attrs["position_cleaning"] = info
    return df


def _differentiate(pos, n, dt):
    """(velocity, acceleration) of one regularly sampled piece."""
    if len(pos) < 3:
        return np.full(len(pos), np.nan), np.full(len(pos), np.nan)
    n = min(n, len(pos) if len(pos) % 2 else len(pos) - 1)
    return (savgol_filter(pos, n, POLYORDER, deriv=1, delta=dt),
            savgol_filter(pos, n, POLYORDER, deriv=2, delta=dt))


def derive_kinematics(df: pd.DataFrame, window: float = KINEMATICS_WINDOW) -> pd.DataFrame:
    """
    Set velocity_x/y (m/s) and acceleration_x/y (m/s²) of every row from the
    positions (translation_x/y, metres) of its track (track_id, timestamp).
    The rows keep their order; the four columns are added or overwritten.
    Returns df, with df.attrs["kinematics"] = metadata().
    """
    if df.empty:
        for c in KINEMATIC_COLUMNS:
            df[c] = pd.Series(dtype=float)
        return df
    order, inverse = _track_order(df)
    tid = df["track_id"].to_numpy()[order]
    t = df["timestamp"].to_numpy(dtype=float)[order]
    x = df["translation_x"].to_numpy(dtype=float)[order]
    y = df["translation_y"].to_numpy(dtype=float)[order]

    steps = np.diff(t)[tid[1:] == tid[:-1]]
    dt = float(np.median(steps)) if len(steps) else 0.08
    n = window_samples(window, dt)

    # a new piece starts at every new track, at every irregular step and at every
    # jump faster than MAX_STEP_SPEED (one clean_positions() couldn't repair)
    new = np.ones(len(t), bool)
    with np.errstate(divide="ignore", invalid="ignore"):
        fast = np.hypot(np.diff(x), np.diff(y)) / np.diff(t) > MAX_STEP_SPEED
    new[1:] = ((tid[1:] != tid[:-1]) | ~np.isclose(np.diff(t), dt, rtol=0, atol=dt * 1e-3)
               | fast)
    bounds = np.append(np.flatnonzero(new), len(t))

    out = np.full((4, len(t)), np.nan)
    for a, b in zip(bounds[:-1], bounds[1:]):
        out[0, a:b], out[2, a:b] = _differentiate(x[a:b], n, dt)
        out[1, a:b], out[3, a:b] = _differentiate(y[a:b], n, dt)

    for k, c in enumerate(KINEMATIC_COLUMNS):
        df[c] = out[k, inverse]
    df.attrs["kinematics"] = metadata(dt, window)
    return df
