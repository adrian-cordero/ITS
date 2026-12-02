import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from scipy.interpolate import interp1d
from scipy.spatial import ConvexHull
from shapely.geometry import Polygon
from mpl_toolkits.mplot3d import Axes3D


# Loading data
all_discharge_passes=pd.read_csv(r"C:/Users/daans/Documents/KUL_2026_2027/Intelligent Transport Systems/Project/GitHub ITS/ITS/results/queue_events/all_discharge_passes.csv")
all_discharge_queues=pd.read_csv(r"C:/Users/daans/Documents/KUL_2026_2027/Intelligent Transport Systems/Project/GitHub ITS/ITS/results/queue_events/all_discharge_queues.csv")
all_discharges=pd.read_csv(r"C:/Users/daans/Documents/KUL_2026_2027/Intelligent Transport Systems/Project/GitHub ITS/ITS/results/queue_events/all_discharges.csv")
all_event_positions=pd.read_csv(r"C:/Users/daans/Documents/KUL_2026_2027/Intelligent Transport Systems/Project/GitHub ITS/ITS/results/queue_events/all_event_positions.csv")
all_events=pd.read_csv(r"C:/Users/daans/Documents/KUL_2026_2027/Intelligent Transport Systems/Project/GitHub ITS/ITS/results/queue_events/all_events.csv")
all_event_xy_at_start_time=pd.read_csv(r"C:/Users/daans/Documents/KUL_2026_2027/Intelligent Transport Systems/Project/GitHub ITS/ITS/results/queue_events/all_event_xy.csv")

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

#Average elongation scatter [avg_elong_transv(avg_elong_long) grouped by #cyclists]
avg_elong = (
    data_out
    .groupby("discharge_id")
    .agg({
        "elongation_long":"mean",
        "elongation_transv":"mean",
        "n_cyclists":"first"
    })
)

plt.figure("Average elongation")

for n, g in avg_elong.groupby("n_cyclists"):

    plt.scatter(
        g["elongation_long"],
        g["elongation_transv"],
        label=f"{n}"
    )

plt.xlabel("Average longitudinal elongation")
plt.ylabel("Average transversal elongation")

plt.legend(title="# cyclists")

#Maximum elongation scatter [max_elong_transv(max_elong_long) grouped by #cyclists]
maximum_elong = (
    data_out
    .groupby("discharge_id")
    .agg({
        "elongation_long":"max",
        "elongation_transv":"max",
        "n_cyclists":"first"
    })
)

plt.figure("Maximum elongation")

for n, g in maximum_elong.groupby("n_cyclists"):

    plt.scatter(
        g["elongation_long"],
        g["elongation_transv"],
        label=f"{n}"
    )

plt.xlabel("Max longitudinal elongation")
plt.ylabel("Max transversal elongation")

plt.legend(title="# cyclists")

#Show all graphs that have been created up until now
plt.show()

# # # # # # ADD THESE TO VISUALIZATION --> animate.py # # # # #
# measure for calculating similarity between crossings (does the smaller one fit into the larger one?, similar behaviour?)
# 1                                x(t) --> (already in visualization animate.py)
# 2 headways between successive cyclists --> (already in visualization animate.py)
# 3 elong_long(t) = length_long(t)/length_long(0)
# 4 elong_transv(t) = length_trans(t)/length_trans(0)
# 5 bounding_polygon_area A(t) grouped by #cyclists
# 6 3D plot with z-axis=t, x-axis=length_long and y-axis=length_transv (maybe better to add to animate.py)
# fig = plt.figure(figsize=(10,7))
#
# ax = fig.add_subplot(
#     111,
#     projection="3d"
# )
#
# for discharge_id, group in elong.groupby("discharge_id"):
#
#     ax.plot(
#         group["length_long"],
#         group["length_transv"],
#         group["time"],
#         alpha=0.7
#     )
#
# ax.set_xlabel("Length longitudinal")
# ax.set_ylabel("Length transversal")
# ax.set_zlabel("Time")

#NOT SURE IF THESE SHOULD BE INCLUDED
# flow q(t)
# density k(t)
