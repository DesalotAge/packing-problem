"""Draw the November layouts and build the six browsable gallery pages."""

import argparse
import csv
import json
import math
from collections import defaultdict
from fractions import Fraction
from html import escape
from pathlib import Path

from packing_engine.verify import SHAPES

ROOT = Path(__file__).resolve().parents[1]
GALLERY = ROOT / "docs" / "gallery"
GROUPS = {
    "A": ("circle", "Unit disks in a circle", "Minimize the enclosing radius."),
    "B": ("square", "Unit disks in a square", "Minimize the side of the enclosing square."),
    "C": ("radii", "Disks of different sizes", "The prescribed radii are 1 through n. "
          "For freely chosen radii, maximize their sum in a fixed unit square."),
    "D": ("polygons", "Regular polygons", "Each polygon has unit edge length and can rotate independently."),
    "E": ("shapes", "Dominoes, triangles and L-shapes", "Each piece is rigid. "
          "For an L-shaped container the quantity minimized is its short side."),
    "F": ("squares", "Squares in a square", "Minimize the outer side length while allowing individual rotations."),
}
TITLES = {
    "cci": "Equal disks", "csq": "Equal disks", "ccin": "Prescribed radii in a circle",
    "csqn": "Prescribed radii in a square", "csqv": "Free radii in a unit square",
    "squares": "Unit squares",
}
PIECES = {"tri": "Equilateral triangles", "tan": "Right isosceles triangles",
          "squ": "Squares", "pen": "Pentagons", "hex": "Hexagons", "oct": "Octagons",
          "dom": "Dominoes", "l": "L-trominoes"}
OUTER = {"cir": "a circle", "squ": "a square", "tri": "a triangle", "hex": "a hexagon",
         "pen": "a pentagon", "oct": "an octagon", "l": "an L-shaped container"}
L_SHAPE = [(0, 0), (2, 0), (2, 1), (1, 1), (1, 2), (0, 2)]
PALETTES = {
    "A": ("#214983", "#ea8b42"), "B": ("#214983", "#ea8b42"),
    "C": ("#095a5d", "#20a78f"), "D": ("#55408f", "#9281dc"),
    "E": ("#a34031", "#ed8851"), "F": ("#155778", "#3da4ab"),
}


def family_title(prefix):
    if prefix in TITLES:
        return TITLES[prefix]
    piece, container = prefix.lower().split("-in-")
    return f"{PIECES[piece]} in {OUTER[container]}"


def regular(n, side):
    radius = side / (2 * math.sin(math.pi / n))
    return [(radius * math.cos(math.tau * i / n), radius * math.sin(math.tau * i / n))
            for i in range(n)]


def close_counts(points):
    """Count neighboring unit disks within 2.02 center distance, for color only."""
    cells = defaultdict(list)
    counts = [0] * len(points)
    for i, (x, y) in enumerate(points):
        u, v = math.floor(x / 2.02), math.floor(y / 2.02)
        for k in range(u-1, u+2):
            for m in range(v-1, v+2):
                for j in cells.get((k, m), ()):
                    a, b = points[j]
                    if (x-a)**2 + (y-b)**2 <= 2.02**2:
                        counts[j] += 1
                        counts[i] += 1
        cells[u, v].append(i)
    return counts


def number(value):
    return float(Fraction(value))


def draw(row, data):
    case, group = row["instance_id"], row["group"]
    count = int(row["n"])
    if data["n"] != count or len(data["objects"]) != count:
        raise ValueError(f"{case}: object count mismatch")
    dark, light = PALETTES[group]
    container = data["container"]
    size = number(container.get("radius", container.get("side")))
    if "radius" in container:
        frame = None
        cx = cy = 0
        scale = 275 / size
    else:
        if "sides" in container:
            frame = regular(container["sides"], size)
        else:
            corners = L_SHAPE if container.get("kind") == "L_tromino" else SHAPES["unit_square"][0]
            frame = [(size*x, size*y) for x, y in corners]
        xs, ys = zip(*frame)
        cx, cy = (max(xs)+min(xs))/2, (max(ys)+min(ys))/2
        scale = 550 / max(max(xs)-min(xs), max(ys)-min(ys))

    def polygon(vertices):
        coords = " ".join(f"{(x-cx)*scale:.4f},{(y-cy)*scale:.4f}" for x, y in vertices)
        return f'polygon points="{coords}"'

    outline = polygon(frame) if frame else 'circle r="275"'
    pts = [(number(o["x"]), number(o["y"])) for o in data["objects"]]
    colors = close_counts(pts) if group in "AB" else None
    status = "Certified" if row["final_certified_bound_exact"] else "Numerical candidate"
    title = f"{case} · {family_title(case.rsplit('-', 1)[0])} · {status}"
    lines = ['<svg xmlns="http://www.w3.org/2000/svg" width="600" height="600" viewBox="0 0 600 600">',
             f"<title>{escape(title)}</title>",
             '<rect width="600" height="600" rx="20" fill="#f3f6f9"/>',
             '<g transform="translate(300 300) scale(1 -1)">',
             f'<{outline} fill="white" stroke="#1b3047" stroke-width="3"/>',
             f'<g stroke="white" stroke-width="{min(2.6, 32/math.sqrt(count)):.3f}" stroke-linejoin="round">']
    shape = data.get("shape", "unit_square")
    if group in "DEF":
        if isinstance(shape, dict):
            vertices = regular(shape["sides"], 1)
        else:
            vertices = L_SHAPE if shape == "L_tromino" else SHAPES[shape][0]
    for i, (obj, (x, y)) in enumerate(zip(data["objects"], pts)):
        if "r" in obj:
            radius = number(obj["r"])*scale
            item = f'circle cx="{(x-cx)*scale:.4f}" cy="{(y-cy)*scale:.4f}" r="{radius:.5f}"'
            strong = colors[i] == 6 if colors is not None else radius > 190/math.sqrt(count)
        else:
            c, s = (number(obj["rotation"][key]) for key in ("cos", "sin"))
            item = polygon((x+c*u-s*v, y+s*u+c*v) for u, v in vertices)
            strong = (i % 2 == 0) if group != "F" else abs(c*s) > .001
        lines.append(f'<{item} fill="{dark if strong else light}"/>')
    return "\n".join(lines + ["</g></g>", "</svg>", ""])


