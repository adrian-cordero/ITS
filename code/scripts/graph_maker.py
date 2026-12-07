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
    by-size   crossing time and group size by number of cyclists, per crossing
Only main needs the speed and acceleration from the bicycle file, so the
others start faster on their own.

The main window has three columns:
    left    average and maximum group length scatters (m)
    middle  over time since the release: the group's longitudinal and
            transversal length (m) and elongation (length / length at
            the release), one line per discharge
    right   over time since the release: speed, |a| and longitudinal
            acceleration of every queue member
The 3D length-over-time figure has its own window. All are linked to one
discharge filter (its.viz.discharge_filter).

A last window, "Crossing time and group size by number of cyclists", has
per crossing and number of cyclists the average and the maximum crossing
time (release -> last member at the end line) and group length
(longitudinal, transversal); the table is printed too. Click its legend
entries (a crossing, average or max) to show or hide those lines.
"""

import argparse

import _bootstrap  # noqa: F401
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import mplcursors
from scipy.interpolate import interp1d
from scipy.spatial import ConvexHull
from shapely.geometry import Polygon
from mpl_toolkits.mplot3d import Axes3D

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
all_events=pd.read_csv(QUEUE_EVENTS_RESULTS_DIR / "all_events.csv")
all_event_xy_at_start_time=pd.read_csv(QUEUE_EVENTS_RESULTS_DIR / "all_event_xy.csv")

# Get start and end times of each discharge with at least 2 cyclists
valid_discharges = all_discharges.loc[
    all_discharges["n_reached_start"] >= 2,
    "discharge_id"
]

discharge_times = (
    all_discharge_passes[
        all_discharge_passes["discharge_id"].isin(valid_discharges)
    ]
    .groupby("discharge_id")
    .agg(
        start_time=("time", "min"),
        end_time=("time", "max")
    )
)

# Calculate elongation factors (interpolation of measurements)
results = []

for discharge_id in valid_discharges.values:

    discharge = all_discharge_passes[all_discharge_passes["discharge_id"] == discharge_id]
    n_cyclists = discharge["track_id"].nunique()

    start_time = discharge["time"].min()
    end_time = discharge["time"].max()

    times = np.arange(start_time, end_time + 0.1, 0.1)

    tracks = {}

    for track_id, track in discharge.groupby("track_id"):

        track = track.sort_values("time")

        tracks[track_id] = {
            "tmin": track["time"].min(),
            "tmax": track["time"].max(),
            "fx": interp1d(
                track["time"],
                track["x"],
                bounds_error=False,
                fill_value=np.nan
            ),
            "fy": interp1d(
                track["time"],
                track["y"],
                bounds_error=False,
                fill_value=np.nan
            )
        }
    # Calculating base lengths
    # Get locations of all cyclists participating in the discharge event at time "start_time"
    #Select the trigger event
    trigger_event = all_discharges.loc[
        all_discharges["discharge_id"] == discharge_id,
        "trigger_event_id"
    ].iloc[0]
    #Select the event in all_event_xy.csv
    event = all_event_xy_at_start_time[
        all_event_xy_at_start_time["event_id"] == trigger_event
        ]
    x_locations = event["x"].tolist()
    y_locations = event["y"].tolist()
    base_length_x = max(x_locations) - min(x_locations)
    base_length_y = max(y_locations) - min(y_locations)

    # Enter the time loop
    for t in times:

        xs = []
        ys = []
        area = all_discharges[all_discharges["discharge_id"] == discharge_id]["area"].values[0]
        for track in tracks.values():

            if track["tmin"] <= t <= track["tmax"]:

                xs.append(float(track["fx"](t)))
                ys.append(float(track["fy"](t)))

        if len(xs) >= 2:
            #x, y are in the start-line frame for every crossing: x across the start line
            #(longitudinal, direction of travel), y along it (transversal)
            length_x = max(xs) - min(xs)
            length_y = max(ys) - min(ys)
            elong_x = np.nan if base_length_x == 0 else length_x / base_length_x
            elong_y = np.nan if base_length_y == 0 else length_y / base_length_y
            if len(xs) >= 3:
                points = np.column_stack([xs, ys])
                #print(points)
                hull = ConvexHull(points, qhull_options="QJ")
                polygon = Polygon(points)
                convex_hull_area = hull.volume
                polygon_area = polygon.area

            else:
                convex_hull_area = np.nan
                polygon_area = np.nan


            results.append({
                "discharge_id": discharge_id,
                "n_cyclists": n_cyclists,
                "time": t,
                "area": area,
                "convex_hull_area": convex_hull_area,
                "polygon_area": polygon_area,
                "base_length_long": base_length_x,
                "base_length_transv": base_length_y,
                "length_long": length_x,
                "length_transv": length_y,
                "elongation_long": elong_x,
                "elongation_transv": elong_y
            })

data_out = pd.DataFrame(results)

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
# From the bicycle file (the dataset's velocity and acceleration, 12.5 Hz), not from
# the line passes: the whole time series, not one value per line.
# Only the main window uses them, so they are only loaded when it is made.
accel_series = []
if "main" in args.graphs:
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


def crossing_time_and_group_size_by_cyclists():
    """
    Per crossing and number of cyclists: the average and the maximum of
      crossing time       release -> the last member reaches the end line (s)
      longitudinal length the group's spread in the direction of travel (m)
      transversal length  the group's spread along the start line (m)
    Each discharge first gets its own mean and max over time (lengths) and its
    crossing time; "average" is then the mean over the discharges of that
    crossing and size, "max" the largest. Hover a point for the numbers.
    """
    per_discharge = pd.DataFrame({
        "crossing_id": info.loc[data_out_n.index, "crossing_id"],
        "n_cyclists": data_out_n,
        "crossing_time": members.groupby("discharge_id")["end_time"].max()
                         - release.loc[data_out_n.index],
        "mean_long": avg_length["length_long"], "max_long": maximum_length["length_long"],
        "mean_transv": avg_length["length_transv"], "max_transv": maximum_length["length_transv"],
    })
    g = per_discharge.groupby(["crossing_id", "n_cyclists"])
    table = pd.DataFrame({
        "n_discharges": g.size(),
        "avg_crossing_time": g["crossing_time"].mean(), "max_crossing_time": g["crossing_time"].max(),
        "avg_length_long": g["mean_long"].mean(), "max_length_long": g["max_long"].max(),
        "avg_length_transv": g["mean_transv"].mean(), "max_length_transv": g["max_transv"].max(),
    }).reset_index()
    print("\nCrossing time and group size per crossing and number of cyclists:")
    print(table.round(2).to_string(index=False))

    metrics = [("crossing_time", "Crossing time (s)\nrelease → last at end line"),
               ("length_long", "Longitudinal length (m)"),
               ("length_transv", "Transversal length (m)")]
    crossings = sorted(table["crossing_id"].unique())
    colors = plt.get_cmap("tab10").colors
    fig, axes = plt.subplots(1, len(metrics), figsize=(16, 5.5),
                             num="Crossing time and group size by number of cyclists")
    fig.subplots_adjust(left=0.05, right=0.88, bottom=0.13, top=0.9, wspace=0.28)
    artists = {}
    for ax, (metric, ylabel) in zip(axes, metrics):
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
    fig.suptitle("Crossing time and group size by number of cyclists, per crossing")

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
        unit = "s" if metric == "crossing_time" else "m"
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
    crossing_time_and_group_size_by_cyclists()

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
