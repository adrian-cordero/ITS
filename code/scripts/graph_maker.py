"""
Group length, elongation, speed and acceleration of the queue discharges (results of
detect_queue_events.py, all parts).

    python code/scripts/graph_maker.py                          # all graphs
    python code/scripts/graph_maker.py --graphs by-size          # only the crossing summary
    python code/scripts/graph_maker.py --graphs main 3d          # main window and 3D figure
    python code/scripts/graph_maker.py --separate                # main window split up

--graphs picks the graphs (default: all of them):
    main      the main window (--separate: its figures in separate windows)
    3d        length over time in 3D
    by-size   crossing time, group size, speed and acceleration by number of
              cyclists, per crossing
main and by-size need the speed and acceleration from the bicycle file, so
3d on its own starts faster.

The main window has three columns:
    left    average and maximum group length scatters (m)
    middle  over time since the release: the group's longitudinal and
            transversal length (m) and elongation (length / length at
            the release), one line per discharge
    right   over time since the release: speed, |a| and longitudinal
            acceleration of every queue member
The 3D length-over-time figure has its own window. All are linked to one
discharge filter (its.viz.discharge_filter).

A last window, "Crossing time, group size and kinematics by number of
cyclists", has per crossing and number of cyclists the average and the
maximum crossing time (release -> last member at the end line), group
length (longitudinal, transversal), speed, |a| and longitudinal
acceleration of the members; the table is printed too. Click its legend
entries (a crossing, average or max) to show or hide those lines.
"""

import argparse

import _bootstrap  # noqa: F401
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import mplcursors
from mpl_toolkits.mplot3d import Axes3D

from its.analysis.elongation import base_lengths, elongation
from its.config import BICYCLE, KINEMATIC_SOURCE_COLUMNS, N_PARTS, QUEUE_EVENTS_RESULTS_DIR
from its.trajectories import add_kinematics, load_parts
from its.viz.discharge_filter import DischargeFilter

p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
GRAPHS = ("main", "3d", "by-size")
p.add_argument("--graphs", nargs="+", choices=GRAPHS, default=list(GRAPHS), metavar="GRAPH",
               help=f"graphs to make: {', '.join(GRAPHS)} (default: all)")
p.add_argument("--separate", action="store_true",
               help="the main window's figures each in their own window (e.g. to save them)")
args = p.parse_args()


# Loading data (results of detect_queue_events.py, all parts)
all_discharge_passes=pd.read_csv(QUEUE_EVENTS_RESULTS_DIR / "all_queue_discharge_passes.csv")  # members who reach the end line
all_discharge_queues=pd.read_csv(QUEUE_EVENTS_RESULTS_DIR / "all_queue_discharge_queues.csv")
all_discharges=pd.read_csv(QUEUE_EVENTS_RESULTS_DIR / "all_queue_discharges.csv")  # queue discharges only, no rolling starts
all_event_positions=pd.read_csv(QUEUE_EVENTS_RESULTS_DIR / "all_event_positions.csv")

# Discharges with at least 2 cyclists reaching the start line
valid_discharges = all_discharges.loc[
    all_discharges["n_reached_start"] >= 2,
    "discharge_id"
]

# Group length and elongation over time, with its.analysis.elongation (the same
# calculation view_discharges.py shows): positions between the line passes are
# interpolated linearly every ELONGATION_DT s, and the base length is the queue
# members' spread at the trigger event's snapshot (the release). Only members count,
# also in the base: other cyclists in that snapshot are left out.
passes_of = dict(tuple(all_discharge_passes.groupby("discharge_id")))
members_of = all_discharge_queues.groupby("discharge_id")["track_id"].apply(list)
positions_of = dict(tuple(all_event_positions.groupby("event_id")))
no_positions = all_event_positions.iloc[0:0]
discharge_row = all_discharges.set_index("discharge_id")

results = []
for discharge_id in valid_discharges.values:
    d = discharge_row.loc[discharge_id]
    passes = passes_of[discharge_id]
    snapshot = positions_of.get(d["trigger_event_id"], no_positions)
    base = base_lengths(snapshot, members_of[discharge_id])
    e = elongation(passes, base)
    if e.empty:                 # never two members on the crossing at the same time
        continue
    results.append(e.assign(
        discharge_id=discharge_id,
        n_cyclists=passes["track_id"].nunique(),
        area=d["area"],
        base_length_long=base["long"],
        base_length_transv=base["transv"],
        base_members_missing=base["missing"],
    ))

