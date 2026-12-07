"""
Project-wide settings: paths, coordinate systems, road-user categories
and which map layers exist.

By default all data is read from the repository's data/ folder. To read
from a folder on your own disk instead (e.g. the maps you edit in
QGIS), copy local_settings.example.py to local_settings.py (git-ignored)
and set the paths there, or set the matching environment variable:

    MAPS_DIR     / ITS_MAPS_DIR      folder with the .gpkg / .osm map files
    PARQUET_DIR  / ITS_PARQUET_DIR   folder with tumdot_muc_part_*.parquet
    BASEMAP      / ITS_BASEMAP       base-map file (e.g. osm_converted.kml)
    CROSSINGS_DIR / ITS_CROSSINGS_DIR  where the crossings are saved (default data/maps)

Environment variables win over local_settings.py. Windows paths
(C:\\...) also work when running under WSL.
"""

import os
from pathlib import Path

# --------------------------------------------------
# PATHS
# --------------------------------------------------

REPO_ROOT = Path(__file__).resolve().parents[2]

try:
    from its import local_settings as _local
except ImportError:
    _local = None


def _as_local_path(value) -> Path:
    """Path(value), turning C:\\... into /mnt/c/... when running under WSL."""
    s = str(value)
    if os.name != "nt" and len(s) > 2 and s[1] == ":" and s[2] in "\\/":
        s = f"/mnt/{s[0].lower()}/{s[3:]}".replace("\\", "/")
    return Path(s)


def _setting(name, default) -> Path:
    value = os.environ.get(f"ITS_{name}") or getattr(_local, name, None) or default
    return _as_local_path(value)


DATA_DIR = _setting("DATA_DIR", REPO_ROOT / "data")
PARQUET_DIR = _setting("PARQUET_DIR", DATA_DIR / "parquet")
MAPS_DIR = _setting("MAPS_DIR", DATA_DIR / "maps")
# The crossings (define_crossings.py) are always saved and read here, in the
# repo, so teammates get them with git. The layer they were picked on is
# copied here too, since picks refer to its polygons by their id field.
CROSSINGS_DIR = _setting("CROSSINGS_DIR", REPO_ROOT / "data" / "maps")
RESULTS_DIR = REPO_ROOT / "results"
OCCUPANCY_RESULTS_DIR = RESULTS_DIR / "occupancy"         # detect_occupancy.py
QUEUE_EVENTS_RESULTS_DIR = RESULTS_DIR / "queue_events"   # detect_queue_events.py

N_PARTS = 22   # tumdot_muc_part_1 ... tumdot_muc_part_22

# All parts' bicycles in one file, sorted by time, with a `part` column
# (built by code/scripts/build_combined.py). load_part() reads cyclists
# from here when it exists; everything else still comes from the parts.
BICYCLE_FILE = PARQUET_DIR / "tumdot_muc_bicycles.parquet"

# Columns kept in BICYCLE_FILE. Add one here and rerun build_combined.py
# --overwrite when the analysis needs it (e.g. dimension_x).
BICYCLE_COLUMNS = ("timestamp", "category", "track_id",
                   "translation_x", "translation_y", "velocity_x", "velocity_y",
                   "acceleration_x", "acceleration_y")

# Velocity and acceleration are derived from the positions (its/kinematics.py),
# not taken from the dataset: velocity_x/y and acceleration_x/y in BICYCLE_FILE
# hold the derived values, and the loaders derive them the same way when they
# read the part files. KINEMATICS_WINDOW is the time (s) the smoothed
# derivatives are fitted over (2 s = 25 samples at 12.5 Hz): longer is
# smoother but blurs quick changes. After changing it, rebuild BICYCLE_FILE
# (build_combined.py --overwrite) and re-run the detection.
KINEMATICS_WINDOW = 2.0

