import pandas as pd
import numpy as np
from scipy.interpolate import interp1d

# Loading data
all_discharge_passes=pd.read_csv(r"C:/Users/daans/Documents/KUL_2026_2027/Intelligent Transport Systems/Project/GitHub ITS/ITS/results/queue_events/all_discharge_passes.csv")
all_discharge_queues=pd.read_csv(r"C:/Users/daans/Documents/KUL_2026_2027/Intelligent Transport Systems/Project/GitHub ITS/ITS/results/queue_events/all_discharge_queues.csv")
all_discharges=pd.read_csv(r"C:/Users/daans/Documents/KUL_2026_2027/Intelligent Transport Systems/Project/GitHub ITS/ITS/results/queue_events/all_discharges.csv")
all_event_positions=pd.read_csv(r"C:/Users/daans/Documents/KUL_2026_2027/Intelligent Transport Systems/Project/GitHub ITS/ITS/results/queue_events/all_event_positions.csv")
all_events=pd.read_csv(r"C:/Users/daans/Documents/KUL_2026_2027/Intelligent Transport Systems/Project/GitHub ITS/ITS/results/queue_events/all_events.csv")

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
    xs0 = []
    ys0 = []

    for track in tracks.values():
        if track["tmin"] <= start_time <= track["tmax"]:
            xs0.append(float(track["fx"](start_time)))
            ys0.append(float(track["fy"](start_time)))

    base_length_x = max(xs0) - min(xs0)
    base_length_y = max(ys0) - min(ys0)

    # Enter the time loop
    for t in times:

        xs = []
        ys = []

        for track in tracks.values():

            if track["tmin"] <= t <= track["tmax"]:

                xs.append(float(track["fx"](t)))
                ys.append(float(track["fy"](t)))

        if len(xs) >= 2:
            area = all_discharges[all_discharges["discharge_id"] == discharge_id]["area"].values[0]
            #Areas 2 and 4 are horizontal crossings, 1 and 3 are vertical
            if area == 2 or area == 4:
                length_x = max(xs) - min(xs)
                length_y = max(ys) - min(ys)
                elong_x = np.nan if base_length_x == 0 else length_x / base_length_x
                elong_y = np.nan if base_length_y == 0 else length_y / base_length_y
            else:
                length_x = max(ys) - min(ys)
                length_y = max(xs) - min(xs)
                elong_x = np.nan if base_length_y == 0 else length_x / base_length_y
                elong_y = np.nan if base_length_x == 0 else length_y / base_length_x

            results.append({
                "discharge_id": discharge_id,
                "time": t,
                "base_length_x": base_length_x,
                "base_length_y": base_length_y,
                "length_x": length_x,
                "length_y": length_y,
                "elongation_x": elong_x,
                "elongation_y": elong_y,
                "area": area
            })

elong = pd.DataFrame(results)

print(elong[0:5])


# x(t) (already in visualization)
# headways between successive cyclists (already in visualization)
# q(t)
# k(t)
# elong_longitudinal(t) = L_long(t)/L_long(0)
# elong_transversal(t) = L_trans(t)/L_trans(0)
# bounding_polygon_area A(t) grouped by #cyclists
# avg_elong_trans(avg_elong_long) scatter grouped by #cyclists
# max_elong_trans(max_elong_long) scatter grouped by #cyclists
# 3D plot with z-axis=t, x-axis=L_long and y-axis=L_trans

# measure for calculating similarity between crossings
#       (does the smaller one fit into the larger one?, similar behaviour?)
