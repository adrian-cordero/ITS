"""
One discharge filter shared by several figures.

Every figure registers its artists with the discharge each point (or line)
belongs to. The figures then get:
  - hover on scatter points and 2D lines: a label with the discharge (mplcursors)
  - click on a point or line: add that discharge to the filter, or take it
    out again if it is already in it
  - a text box: type 42, 42, 57 or 40-60 and press Enter; empty = all.
    n5 (or n=5) selects every discharge with 5 cyclists, n4-6 those with
    4 to 6; they mix with ids: n5, 42
  - click a legend entry (# cyclists): add every discharge with that
    number of cyclists, or take them out if they are all in already
  - a Clear button

Discharges outside the filter are dimmed, not hidden, and the axes stay
fixed, so the selection keeps its place in the overall pattern.

    filt = DischargeFilter(valid_ids, n_cyclists)  # n_cyclists: {id: n}
    filt.add_scatter(collection, ids, label_of)   # per scatter
    filt.add_line(line, discharge_id, label)      # per line (3D too)
    filt.add_legend(legend)                       # entries labelled with n
    filt.add_controls(fig)                        # per figure, once
"""

import re

import matplotlib.colors as mcolors
import mplcursors
import numpy as np
from matplotlib.widgets import Button, TextBox

DIM_COLOR = (0.6, 0.6, 0.6, 0.15)


def parse_ids(text, valid, n_cyclists=None):
    """
    '42' / '42, 57' / '40-60' -> those ids; 'n5' / 'n=5' / 'n4-6' -> the ids
    with that number of cyclists ({id: n} in n_cyclists). Mixed too.
    Empty -> None (all).
    """
    text = text.strip().lower()
    if not text:
        return None
    ids = set()
    for token in re.split(r"[,\s]+", re.sub(r"n\s*=?\s*", "n", text)):
        if not token:
            continue
        m = re.fullmatch(r"(n?)(\d+)(?:-(\d+))?", token)
        if not m:
            raise ValueError(f"'{token}': write ids like 42, 42, 57 or 40-60, "
                             "or n5 / n4-6 for a number of cyclists")
        a, b = int(m[2]), int(m[3] or m[2])
        if a > b:
            raise ValueError(f"'{token}': write the range from low to high")
        if m[1]:
            if n_cyclists is None:
                raise ValueError(f"'{token}': no numbers of cyclists known")
            ids.update(i for i, n in n_cyclists.items() if a <= n <= b)
        else:
            ids.update(range(a, b + 1))
    found = ids & set(valid)
    if not found:
        raise ValueError(f"no discharge among '{text}'")
    return found


def format_ids(ids):
    """{40, 41, 42, 57} -> '40-42, 57'."""
    if not ids:
        return ""
    ids = sorted(ids)
    parts, start = [], ids[0]
    for prev, cur in zip(ids, ids[1:] + [None]):
        if cur != prev + 1:
            parts.append(str(start) if start == prev else f"{start}-{prev}")
            start = cur
    return ", ".join(parts)