# Position glitches (its/kinematics.py clean_positions). A step between two
# samples faster than MAX_STEP_SPEED (m/s; 12 m/s = 43 km/h, above 99.9 % of
# the cyclists' steps) is a tracking jump. If the track comes back within
# GLITCH_MAX_DURATION (s), the samples in between are replaced by a straight
# line; a jump that doesn't come back splits the track for the derivatives.
# BICYCLE_FILE stores the cleaned translation_x/y, and the loaders clean the
# part files the same way. After changing either, rebuild BICYCLE_FILE.
MAX_STEP_SPEED = 12.0
GLITCH_MAX_DURATION = 1.0

# Columns add_kinematics() needs, and the ones it adds (in the analysis outputs).
KINEMATIC_SOURCE_COLUMNS = ("velocity_x", "velocity_y", "acceleration_x", "acceleration_y")
KINEMATIC_COLUMNS = ("speed", "accel", "accel_long")
# Below this speed (m/s) the direction of travel is unclear: accel_long is left empty.
ACCEL_LONG_MIN_SPEED = 0.1

# --------------------------------------------------
# COORDINATES
# --------------------------------------------------

# Trajectories are stored as local offsets in UTM zone 32N.
TRAJECTORY_CRS = 32632
UTM_OFFSET_X = 692009.0
UTM_OFFSET_Y = 5338095.0

# Everything is drawn in Web Mercator. Its "metres" are ~1.5x too long
# here, so widths, distances and areas are computed in METRIC_CRS (UTM).
PLOT_CRS = 3857
METRIC_CRS = TRAJECTORY_CRS

# --------------------------------------------------
# ROAD-USER CATEGORIES
# --------------------------------------------------

CAR, PEDESTRIAN, BICYCLE, TRAILER, MOTORCYCLE, TRUCK, BUS, SCOOTER, STREETCAR = range(1, 10)

CATEGORY_NAMES = {
    CAR: "Car",
    PEDESTRIAN: "Pedestrian",
    BICYCLE: "Bicycle",
    TRAILER: "Trailer",
    MOTORCYCLE: "Motorcycle",
    TRUCK: "Truck",
    BUS: "Bus",
    SCOOTER: "Scooter",
    STREETCAR: "Streetcar",
}

# --------------------------------------------------
# BASE MAP
# --------------------------------------------------

BASEMAP_FILE = _setting("BASEMAP", MAPS_DIR / "Rheinstrasse_osm.osm")

# Layers read from the base-map file ("points" is never drawn).
BASEMAP_LAYERS = ("lines", "multilinestrings", "multipolygons", "other_relations")

# Only these `type`s are kept from other_relations; the rest (destination
# signs, turn restrictions, ...) showed up as pink dots.
BASEMAP_RELATION_TYPES = ("street",)

# --------------------------------------------------
# PROJECT LAYERS (drawn in QGIS, see data/maps/zone_delimitations.qgz)
# --------------------------------------------------

# name -> where to find the layer
#   file        file name inside MAPS_DIR
#   layer       layer name inside that file
#   assume_crs  (optional) the CRS the coordinates are really in, when
#               the file's own CRS label is wrong
#   where       (optional) pandas query string to keep only some rows
#   tag         (optional) substring that must appear in `other_tags`
#               (OSM layers), e.g. '"bicycle"=>"designated"'
#   id_field    (optional) attribute that numbers the polygons 0..n-1. The
#               rows are sorted by it, so polygon k is the one with id k,
#               whatever the order in the file. Without it, polygon k is
#               row k of the file.
PROJECT_LAYERS = {
    "waiting_areas":  {"file": "new_waiting_areas.gpkg", "layer": "waiting_areas",
                       "id_field": "id"},
    "merge_areas":    {"file": "merge_areas.gpkg", "layer": "merge_areas"},
    # system.gpkg is labelled EPSG:3857 but its coordinates are lon/lat
    "system":         {"file": "system.gpkg", "layer": "system", "assume_crs": 4326},
    "system_objects": {"file": "system_streets.gpkg", "layer": "system_objects"},
    "cycleways":      {"file": "Rheinstrasse_osm.osm", "layer": "lines",
                       "where": "highway == 'cycleway'"},
}