data_out = pd.concat(results, ignore_index=True)[
    ["discharge_id", "n_cyclists", "time", "n", "area", "hull_area",
     "base_length_long", "base_length_transv", "base_members_missing",
     "length_long", "length_transv", "elongation_long", "elongation_transv"]]

pd.set_option("display.max_columns", None)
pd.set_option("display.max_rows", None)
pd.set_option("display.width", None)
print(data_out.head(500))
#print(data_out)

# Discharge filter shared by all the figures: hover a point to see its
# discharge, click a point or line to add it to the filter (click again to
# take it out), or type ids (42 / 42, 57 / 40-60) and press Enter. Click a
# legend entry, or type n5 (n4-6), for every discharge with that many cyclists.
# Discharges outside the filter are dimmed; the axes stay fixed.
info = all_discharges.set_index("discharge_id")
data_out_n = data_out.groupby("discharge_id")["n_cyclists"].first()
filt = DischargeFilter(data_out_n.index, data_out_n)
release = info["release_time"]


def describe(discharge_id, values=None, kind=""):
    d = info.loc[discharge_id]
    text = (f"discharge {discharge_id} · crossing {d['crossing_id']} · area {d['area']}\n"
            f"{data_out_n[discharge_id]} cyclists · part {d['part']}")
    if values is not None:
        long, transv = values.loc[discharge_id, ["length_long", "length_transv"]]
        text += f"\n{kind} length: long {long:.2f} m, transv {transv:.2f} m"
    return text


def one_line(discharge_id):
    return describe(discharge_id).replace("\n", " · ")


# tab10 without its grey, which would look like a dimmed point
SCATTER_COLORS = [c for i, c in enumerate(plt.get_cmap("tab10").colors) if i != 7]
SIZES = sorted(data_out_n.unique())
scatter_color = {n: SCATTER_COLORS[i % len(SCATTER_COLORS)] for i, n in enumerate(SIZES)}


def cyclist_legend(where, marker="o", **kw):
    """Clickable '# cyclists' legend on an axes or a figure (one entry per group size)."""
    if marker == "o":
        handles = [plt.Line2D([], [], ls="", marker="o", color=scatter_color[n], label=f"{n}")
                   for n in SIZES]
    else:
        handles = [plt.Line2D([], [], color=scatter_color[n], label=f"{n}") for n in SIZES]
    filt.add_legend(where.legend(handles=handles, title="# cyclists", **kw))


# ---------------- data per figure

#Average and maximum group length per discharge [length_transv(length_long) grouped by #cyclists]
def summary(how):
    return (data_out.groupby("discharge_id")
            .agg({"length_long": how, "length_transv": how, "n_cyclists": "first"}))


avg_length = summary("mean")
maximum_length = summary("max")

# Queue members who reach the end line, with the time they get there
members = (all_discharge_passes[all_discharge_passes["discharge_id"].isin(data_out_n.index)]
           .groupby(["discharge_id", "track_id"])
           .agg(queue_position=("queue_position", "first"), end_time=("time", "max"))
           .reset_index())
# Time axis of the figures over time: up to when 99 % of the members have reached the end
# line. A few members wait through several cycles and cross minutes later (e.g. track
# 7201 in discharges 147, 150, 152); pan or zoom out with the toolbar to see them.
T_VIEW = np.ceil(np.percentile(members["end_time"] - members["discharge_id"].map(release), 99)) + 2

length_series = [(did, None, g["time"] - release[did], g)
                     for did, g in data_out.groupby("discharge_id")]

#Acceleration over time per queue member [accel(t), accel_long(t), release -> end line]
# From the bicycle file (velocity and acceleration derived from the positions over
# complete tracks, its.kinematics, 12.5 Hz), not from the line passes: the whole time
# series, not one value per line. The tracks are cut to release -> end line only after.
# Only the main window and the by-size graph use them, so they are only loaded then.
accel_series = []
if {"main", "by-size"} & set(args.graphs):
    traj = load_parts(range(1, N_PARTS + 1), categories=[BICYCLE],
                      columns=["timestamp", "category", "track_id", *KINEMATIC_SOURCE_COLUMNS])
    traj = traj[traj["track_id"].isin(members["track_id"])]
    traj = add_kinematics(traj)[["track_id", "timestamp", "speed", "accel", "accel_long"]]
    traj_of = dict(tuple(traj.groupby("track_id")))
    for m in members.itertuples():
        t0 = release[m.discharge_id]
        r = traj_of[m.track_id]
        r = r[(r["timestamp"] >= t0) & (r["timestamp"] <= m.end_time)]
        accel_series.append((m.discharge_id, (m.track_id, m.queue_position),
                             r["timestamp"] - t0, r))


