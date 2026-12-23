"""Sort page graphics into text marks, table grids, plain decoration and artwork."""

import itertools
from dataclasses import dataclass, field

THIN = 3


class TooComplex(ValueError):
    pass


@dataclass
class Shape:
    """One drawn path in top-left PDF points."""

    raw: object
    kind: str
    left: float
    top: float
    right: float
    bottom: float

    @property
    def horizontal(self):
        return self.right - self.left >= self.bottom - self.top

    def holds(self, x, y, slack=0):
        return (
            self.left - slack <= x <= self.right + slack
            and self.top - slack <= y <= self.bottom + slack
        )


@dataclass
class Grid(Shape):
    # Row, column, row span, column span, then the cell edges.
    cells: list = field(default_factory=list)


def sort_shapes(shapes, width, height):
    found = []
    for raw in shapes:
        points = [(p.x, height - p.y) for p in raw.points]
        if not points:
            continue
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        box = (
            max(0, min(xs)),
            max(0, min(ys)),
            min(width, max(xs)),
            min(height, max(ys)),
        )
        if box[0] > box[2] or box[1] > box[3]:
            continue
        w, h = box[2] - box[0], box[3] - box[1]
        square = all(
            abs(a[0] - b[0]) < 0.5 or abs(a[1] - b[1]) < 0.5
            for a, b in itertools.pairwise(points)
        )
        corners = all(
            min(abs(x - min(xs)), abs(x - max(xs))) < 0.5
            and min(abs(y - min(ys)), abs(y - max(ys))) < 0.5
            for x, y in points
        )
        if min(w, h) <= THIN:
            kind = "rule"
        elif square and corners:
            kind = "box"
        else:
            kind = "art"
        found.append(Shape(raw, kind, *box))
    return found


def mark_words(shapes, words):
    """Turn rules drawn under or through words into marks. Return the other shapes."""
    rest = []
    for shape in shapes:
        if shape.kind != "rule" or not shape.horizontal:
            rest.append(shape)
            continue
        y = (shape.top + shape.bottom) / 2
        near = [
            w
            for w in words
            if w.top <= y <= w.bottom + 0.2 * w.size
            and min(w.right, shape.right) - max(w.left, shape.left)
            > 0.6 * (w.right - w.left)
        ]
        if (
            not near
            or min(w.left for w in near) - shape.left > 4
            or shape.right - max(w.right for w in near) > 4
        ):
            rest.append(shape)
            continue
        depth = (y - near[0].top) / near[0].size
        mark = (
            "underline" if depth >= 0.75 else "strike" if 0.4 <= depth < 0.72 else None
        )
        if not mark:
            rest.append(shape)
            continue
        for word in near:
            if mark not in word.marks and not (word.href and mark == "underline"):
                word.marks = (*word.marks, mark)
    return rest


def cluster(values, slack=2.5):
    edges = []
    for value in sorted(values):
        if not edges or value - edges[-1] > slack:
            edges.append(value)
    return edges


def groups(items, touching):
    """Collect items that touch, directly or through others."""
    if len(items) > 1500:
        raise TooComplex("Too many shapes")
    left = list(items)
    result = []
    while left:
        group = [left.pop()]
        for member in group:
            joined = [other for other in left if touching(member, other)]
            group.extend(joined)
            left = [other for other in left if not any(other is j for j in joined)]
        result.append(group)
    return result


def overlap(a, b, slack=2.5):
    return (
        a.left <= b.right + slack
        and b.left <= a.right + slack
        and a.top <= b.bottom + slack
        and b.top <= a.bottom + slack
    )


