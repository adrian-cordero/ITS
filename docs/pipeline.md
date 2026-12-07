# Pipeline: how to run it, and what each step assumes

This page goes through the pipeline from the raw CSV files to the discharge
analysis. For each step it says what you run, what it does, what it writes,
and **what it assumes**. Those assumptions decide what the results mean, so
check them before you read the numbers.

The definitions of the events are in [events.md](events.md). The settings
are in [`code/its/config.py`](../code/its/config.py). Every command below
runs from the repo root, inside the virtual environment (see *Setup* in the
[README](../README.md)).

---

## 0. Running the whole pipeline

```bash
source .venv/bin/activate                     # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt               # once

# 1. Data
python code/scripts/csv_to_parquet.py "path/to/Trajectory Data"   # only if the part files are missing
python code/scripts/build_combined.py         # once after cloning (not in the repo); --overwrite to rebuild

# 2. Crossings (only if data/maps/crossing_areas.gpkg is missing or the crossings change)
python code/scripts/define_crossings.py       # interactive; or --rebuild --width W

# 3. Detection
python code/scripts/detect_occupancy.py       # results/occupancy/all_*.csv
python code/scripts/detect_queue_events.py    # results/queue_events/all_*.csv

# 4. Inspection and analysis
python code/scripts/plot_occupancy.py
python code/scripts/view_discharges.py
python code/scripts/graph_maker.py
```

The repo holds the part files and the crossings. The bicycle file is not in
the repo (it's over GitHub's 100 MB limit): build it once after cloning,
then a normal run only needs steps 3 and 4. Every detection script runs on all 22
parts by default. Use `--part 16` or `--part 14-18` for one part or a range,
and give the viewers the same `--part`.

| Step | Script | Reads | Writes |
|---|---|---|---|
| 1 | `csv_to_parquet.py` | original CSVs | `data/parquet/tumdot_muc_part_*.parquet` |
| 2 | `build_combined.py` | part files | `data/parquet/tumdot_muc_bicycles.parquet` |
| 3 | `define_crossings.py` | waiting areas layer | `data/maps/crossing_areas.gpkg`, `edge_picks.csv` |
| 4 | `detect_occupancy.py` | trajectories, waiting areas, crossings | `results/occupancy/` |
| 5–7 | `detect_queue_events.py` | trajectories, waiting areas, crossings | `results/queue_events/` |
| 8 | `plot_occupancy.py`, `view_discharges.py`, `animate.py` | results + trajectories | windows only |
| 9 | `graph_maker.py` | `results/queue_events/all_*.csv` (queue discharges only) | elongation table (printed) |

---

## Global assumptions (apply to every step)

- **One continuous recording.** The 22 parts are consecutive 600 s slices
  (from −313 s to 12 881 s). Track IDs carry on across parts, so loading
  several parts gives one timeline and a track that crosses a part boundary
  stays one track. `--part` takes only one part or a range of consecutive
  parts, never a list with gaps.
- **Cyclists only.** The default is category 3 (bicycle). Scooters (8),
  pedestrians and other road users are left out of all event detection.
  They don't count in a queue and they can't block one.
- **A road user is a point.** All geometry uses the centre point
  (`translation_x/y`). The bounding box (`dimension_*`) is never used, so a
  bike is "inside" an area or "over" a line only when its centre is.
- **The tracker's positions are correct, apart from short glitches, which
  are repaired.** A step between two samples faster than `MAX_STEP_SPEED`
  (12 m/s) is a tracking jump, for example the tracker briefly putting the
  id on another object 13 m away. If the track comes back within
  `GLITCH_MAX_DURATION` (1 s) to a position reachable at that speed, the
  samples in between are replaced by a straight line between the good
  positions (1776 glitches, 3582 of 3.2 M cyclist samples). A jump that
  doesn't come back (115) is kept, and the derivatives don't cross it. The
  bicycle file stores these cleaned `translation_x/y`, and the loaders clean
  the part files the same way, so detection (areas, line passes) and speed
  use the same positions.