# Layers drawn when a script is not told otherwise.
DEFAULT_PROJECT_LAYERS = ("waiting_areas",)

# --------------------------------------------------
# CROSSING AREAS (see its/crossings.py and code/scripts/define_crossings.py)
# --------------------------------------------------

# Layer whose polygons get a start and end edge.
CROSSING_LAYER = "waiting_areas"

# W: length of the start edge, the end edge and every line in between,
# in metres. Change it and run `define_crossings.py --rebuild`; no re-picking.
CROSSING_WIDTH = 8.0

# N: number of lines drawn between the start and end edge (default for
# animate.py --lines). They split the length L into N + 1 equal parts.
CROSSING_LINES = 4

# animate.py frames the map on the waiting areas used by a crossing (and
# the crossing bands), plus this many metres on every side. --margin
# changes it, --full shows all trajectories instead.
ANIMATE_MARGIN = 10.0

# Picked edges, stored in CROSSINGS_DIR.
EDGE_PICKS_FILE = "edge_picks.csv"

# The crossings built from the picks (define_crossings.py), in CROSSINGS_DIR: a
# GeoPackage with layers CROSSING_AREAS_LAYER (the bands) and
# CROSSING_EDGES_LAYER (their start and end lines).
CROSSING_AREAS_FILE = "crossing_areas.gpkg"
CROSSING_AREAS_LAYER = "crossing_areas"
CROSSING_EDGES_LAYER = "crossing_edges"

# Backups of EDGE_PICKS_FILE (define_crossings.py clear / --reset), git-ignored.
EDGE_PICKS_BACKUP_DIR = CROSSINGS_DIR / "edge_picks_backups"

# --------------------------------------------------
# EVENT DETECTION (see code/scripts/plot_occupancy.py, detect_queue_events.py)
# --------------------------------------------------
# Command-line options of the scripts override these for one run.

# Waiting areas ticked when the occupancy plot opens.
DEFAULT_OCCUPANCY_AREAS = (4, 5, 6, 7)

# Event types detect_queue_events.py detects: "start" (a start line crossed
# forward), "stop" (a cyclist stopping in the start waiting area) and/or
# "discharge" (a stopped queue released over the crossing's lines; needs
# start and stop, which are then detected too).
SNAPSHOT_EVENT_TYPES = ("start", "stop", "discharge")

# A cyclist has stopped when its speed stays below STOP_SPEED (m/s) for at
# least STOP_DURATION (s). With EVERY_STOP = False only its first stop per
# waiting area is an event.
STOP_SPEED = 0.5
STOP_DURATION = 0.5
EVERY_STOP = False

# "Near": not inside the waiting area, but within this many metres of its edge.
NEAR_DISTANCE = 5.0

# Discharge: a start event is matched to its reference stop, the latest stop
# event of the same crossing at or before it and at most DISCHARGE_MAX_LAG s
# earlier. The queue is the cyclists inside the area with speed below
# STOP_SPEED in that stop's snapshot. One discharge per reference stop.
DISCHARGE_MAX_LAG = 120.0

# A queue member who crosses the start line more than this many seconds
# after the release (the trigger's start-line crossing) is not part of that
# discharge: it is removed from the queue, its passes and the counts, and
# the others' queue positions are renumbered. Such a cyclist usually waited
# through another cycle.
DISCHARGE_MAX_START_DELAY = 30.0

# view_discharges.py only shows discharges with at least this many cyclists
# in the queue (n_queue); 1 shows them all. --min-bikes and the viewer's
# "min bikes" box change it; the CSVs always keep every discharge.
DISCHARGE_MIN_BIKES = 2

# Metres around the waiting area shown on the intersection view of the photos.
SNAPSHOT_CONTEXT = 40.0