def member_label(did, extra):
    track, pos = extra
    return f"{one_line(did)} · track {track} (queue position {pos})"


# ---------------- drawing one panel

def draw_scatter(ax, values, kind):
    """One group-length summary per discharge, coloured by # cyclists."""
    for n, g in values.groupby("n_cyclists"):
        coll = ax.scatter(g["length_long"], g["length_transv"], color=scatter_color[n])
        filt.add_scatter(coll, g.index, lambda did: describe(did, values, kind))
    ax.set_xlabel(f"{kind} longitudinal length (m)")
    ax.set_ylabel(f"{kind} transversal length (m)")
    ax.set_title(f"{kind} group length", fontsize=10)


def draw_lines(ax, column, series, ylabel, label_of, alpha=0.6, ref=None):
    """One line per item of `series` ((discharge_id, extra, t, DataFrame) tuples)."""
    for discharge_id, extra, t, values in series:
        line, = ax.plot(t, values[column], color=scatter_color[data_out_n[discharge_id]],
                        alpha=alpha, lw=1)
        filt.add_line(line, discharge_id, label_of(discharge_id, extra))
    if ref is not None:
        ax.axhline(ref, color="k", lw=0.8, ls="--" if ref else "-")
    ax.set_ylabel(ylabel, fontsize=9)
    ax.grid(alpha=0.3)
    ax.set_xlim(-0.5, T_VIEW)


group = lambda did, _: one_line(did)
# Group shape over time, one line per discharge: column, series, y label, hover label,
# alpha, reference line
GROUP_PANELS = [
    ("length_long", length_series, "Longitudinal\nlength (m)", group, 0.6, None),
    ("length_transv", length_series, "Transversal\nlength (m)", group, 0.6, None),
    # elongation = length / length at the release; 1 = as long (wide) as at the release
    ("elongation_long", length_series, "Longitudinal\nelongation", group, 0.6, 1),
    ("elongation_transv", length_series, "Transversal\nelongation", group, 0.6, 1),
]
# Kinematics over time, one line per queue member
MEMBER_PANELS = [
    ("speed", accel_series, "Speed (m/s)", member_label, 0.4, None),
    ("accel", accel_series, "Acceleration\n|a| (m/s²)", member_label, 0.4, None),
    ("accel_long", accel_series, "Longitudinal accel. (m/s²)\n+ speeding up, − braking",
     member_label, 0.4, 0),
]
TIME_LABEL = "Time since release (s)"


def draw_column(fig, spec, panels, sharex=None):
    """A stack of panels over time sharing one time axis; returns the first axes."""
    for i, (col, series, ylabel, label_of, alpha, ref) in enumerate(panels):
        ax = fig.add_subplot(spec[i], sharex=sharex)
        sharex = sharex or ax
        draw_lines(ax, col, series, ylabel, label_of, alpha, ref)
        if i < len(panels) - 1:
            ax.tick_params(labelbottom=False)
    ax.set_xlabel(TIME_LABEL)
    return sharex


# ---------------- figures

def dashboard():
    """
    Left: the length scatters. Middle: the group's length and elongation over
    time. Right: speed and acceleration of the members over time. All panels
    over time share one time axis.
    """
    fig = plt.figure("Group length, elongation and kinematics", figsize=(19, 10))
    outer = fig.add_gridspec(1, 3, width_ratios=[1, 1.15, 1.15], left=0.045, right=0.935,
                             top=0.96, bottom=0.17, wspace=0.28)
    left = outer[0].subgridspec(2, 1, hspace=0.3)
    draw_scatter(fig.add_subplot(left[0]), avg_length, "Average")
    draw_scatter(fig.add_subplot(left[1]), maximum_length, "Max")

    first = draw_column(fig, outer[1].subgridspec(len(GROUP_PANELS), 1, hspace=0.12),
                        GROUP_PANELS)
    draw_column(fig, outer[2].subgridspec(len(MEMBER_PANELS), 1, hspace=0.12),
                MEMBER_PANELS, sharex=first)

    cyclist_legend(fig, loc="center right", fontsize=8)
    filt.add_controls(fig)