class DischargeFilter:
    def __init__(self, valid_ids, n_cyclists=None):
        self.valid = set(int(i) for i in valid_ids)
        self.n_cyclists = (None if n_cyclists is None else
                           {int(i): int(n) for i, n in dict(n_cyclists).items()})
        self.selected = None            # None = all discharges
        self._scatters = []             # (collection, ids, base RGBA per point)
        self._lines = []                # (line, id, base color, width, alpha)
        self._labels = {}               # artist -> function(index) -> label
        self._ids = {}                  # scatter -> discharge id per point
        self._figures = {}              # figure -> (textbox, status text)
        self._keep = []                 # widgets and cursors must stay referenced
        self._syncing = False

    # ---------------- registration
    def add_scatter(self, collection, ids, label_of):
        """label_of(discharge_id) -> hover text."""
        ids = np.asarray(ids, dtype=int)
        base = mcolors.to_rgba_array(collection.get_facecolor())
        base = np.repeat(base, len(ids), axis=0) if len(base) == 1 else base
        collection.set_picker(True)
        collection.set_pickradius(5)
        self._scatters.append((collection, ids, base))
        self._ids[collection] = ids
        self._labels[collection] = lambda i, ids=ids: label_of(int(ids[i]))

    def add_line(self, line, discharge_id, label):
        line.set_picker(5)
        line.discharge_id = int(discharge_id)
        line.discharge_label = label
        self._labels[line] = lambda _i, label=label: label
        self._lines.append((line, int(discharge_id), line.get_color(), line.get_linewidth(),
                            line.get_alpha()))

    def add_legend(self, legend):
        """Make the entries of a legend whose labels are numbers of cyclists clickable."""
        for handle, text in zip(legend.legend_handles, legend.get_texts()):
            try:
                n = int(text.get_text())
            except ValueError:
                continue
            for artist in (handle, text):
                artist.set_picker(5)
                artist.n_cyclists = n

    def add_controls(self, fig, hover=True):
        """Text box, Clear button, status line, hover and click on one figure."""
        box_ax = fig.add_axes([0.25, 0.02, 0.4, 0.05])
        clear_ax = fig.add_axes([0.67, 0.02, 0.1, 0.05])
        box = TextBox(box_ax, "Discharges ", initial=format_ids(self.selected))
        clear = Button(clear_ax, "Clear")
        status = fig.text(0.25, 0.085, "hover a point, click to filter, or type ids "
                          "(42 · 40-60 · n5 = all with 5 cyclists) and press Enter", fontsize=8, color="0.3")
        box.on_submit(lambda text: self._submitted(fig, text))
        clear.on_clicked(lambda _e: self.set(None))
        fig.canvas.mpl_connect("pick_event", self._picked)
        box.text_disp.set_clip_on(True)             # a long list stays inside the box
        box.text_disp.set_clip_box(box_ax.bbox)
        self._figures[fig] = (box, status)
        self._keep += [box, clear]

        if hover:
            artists = ([c for c, _, _ in self._scatters if c.figure is fig]
                       + [ln for ln, *_ in self._lines if ln.figure is fig])
            if artists:
                cursor = mplcursors.cursor(artists, hover=True)
                cursor.connect("add", self._hovered)
                self._keep.append(cursor)

    # ---------------- changing the filter
    def set(self, ids):
        self.selected = None if not ids else set(ids)
        self._redraw()

    def toggle(self, discharge_id):
        sel = set() if self.selected is None else set(self.selected)
        sel ^= {discharge_id}
        self.set(sel)

    def _describe_selection(self, sel):
        """The selection as text for the box: whole groups as n5, the rest as ids."""
        if not sel or not self.n_cyclists:
            return format_ids(sel)
        rest, groups = set(sel), []
        for n in sorted(set(self.n_cyclists.values())):
            group = {i for i, k in self.n_cyclists.items() if k == n} & self.valid
            if group and group <= rest:
                groups.append(f"n{n}")
                rest -= group
        return ", ".join(groups + ([format_ids(rest)] if rest else []))

    def toggle_group(self, n):
        """Add every discharge with n cyclists, or take them out if all are in already."""
        group = {i for i, k in self.n_cyclists.items() if k == n} & self.valid
        sel = set() if self.selected is None else set(self.selected)
        self.set(sel - group if group <= sel else sel | group)
        return group <= (self.selected or set())

    def _submitted(self, fig, text):
        if self._syncing:
            return
        try:
            self.set(parse_ids(text, self.valid, self.n_cyclists))
        except ValueError as e:
            self._figures[fig][1].set_text(str(e))
            fig.canvas.draw_idle()

    def _picked(self, event):
        artist = event.artist
        if getattr(artist, "n_cyclists", None) is not None and self.n_cyclists:   # legend
            added = self.toggle_group(artist.n_cyclists)
            fig = artist.figure
            self._figures[fig][1].set_text(
                f"discharges with {artist.n_cyclists} cyclists "
                f"{'added to' if added else 'removed from'} the filter")
            fig.canvas.draw_idle()
            return
        if hasattr(artist, "discharge_id"):              # line
            discharge_id, label = artist.discharge_id, artist.discharge_label
        elif artist in self._ids:                        # scatter point
            i = event.ind[0]
            discharge_id, label = int(self._ids[artist][i]), self._labels[artist](i)
        else:
            return
        self.toggle(discharge_id)
        in_filter = self.selected is not None and discharge_id in self.selected
        self._figures[artist.figure][1].set_text(
            f"{label.replace(chr(10), ' · ')}  ({'added to' if in_filter else 'removed from'} the filter)")
        artist.figure.canvas.draw_idle()

    def _hovered(self, sel):
        sel.annotation.set_text(self._labels[sel.artist](sel.index))
        sel.annotation.get_bbox_patch().set(fc="white", alpha=0.9)

    # ---------------- drawing
    def _redraw(self):
        sel = self.selected
        for coll, ids, base in self._scatters:
            on = np.ones(len(ids), bool) if sel is None else np.isin(ids, list(sel))
            colors = np.where(on[:, None], base, DIM_COLOR)
            coll.set_facecolor(colors)
            coll.set_edgecolor(colors)
            coll.set_zorder(3 if sel is not None and on.any() else 2)   # selection on top
        for line, did, color, width, alpha in self._lines:
            on = sel is None or did in sel
            line.set_color(color if on else DIM_COLOR)
            line.set_alpha(alpha if on else DIM_COLOR[3])
            line.set_linewidth(width * 2 if on and sel is not None else width)
            line.set_zorder(3 if on else 1)

        self._syncing = True                 # set_val would submit again
        text = self._describe_selection(sel)
        for fig, (box, status) in self._figures.items():
            box.set_val(text)
            n = "all" if sel is None else f"{len(sel)} of {len(self.valid)}"
            status.set_text(f"showing {n} discharges")
            fig.canvas.draw_idle()
        self._syncing = False
