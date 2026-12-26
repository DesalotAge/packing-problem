"""Generate the detailed results page from the dated comparison table."""

import argparse
import csv
import subprocess
from decimal import Decimal, ROUND_CEILING
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAMILIES = {
    "cci": "Unit disks in a circle",
    "csq": "Unit disks in a square",
    "csqn": "Disks of radii 1 through n in a square",
    "ccin": "Disks of radii 1 through n in a circle",
    "dom-in-cir": "Unit dominoes in a circle",
}


def differences(row):
    """Signed savings relative to the displayed benchmark, before rounding."""
    if row["comparison"] == "unresolved":
        return "—", "—"
    reference = Decimal(row["reference"])
    delta = reference - Decimal(row["bound"])

    def display(value):
        if abs(value) < Decimal("0.000001"):
            return f"{value:+.5e}"
        return f"{value:+.9f}".rstrip("0").rstrip(".")

    return display(delta), display(100 * delta / reference) + "%"


def render():
    with (ROOT / "evidence" / "bounds.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    lines = [
        "# All 41 shortlisted packings",
        "",
        "We completed the [598-case study](../evidence/screening.csv) and all "
        "[128 follow-up runs](../evidence/trials.csv) on **November 1, 2026**. "
        "On **December 26, 2026**, we compared those saved layouts with the public tables. "
        "December replay runs are excluded. Select a diagram to enlarge it or a count to see the exact coordinates.",
        "",
        "**Savings = published bound − our bound.** Positive values favor our layout. "
        "Negative values favor the public table. The percentage is the difference divided by "
        "the published bound, multiplied by 100. Both columns show rounded differences "
        "from the displayed reference.",
        "",
        "Smaller is better. The measured quantity is the radius of a circle or the full side of "
        "a square. Upper bounds below are rounded **up** to 15 decimal places. Comparisons use "
        "[full precision](../evidence/bounds.csv) and allow one unit in the last displayed digit "
        "of the reference. A trailing plus sign in the reference column marks a truncated value.",
        "",
        "The comparison uses the same object count and scale. A smaller value here "
        "does not establish priority over every published or unpublished configuration.",
    ]
    for kind, name in FAMILIES.items():
        group = [r for r in rows if r["case_id"].rsplit("-", 1)[0] == kind]
        source = "Erich Friedman" if kind == "dom-in-cir" else "Packomania"
        lines += ["", f"## {name}", "", f"[{source} reference table]({group[0]['source_url']})", "",
                  "| Layout | Count | Our bound · Nov 1 | Reference · Dec 26 | Savings | Savings (%) |",
                  "| :---: | ---: | ---: | ---: | ---: | ---: |"]
        for row in group:
            case = row["case_id"]
            n = case.rsplit("-", 1)[1]
            bound = Decimal(row["bound"]).quantize(Decimal("1e-15"), rounding=ROUND_CEILING)
            delta, percent = differences(row)
            image = f"gallery/images/{case}.svg"
            thumbnail = f"[![{case}](thumbnails/{case}.png)]({image})"
            lines.append(f"| {thumbnail} | [{n}](../evidence/witnesses/{case}.json) | {bound} | "
                         f"{row['reference']} | {delta} | {percent} |")
    lines += ["", "The published domino radius has only five decimal places. Our value falls "
              "inside its displayed interval, so the ranking is unresolved.", "",
              "[Verify a packing](../README.md#verify-a-result) · "
              "[Search and evaluation](methods.md)", ""]
    return "\n".join(lines)


def thumbnails():
    """Rasterize the published geometry at a compact intrinsic table width."""
    folder = ROOT / "docs" / "thumbnails"
    folder.mkdir(exist_ok=True)
    with (ROOT / "evidence" / "bounds.csv").open() as stream:
        for row in csv.DictReader(stream):
            case = row["case_id"]
            source = ROOT / "docs" / "gallery" / "images" / f"{case}.svg"
            image = subprocess.check_output(["rsvg-convert", "--width", "112", str(source)])
            (folder / f"{case}.png").write_bytes(image)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--thumbnails", action="store_true", help="Refresh PNG previews with rsvg-convert")
    if parser.parse_args().thumbnails:
        thumbnails()
    (ROOT / "docs" / "results.md").write_text(render())