- **Velocity and acceleration come from the cleaned positions.** The
  dataset's own `velocity_*` and `acceleration_*` columns are not used. `its/kinematics.py` derives velocity and acceleration as the
  first and second time derivatives of `translation_x/y`, per track, with a
  Savitzky–Golay filter (a quadratic fitted over `KINEMATICS_WINDOW` = 2 s,
  25 samples). The bicycle file stores these derived values under the same
  column names, and the loaders derive them the same way when they read the
  part files, so every step uses the same numbers. Speed is
  `hypot(velocity_x, velocity_y)`, `accel = hypot(acceleration_x,
  acceleration_y)`, and `accel_long` is the acceleration along the velocity
  (+ speeding up, − braking; empty below `ACCEL_LONG_MIN_SPEED` = 0.1 m/s,
  where the direction of travel is unclear). The derived speed matches the
  dataset's closely (median difference 0.04 m/s). Acceleration is the
  noisier one: at 1 s the median |a| was 0.38 m/s² and 0.7 % of samples were
  above 5 m/s²; at 2 s it is 0.21 m/s² (99.9 % below 3.9, 0.04 % above
  5 m/s²; the dataset's own, much smoother values had a median of 0.08). The
  2 s window blurs changes quicker than about a second, e.g. the first jerk
  of a start. Values near the ends of a track are less certain, and derivatives
  must be taken over complete tracks, before cutting them. Interpolated rows
  (`interpolated = 1`, about 6 % of the rows) are used like measured ones.
  The bicycle file doesn't even keep that column.
- **Fixed sampling.** Every track is sampled every 0.08 s (12.5 Hz), all
  tracks on the same timestamps, with no gaps (checked on part 16). Snapshots
  look up an exact timestamp, and stop runs treat consecutive rows as
  consecutive in time.
- **Metres in UTM, never in Web Mercator.** Positions are UTM 32N plus the
  fixed offset (692009.0, 5338095.0). Every distance, speed, width and area
  is computed in UTM. Web Mercator (EPSG:3857) is only used for drawing,
  because there lengths come out about 1.5× too large and areas about 2.2×.
- **The map layers match the trajectories.** The waiting areas
  (`new_waiting_areas.gpkg`) were drawn in QGIS on top of the base map, and
  are assumed to line up with the tracker's coordinates. `system.gpkg` says
  EPSG:3857 but holds lon/lat, so it is read as EPSG:4326.
- **Polygons are known by their `id` field.** Waiting area *k* is the
  polygon whose `id` is *k* (`id_field` in `PROJECT_LAYERS`), whatever its
  row in the file. The ids must be exactly 0…n−1, or every script stops
  with an error. Reordering features in QGIS is safe; changing an `id`
  changes which crossing starts where.

---

## 1. Convert the data (`csv_to_parquet.py`)

**Does:** reads every `*.csv` in the folder in chunks of 100 000 rows and
writes one Parquet file per CSV, with the same columns.

**Assumes:**
- The CSV file names are `tumdot_muc_part_<n>.csv`, because the loaders
  look for `tumdot_muc_part_<n>.parquet`.
- Every chunk of a file has the same column types. The Parquet schema is
  taken from the first chunk, and a later chunk with another type fails.
- Nothing is cleaned or filtered: the Parquet files are the original data.

## 2. Build the bicycle file (`build_combined.py`)

**Does:** puts the cyclists of all 22 parts in one file, sorted by time, with
a `part` column and only the columns in `BICYCLE_COLUMNS`. The loaders read
cyclist-only requests from this file and everything else from the part files.

**Assumes:**
- The analysis needs only `timestamp, category, track_id, translation_x/y,
  velocity_x/y, acceleration_x/y` (the last four derived from the positions,
  see above). If a step needs another column, add it to
  `BICYCLE_COLUMNS` and rebuild, or the loader falls back to the part files.
- The file is up to date with the part files. Nothing checks this: if the
  part files change, rebuild with `--overwrite`. The loaders do check that
  its velocity / acceleration were derived with the current
  `KINEMATICS_WINDOW` and its positions cleaned with the current
  `MAX_STEP_SPEED` / `GLITCH_MAX_DURATION`, and stop with a message if not.

## 3. Define the crossings (`define_crossings.py`)

**Does:** you pick a start edge on one waiting area and an end edge on
another. The script builds a band of constant width **W** between them, and
saves the bands and their start and end lines in
`data/maps/crossing_areas.gpkg`. The lines in between (**N** per crossing)
are made later, when they are needed.

Current crossings (from `edge_picks.csv`):

| Crossing | Start area → end area | W (m) | N |
|---|---|---|---|
| #0 | 0 → 1 | 20 | 6 |
| #1 | 1 → 2 | 12 | default (4) |
| #2 | 2 → 3 | 20 | 6 |
| #3 | 3 → 0 | 10 | default (4) |

**Assumes:**
- **The start line is where a queue is released.** The start edge of the
  waiting area stands for the stop line of the cyclist approach, and its
  forward direction (towards the end edge) is the direction of travel.
- **The crossing is a straight band of constant width.** Both edges are
  resized to length W around their midpoints, and the end edge is turned
  parallel to the start edge. A crossing that really curves or narrows is
  approximated by a parallelogram. The column `angle_fixed` says how far the
  end edge was turned.
- **W is wide enough.** A line pass only counts within the line's length W.
  A cyclist who goes over the stop line outside the band is not seen, and has
  no start event and no discharge passes.
- **The N lines are evenly spaced**, splitting the length L into N + 1 equal
  parts. They are measuring points, not features of the road.
- **A pick refers to the polygon's `id` and the edge nearest to the saved
  midpoint.** Moving vertices and reordering polygons are fine. Changing
  the ids is not: update `start_area`/`end_area` in `edge_picks.csv`, or
  pick again.

## 4. Occupancy and line passes (`detect_occupancy.py`)

**Does:**
- **Occupancy:** the number of cyclists inside each waiting area at every
  timestep, including timesteps without cyclists, plus the total in any area.
- **Line passes:** every time a cyclist goes over a crossing's start or end
  line, with direction +1 (start → end) or −1, and a summary per crossing.

Writes `results/occupancy/<P>_occupancy.csv`, `_line_passes.csv` and
`_crossing_summary.csv`.

**Assumes:**
- **Inside = centre point inside the polygon.**
- **One stay per area.** A cyclist is inside from its first to its last
  timestep in the area, also when its point briefly leaves the area in
  between. A cyclist who really leaves and comes back later is still counted
  as inside for the whole time in between.
- **Straight motion between samples.** A pass is a step between two
  consecutive positions that cuts the line. Its time and place are
  interpolated linearly along that step (at 12.5 Hz a step is a few
  centimetres).
- **Direction comes from the start line.** Forward is the normal of the
  start line pointing towards the end line. The same normal is used for the
  end line.
- **Wobbling is counted.** A bike that goes back and forth over a line gives
  several passes here. The summary counts each bike once per line and
  direction.

## 5. Start events (`detect_queue_events.py`, type `start`)

**Does:** a cyclist's first forward pass of a crossing's start line. Its
snapshot is the cyclist's last timestep before the line.

**Assumes:**
- **The first forward pass is the departure.** Later forward passes of the
  same cyclist over the same line are ignored, so a cyclist who rolls over,
  comes back and leaves again is counted once, at the first pass.
- **Any forward pass is a start**, whether the cyclist was stopped or
  rolling, and wherever it came from. A cyclist that only cuts across the
  start line inside the band counts too.
- A track that is already past the line at its first timestep has no
  timestep before the pass and gets no start event.

## 6. Stop events (`detect_queue_events.py`, type `stop`)

**Does:** a cyclist inside a crossing's start waiting area whose speed stays
below `STOP_SPEED` (0.5 m/s) for at least `STOP_DURATION` (0.5 s). The
snapshot is the first timestep of the stop.

**Assumes:**
- **Stopped = below 0.5 m/s for 0.5 s.** Walking pace is about 1.4 m/s, so
  a cyclist creeping forward slower than 0.5 m/s counts as stopped. Short
  dips (under 0.5 s) don't count, and nor does a cyclist who slows down but
  never goes below 0.5 m/s.
- **Only the first stop per cyclist per area** (`EVERY_STOP = False`). A
  cyclist who stops, creeps forward and stops again gives one stop event.
- **The stop must lie within the cyclist's stay in the area** (the stay rule
  of step 4). Stops just outside the polygon, e.g. behind the queue on the
  cycle path, are not events. The cyclists there show up only as *near*
  (within `NEAR_DISTANCE` = 5 m of the edge) in the snapshots.