def pages(rows, included):
    index = ["# All 598 packing problems", "",
             "Choose a family to browse the November 1 layouts. Select any image to enlarge it.", "",
             "**86** layouts have geometry certificates. The other **512** are numerical candidates. "
             "The [41 shortlisted cases](../results.md) include exact coordinates in this repository.", "",
             "| Family | Cases | Certified | Numerical |", "| --- | ---: | ---: | ---: |"]
    for key, (slug, heading, goal) in GROUPS.items():
        subset = [r for r in rows if r["group"] == key]
        verified = sum(bool(r["final_certified_bound_exact"]) for r in subset)
        index.append(f"| [{heading}]({slug}.md) | {len(subset)} | {verified} | {len(subset)-verified} |")
        lines = [f"# {heading}", "", f"[All families](README.md) · {len(subset)} cases · {verified} certified",
                 "", goal, "", "Select a diagram to enlarge it. **Numerical** layouts may have small "
                 "overlaps. **Certified** means that the saved geometry passed an exact or interval check.", ""]
        if key in "AB":
            lines += ["Blue disks have six other centers within 2.02 units. Orange disks have fewer. "
                      "This threshold illustrates local order and allows a small gap between disks.", ""]
        sections = defaultdict(list)
        for row in subset:
            sections[row["instance_id"].rsplit("-", 1)[0]].append(row)
        if len(sections) > 1:
            lines += [" · ".join(f"[{family_title(k)}](#{family_title(k).lower().replace(' ', '-')})"
                                 for k in sorted(sections)), ""]
        for prefix, cases in sorted(sections.items()):
            lines += [f"## {family_title(prefix)}", "", "| | | |", "| :---: | :---: | :---: |"]
            cards = []
            for row in sorted(cases, key=lambda x: int(x["n"])):
                case = row["instance_id"]
                status = "Certified" if row["final_certified_bound_exact"] else "Numerical"
                link = f"images/{case}.svg"
                label = f"n = {row['n']} · {status}"
                if case in included:
                    label = f"[{label}](../../evidence/witnesses/{case}.json)"
                cards.append((f"[![{case}]({link})]({link})", label))
            for i in range(0, len(cards), 3):
                group = cards[i:i+3]
                group.extend([("", "")] * (3 - len(group)))
                for cells in zip(*group):
                    lines.append("| " + " | ".join(cells) + " |")
            lines.append("")
        lines += ["[All families](README.md) · [Results](../results.md) · [Study overview](../../README.md)", ""]
        yield slug + ".md", "\n".join(lines)
    yield "README.md", "\n".join(index + ["", "[Study overview](../../README.md) · "
                                           "[All numerical results](../../evidence/screening.csv)", ""])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Original study root with FINAL_RESULTS.csv and results/")
    args = parser.parse_args()
    with (ROOT / "evidence/screening.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    archived = {}
    if args.archive:
        with (args.archive / "FINAL_RESULTS.csv").open() as stream:
            archived = {r["instance_id"]: r for r in csv.DictReader(stream)
                        if r["scope"] == "benchmarked computational instance"}
    images = GALLERY / "images"
    images.mkdir(parents=True, exist_ok=True)
    included = set()
    for row in rows:
        case = row["instance_id"]
        dest = images / f"{case}.svg"
        path = ROOT / "evidence/witnesses" / f"{case}.json"
        if path.is_file():
            included.add(case)
        elif args.archive:
            record = archived[case]
            path = args.archive / (record["certified_coordinates"] or record["best_numerical_coordinates"])
        elif dest.is_file():
            continue
        else:
            raise FileNotFoundError(f"{case}: pass --archive to rebuild this diagram")
        dest.write_text(draw(row, json.loads(path.read_text())))
    for name, text in pages(rows, included):
        (GALLERY / name).write_text(text)


if __name__ == "__main__":
    main()