def separate_figures():
    """The same panels, one figure each (e.g. to save them one by one)."""
    for name, values, kind in [("Average group length", avg_length, "Average"),
                               ("Maximum group length", maximum_length, "Max")]:
        fig, ax = plt.subplots(num=name)
        fig.subplots_adjust(bottom=0.2)
        draw_scatter(ax, values, kind)
        cyclist_legend(ax)
        filt.add_controls(fig)

    groups = [("Group length over time", GROUP_PANELS[:2]),
              ("Elongation over time", GROUP_PANELS[2:]),
              ("Speed over time", MEMBER_PANELS[:1]),
              ("Acceleration over time", MEMBER_PANELS[1:2]),
              ("Longitudinal acceleration over time", MEMBER_PANELS[2:])]
    for name, panels in groups:
        fig, axes = plt.subplots(len(panels), 1, sharex=True, num=name, squeeze=False,
                                 figsize=(10, 4 + 2.5 * len(panels)))
        fig.subplots_adjust(bottom=0.17, hspace=0.15)
        for ax, (col, series, ylabel, label_of, alpha, ref) in zip(axes[:, 0], panels):
            draw_lines(ax, col, series, ylabel, label_of, alpha, ref)
        axes[-1, 0].set_xlabel(TIME_LABEL)
        cyclist_legend(axes[0, 0], marker="-", fontsize=8, loc="upper right")
        filt.add_controls(fig)


def length_3d():
    """Group size over time [length_long, length_transv against time since start]."""
    fig = plt.figure("Length over time", figsize=(10, 7))
    ax = fig.add_subplot(111, projection="3d")
    fig.subplots_adjust(bottom=0.15)

    cmap = plt.get_cmap("viridis", len(SIZES))
    color_of = {n: cmap(i) for i, n in enumerate(SIZES)}
    for discharge_id, group in data_out.groupby("discharge_id"):
        n = group["n_cyclists"].iloc[0]
        line, = ax.plot(
            group["length_long"],
            group["length_transv"],
            group["time"] - group["time"].min(),  # time since start, so discharges line up
            color=color_of[n],
            alpha=0.7
        )
        filt.add_line(line, discharge_id, one_line(discharge_id))

    for n in SIZES:  # one legend entry per group size
        ax.plot([], [], [], color=color_of[n], label=f"{n}")
    filt.add_legend(ax.legend(title="# cyclists"))

    ax.set_xlabel("Length longitudinal (m)")
    ax.set_ylabel("Length transversal (m)")
    ax.set_zlabel("Time since start (s)")
    filt.add_controls(fig, hover=False)   # 3D: click a line instead of hovering


