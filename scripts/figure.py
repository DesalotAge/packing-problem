"""Render three exact witnesses at independent scales for the README."""

import json
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PANELS = [
    ("cci-1398", "1,398 unit disks", "#214d89", "#217f9e"),
    ("csqn-28", "Radii 1 through 28", "#105c5b", "#22a68e"),
    ("dom-in-cir-16", "16 dominoes", "#ad4933", "#f38a50"),
]


def number(value):
    return float(Fraction(value))


def panel(case, label, dark, light, center):
    data = json.loads((ROOT / "evidence" / "witnesses" / f"{case}.json").read_text())
    square = "side" in data["container"]
    size = number(next(iter(data["container"].values())))
    offset = size / 2 if square else 0
    scale = 216 / size if square else 108 / size

    yield f'<g transform="translate({center} 132)">'
    outline = 'rect x="-108" y="-108" width="216" height="216"' if square else 'circle r="108"'
    yield f'<{outline} fill="white" stroke="{dark}" stroke-width="1.7"/>'
    yield '<g transform="scale(1 -1)" stroke="white" stroke-width=".52">'
    for obj in data["objects"]:
        x = (number(obj["x"]) - offset) * scale
        y = (number(obj["y"]) - offset) * scale
        if "r" in obj:
            r = number(obj["r"]) * scale
            edge = max(abs(x), abs(y)) if square else (x*x + y*y)**.5
            color = dark if edge + r > 107.999 else light
            yield f'<circle cx="{x:.4f}" cy="{y:.4f}" r="{r:.5f}" fill="{color}"/>'
        else:
            c, s = (number(obj["rotation"][k]) for k in ("cos", "sin"))
            transform = f"matrix({c} {s} {-s} {c} {x} {y})"
            color = dark if c*s > 0 else light
            yield f'<rect transform="{transform}" width="{2*scale}" height="{scale}" fill="{color}"/>'
    yield '</g>'
    yield f'<text y="140" text-anchor="middle" fill="#192d41" font-family="sans-serif" font-size="16">{label}</text>'
    yield '</g>'


def render():
    lines = ['<svg xmlns="http://www.w3.org/2000/svg" width="900" height="296" viewBox="0 0 900 296">',
             '<title>Three verified packings at independent scales</title>',
             '<rect width="900" height="296" fill="#f3f6f9" rx="14"/>']
    for i, args in enumerate(PANELS):
        lines.extend(panel(*args, 150 + 300*i))
    return "\n".join(lines + ["</svg>", ""])


if __name__ == "__main__":
    (ROOT / "docs" / "packings.svg").write_text(render())