def find_grids(shapes):
    """Read ruled tables. Return them with the shapes that belong to no table."""
    grids, rest = [], []
    framing = [s for s in shapes if s.kind in ("rule", "box")]
    rest.extend(s for s in shapes if s.kind == "art")
    for group in groups(framing, overlap):
        across, down = [], []
        for s in group:
            if s.kind == "rule":
                if s.horizontal:
                    across.append(((s.top + s.bottom) / 2, s.left, s.right))
                else:
                    down.append(((s.left + s.right) / 2, s.top, s.bottom))
            else:
                across += [(s.top, s.left, s.right), (s.bottom, s.left, s.right)]
                down += [(s.left, s.top, s.bottom), (s.right, s.top, s.bottom)]
        xs = cluster(x for x, _, _ in down)
        ys = cluster(y for y, _, _ in across)
        cells = grid_cells(xs, ys, across, down) if len(xs) > 2 and len(ys) > 1 else []
        if len(cells) > 1:
            grids.append(Grid(None, "grid", xs[0], ys[0], xs[-1], ys[-1], cells=cells))
        else:
            rest.extend(group)
    return grids, rest


def grid_cells(xs, ys, across, down):
    rows, columns = len(ys) - 1, len(xs) - 1
    if rows * columns > 2000:
        raise TooComplex("Table too large")

    def drawn(segments, at, middle):
        return any(
            abs(where - at) <= 2.5 and start - 1 <= middle <= end + 1
            for where, start, end in segments
        )

    owner = {(r, c): (r, c) for r in range(rows) for c in range(columns)}

    def root(cell):
        while owner[cell] != cell:
            cell = owner[cell]
        return cell

    for r in range(rows):
        for c in range(columns):
            if c + 1 < columns and not drawn(down, xs[c + 1], (ys[r] + ys[r + 1]) / 2):
                owner[root((r, c + 1))] = root((r, c))
            if r + 1 < rows and not drawn(across, ys[r + 1], (xs[c] + xs[c + 1]) / 2):
                owner[root((r + 1, c))] = root((r, c))
    members = {}
    for cell in owner:
        members.setdefault(root(cell), []).append(cell)
    cells = []
    for group in members.values():
        top, left = min(r for r, _ in group), min(c for _, c in group)
        height = max(r for r, _ in group) - top + 1
        width = max(c for _, c in group) - left + 1
        if height * width != len(group):
            return []
        cells.append(
            (
                top,
                left,
                height,
                width,
                (xs[left], ys[top], xs[left + width], ys[top + height]),
            )
        )
    # A row held open only by cells from above cannot be written as a table row.
    if {r for r, *_ in cells} != set(range(rows)):
        return []
    return sorted(cells)


def find_art(shapes, words, pictures, width, height):
    """Return regions to keep as pictures. Rules, frames and shading are decoration."""
    drawn = []
    for s in shapes:
        if s.kind == "rule":
            continue
        inside = any(
            s.holds((w.left + w.right) / 2, (w.top + w.bottom) / 2) for w in words
        )
        framed = any(s.holds((p[0] + p[2]) / 2, (p[1] + p[3]) / 2) for p in pictures)
        size = s.right - s.left, s.bottom - s.top
        if s.kind == "box" and (
            inside
            or framed
            or size[0] * size[1] > 0.9 * width * height
            or max(size) < 14
        ):
            continue
        if s.kind == "art" and max(size) < 8:
            continue
        drawn.append(s)
    if len(drawn) == 1 and drawn[0].kind == "box":
        return []
    regions = []
    for group in groups(drawn, lambda a, b: overlap(a, b, 8)):
        box = (
            max(0, min(s.left for s in group) - 2),
            max(0, min(s.top for s in group) - 2),
            min(width, max(s.right for s in group) + 2),
            min(height, max(s.bottom for s in group) + 2),
        )
        for w in words:
            x, y = (w.left + w.right) / 2, (w.top + w.bottom) / 2
            if box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                raise TooComplex("Text over artwork")
        for p in pictures:
            if box[0] < p[2] and p[0] < box[2] and box[1] < p[3] and p[1] < box[3]:
                raise TooComplex("Artwork over a picture")
        regions.append(box)
    if len(regions) > 20:
        raise TooComplex("Too many drawings")
    return sorted(regions, key=lambda b: (b[1], b[0]))