- **A stop belongs to every crossing that starts in its area.** Each
  waiting area is the start area of exactly one crossing at the moment, so
  this makes no difference yet. The code does not know which way the cyclist
  is going to go.

### Snapshots (start and stop)

At each snapshot every cyclist is labelled *inside* (stay rule), *near*
(not inside, within 5 m of the area's edge) or farther away. Positions are
stored in two local frames, in metres:
- `event_positions.csv`: x is perpendicular to the start line, into the
  area, measured from the corner of the area's bounding rectangle. y runs
  along the start line.
- `event_xy.csv`: x = 0 on the start line itself (positive behind it), and
  y = 0 at the start line's bottom end.

**Assumes:** in `event_positions.csv`, x is only "the distance behind the
start line" when the start line lies on the side of that bounding rectangle,
i.e. when no part of the area sticks out in front of the start line. Use
`event_xy.csv` when you need the exact distance to the line.

## 7. Discharges (`detect_queue_events.py`, type `discharge`)

**Does:** links each start event to a stopped queue, and measures when each
queue member goes over each line of the crossing.

1. **Reference stop:** for every start event, the latest stop event of the
   same crossing at or before it, at most `DISCHARGE_MAX_LAG` (120 s)
   earlier. Start events without one are dropped.
2. **Queue:** the cyclists *inside* the area with speed below 0.5 m/s at the
   reference stop's snapshot. `queue_position` 1 has the smallest local x
   (nearest the start line).
3. **One discharge per reference stop.** The trigger is the first matched
   start event by a queue member (`trigger_kind = "queue"`); earlier starts
   by others are counted in `n_skipped_starts`. If no queue member starts,
   the first matched start event triggers it (`"rolling"`).
   `release_time` = the trigger's start-line pass time.
4. **Discharge passes:** for every queue member, its first forward pass of
   each line (start, N in between, end) after the stop's snapshot.

Writes `<P>_discharges.csv`, `_discharge_queues.csv` and
`_discharge_passes.csv` with everything. The analysis and the viewer use the
queue-only versions (`queue_discharges()` in `its/analysis/discharge.py`):
`<P>_queue_discharges.csv`, `_queue_discharge_queues.csv` and
`_queue_discharge_passes.csv`. They keep only `trigger_kind = "queue"`
(no rolling starts) and, of each queue, only the members who reach the end
line (about 4 % of the members don't). `n_queue` and `n_reached_*` count
the members kept, `n_queue_detected` the queue before filtering, and
`queue_position` keeps its value from the stop, so it can have gaps.

**Assumes:**
- **The last stop before a release shows the whole queue.** The queue is
  read at the moment the *most recent* cyclist stopped. Cyclists who arrived
  later and joined without stopping, or are still slowing down, are not
  members. A cyclist who already left before that moment is not a member
  either.
- **A queue member only has to be slow at that instant.** It needs speed
  below 0.5 m/s at the snapshot, not 0.5 s below it. It doesn't need its
  own stop event either (that may have been in an earlier cycle, since only
  first stops count).
- **120 s is longer than one wait and shorter than two.** The lag is meant
  to cover one red phase. If the signal cycle is longer, real releases are
  missed. If the area is busy over several cycles, a start event can be
  matched to a stop from the previous cycle.
- **All start events matched to the same stop are one release.** A queue
  that leaves in two groups (e.g. over two green phases) still gives one
  discharge.
- **A cyclist can be in several queues** (still waiting when a later stop
  happens). Its passes are then listed under each of those discharges.
- **Only members who cross the whole crossing count** (queue-only files).
  A member who turns away, waits for the next green or passes outside the
  band is left out, including the trigger itself (4 discharges). It still
  counted for the queue at the stop.
- **There is no time limit on passes after the stop.** A member that waits
  through a whole extra cycle, or loops back and passes much later, still
  gets passes under this discharge. `n_reached_start` and `n_reached_end`
  count the members that got there at all.
- **The order in the queue is the distance to the start line** (local x),
  not the order of arrival. Two bikes side by side get consecutive positions
  in an arbitrary order.

## 8. Inspection (`plot_occupancy.py`, `view_discharges.py`, `animate.py`)

**Does:** show the results; nothing is computed again. `view_discharges.py`
draws, for each discharge, the queue and the paths, the distance from the
start line against time since release, the start-line headways, and the
elongation of the queue members over time (`its/analysis/elongation.py`,
base length = the members' spread in the trigger event's snapshot).

**Assumes:**
- Results come from a detection run with the same `--part` and the same
  crossings. If the crossings changed after detection, the viewer draws the
  new lines over the old results.
- The **first headway** is measured from the release, which is the
  trigger's own pass, so it is 0 for a `queue` discharge whose trigger is
  the first member over the line.
- `--min-bikes` only hides discharges; the CSVs keep them all.

## 9. Elongation analysis (`graph_maker.py`, work in progress)

**Does:** for each discharge with at least two members who reached the start
line, it interpolates every member's position between its line passes, and
every 0.1 s computes the spread of the group along x and y, divided by the
spread at the trigger event (the "elongation").

**Assumes:**
- **The results are for all parts.** It reads the `all_*.csv` files in
  `results/queue_events/` (`QUEUE_EVENTS_RESULTS_DIR`), so run
  `detect_queue_events.py` without `--part` first.
- **Positions between lines are linear.** A member's (x, y) at time t is
  interpolated between its line passes only (start, N lines, end), not taken
  from the trajectory. Before its start-line pass and after its last pass it
  has no position and is left out.
- **x, y are in the start-line frame**: the `x`, `y` columns of
  `_discharge_passes.csv` and `event_xy.csv`, where x runs across the start
  line (direction of travel, "longitudinal") and y along it
  ("transversal"), whatever the crossing's orientation on the map.

**To check before using its output:**
- The base length comes from `event_xy.csv` at the trigger event. That
  snapshot holds the cyclists inside the area and those *near* it (up to
  5 m outside), not only the queue members. Members that are not in the
  snapshot are missing from it. The lengths at time t only cover the
  members, so the elongation compares two different groups of cyclists.
  Taking the base positions from `_discharge_queues.csv` (its `x`, `y` are
  in the same frame) would compare the same group.

---

## Not done yet

Jam density (cyclists per m² of waiting area) and discharge rate (cyclists
per second over the start line) per discharge can be computed from
`_discharge_queues.csv` and `_discharge_passes.csv`. Compute the area in UTM.
Also decide whether `rolling` discharges belong in the discharge rate, since
those cyclists never stood in the queue.