def crossing_summary_by_cyclists():
    """
    Per crossing and number of cyclists: the average and the maximum of
      crossing time       release -> the last member reaches the end line (s)
      longitudinal length the group's spread in the direction of travel (m)
      transversal length  the group's spread along the start line (m)
      speed               of the members, release -> each one's end-line pass (m/s)
      acceleration |a|    same samples (m/s²)
      longitudinal accel. same samples, + speeding up / - braking (m/s²)
    Each discharge first gets its own mean and max (over time for the lengths,
    over all its members' samples for speed and acceleration) and its crossing
    time; "average" is then the mean over the discharges of that crossing and
    size, "max" the largest. Hover a point for the numbers.
    """
    samples = pd.concat([r[["speed", "accel", "accel_long"]].assign(discharge_id=did)
                         for did, _extra, _t, r in accel_series], ignore_index=True)
    kin = samples.groupby("discharge_id").agg(["mean", "max"])
    kin.columns = [f"{stat}_{col}" for col, stat in kin.columns]
    per_discharge = pd.DataFrame({
        "crossing_id": info.loc[data_out_n.index, "crossing_id"],
        "n_cyclists": data_out_n,
        "crossing_time": members.groupby("discharge_id")["end_time"].max()
                         - release.loc[data_out_n.index],
        "mean_long": avg_length["length_long"], "max_long": maximum_length["length_long"],
        "mean_transv": avg_length["length_transv"], "max_transv": maximum_length["length_transv"],
    }).join(kin)
    g = per_discharge.groupby(["crossing_id", "n_cyclists"])
    table = pd.DataFrame({
        "n_discharges": g.size(),
        "avg_crossing_time": g["crossing_time"].mean(), "max_crossing_time": g["crossing_time"].max(),
        "avg_length_long": g["mean_long"].mean(), "max_length_long": g["max_long"].max(),
        "avg_length_transv": g["mean_transv"].mean(), "max_length_transv": g["max_transv"].max(),
        "avg_speed": g["mean_speed"].mean(), "max_speed": g["max_speed"].max(),
        "avg_accel": g["mean_accel"].mean(), "max_accel": g["max_accel"].max(),
        "avg_accel_long": g["mean_accel_long"].mean(), "max_accel_long": g["max_accel_long"].max(),
    }).reset_index()
    print("\nCrossing time, group size, speed and acceleration per crossing and number of cyclists:")
    print(table.round(2).to_string(index=False))

    metrics = [("crossing_time", "Crossing time (s)\nrelease → last at end line"),
               ("length_long", "Longitudinal length (m)"),
               ("length_transv", "Transversal length (m)"),
               ("speed", "Speed (m/s)"),
               ("accel", "Acceleration |a| (m/s²)"),
               ("accel_long", "Longitudinal acceleration (m/s²)\n+ speeding up, − braking")]
    crossings = sorted(table["crossing_id"].unique())
    colors = plt.get_cmap("tab10").colors
    fig, axes = plt.subplots(2, 3, figsize=(16, 9.5),
                             num="Crossing time, group size and kinematics by number of cyclists")
    fig.subplots_adjust(left=0.05, right=0.88, bottom=0.08, top=0.93, wspace=0.28, hspace=0.3)
    artists = {}
    for ax, (metric, ylabel) in zip(axes.flat, metrics):
        for k, cid in enumerate(crossings):
            t = table[table["crossing_id"] == cid]
            for stat, style in (("avg", dict(ls="-", marker="o")), ("max", dict(ls="--", marker="^"))):
                line, = ax.plot(t["n_cyclists"], t[f"{stat}_{metric}"], color=colors[k % 10],
                                **style)
                artists[line] = (cid, stat, metric, t.reset_index(drop=True))
        ax.set_xlabel("Number of cyclists")
        ax.set_ylabel(ylabel)
        ax.set_xticks(SIZES)
        ax.grid(alpha=0.3)
    handles = ([plt.Line2D([], [], color=colors[k % 10], lw=3, label=f"crossing {cid}")
                for k, cid in enumerate(crossings)]
               + [plt.Line2D([], [], color="k", ls="-", marker="o", label="average"),
                  plt.Line2D([], [], color="k", ls="--", marker="^", label="max")])
    legend = fig.legend(handles=handles, loc="center right", fontsize=9,
                        title="click to show / hide")
    fig.suptitle("Crossing time, group size, speed and acceleration by number of cyclists, "
                 "per crossing")

    # Legend as a filter: click a crossing, "average" or "max" to show / hide those
    # lines. A line is shown when both its crossing and its statistic are on.
    shown = {**{("crossing", cid): True for cid in crossings},
             ("stat", "avg"): True, ("stat", "max"): True}
    keys = [("crossing", cid) for cid in crossings] + [("stat", "avg"), ("stat", "max")]
    entries = {}
    for key, handle, text in zip(keys, legend.legend_handles, legend.get_texts()):
        for artist in (handle, text):
            artist.set_picker(5)
            entries[artist] = key

    def _toggle(event):
        key = entries.get(event.artist)
        if key is None:
            return
        shown[key] = not shown[key]
        for line, (cid, stat, _metric, _t) in artists.items():
            line.set_visible(shown[("crossing", cid)] and shown[("stat", stat)])
        for artist, k in entries.items():           # hidden entries are faded
            artist.set_alpha(1.0 if shown[k] else 0.25)
        fig.canvas.draw_idle()

    fig.canvas.mpl_connect("pick_event", _toggle)

    cursor = mplcursors.cursor(list(artists), hover=True)

    @cursor.connect("add")
    def _label(sel):
        cid, stat, metric, t = artists[sel.artist]
        row = t.iloc[int(round(sel.index))]
        unit = {"crossing_time": "s", "speed": "m/s", "accel": "m/s²",
                "accel_long": "m/s²"}.get(metric, "m")
        sel.annotation.set_text(
            f"crossing {cid} · {int(row['n_cyclists'])} cyclists\n"
            f"{stat} {metric.replace('_', ' ')}: {row[f'{stat}_{metric}']:.2f} {unit}\n"
            f"from {int(row['n_discharges'])} discharge(s)")
        sel.annotation.get_bbox_patch().set(fc="white", alpha=0.9)
    fig._keep_cursor = cursor           # keep it alive while the window is open
    return table


if "main" in args.graphs:
    separate_figures() if args.separate else dashboard()
if "3d" in args.graphs:
    length_3d()
if "by-size" in args.graphs:
    crossing_summary_by_cyclists()

#Show all graphs that have been created up until now
plt.show()

# # # # # # TO ADD TO view_discharges.py (per discharge, next to x(t) and headways) # # # # #
# measure for calculating similarity between crossings (does the smaller one fit into the larger one?, similar behaviour?)
# 3 elong_long(t) = length_long(t)/length_long(0)
# 4 elong_transv(t) = length_trans(t)/length_trans(0)
# 5 bounding_polygon_area A(t) grouped by #cyclists

#NOT SURE IF THESE SHOULD BE INCLUDED
# flow q(t)
# density k(t)
