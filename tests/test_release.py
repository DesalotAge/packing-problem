"""Public data, geometry and reproducibility regressions."""

import csv
import json
import unittest
from collections import Counter
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from xml.etree import ElementTree

from scripts import figure, gallery, results
from scripts.replay import load_plan
from scripts.verify import DATA, check_geometry, compare, paired_outcomes

ROOT = Path(__file__).resolve().parents[1]


def rows(name):
    with (DATA / name).open() as stream:
        return list(csv.DictReader(stream))


class ReleaseTests(unittest.TestCase):
    def test_comparison_respects_finite_precision(self):
        self.assertEqual(compare(Fraction("1.499"), "1.50"), "unresolved")
        self.assertEqual(compare(Fraction("1.489"), "1.50"), "smaller")
        self.assertEqual(compare(Fraction("1.511"), "1.50"), "larger")
        self.assertEqual(compare(Fraction("3.6048183928634088"), "3.60481+"), "unresolved")

    def test_case_identity_and_radius(self):
        w = dict(n=2, family="circles_in_circle", container={"radius": "2"},
                 objects=[dict(x="-1", y="0", r="1"), dict(x="1", y="0", r="1")])
        self.assertEqual(check_geometry("cci-2", w), 2)
        with self.assertRaises(ValueError):
            check_geometry("cci-3", w)
        w["objects"][0]["x"] = "-0.99999999999999999999"
        with self.assertRaises(ValueError):
            check_geometry("cci-2", w)

    def test_shortlist(self):
        cases = rows("bounds.csv")
        self.assertEqual(len({r["instance_id"] for r in rows("screening.csv")}), 598)
        self.assertEqual(Counter(r["comparison"] for r in cases),
                         {"smaller": 23, "larger": 17, "unresolved": 1})
        improved = [r for r in cases if r["comparison"] == "smaller"]
        self.assertEqual(sum(r["case_id"].startswith("cci-") for r in improved), 10)
        for row in improved:
            if not row["case_id"].startswith("cci-"):
                reduction = 1 - Fraction(row["bound"]) / Fraction(row["reference"])
                self.assertLess(reduction, Fraction(1, 10**9))

    def test_signed_savings_and_readme(self):
        readme = (ROOT / "README.md").read_text()
        for row in rows("bounds.csv"):
            delta, percent = results.differences(row)
            if row["comparison"] == "unresolved":
                self.assertEqual((delta, percent), ("—", "—"))
                continue
            sign = "+" if row["comparison"] == "smaller" else "-"
            self.assertEqual((delta[0], percent[0]), (sign, sign))
            if row["case_id"] in {"cci-1398", "cci-1145"}:
                reference = Decimal(row["reference"])
                saved = reference - Decimal(row["bound"])
                self.assertEqual(Decimal(delta), round(saved, 9))
                self.assertIn(f"| {reference} | **{saved:.9f}** | "
                              f"**{100 * saved / reference:.5f}%** |", readme)

    def test_paired_statistics(self):
        trials = rows("trials.csv")
        self.assertEqual(len(trials), 128)
        self.assertEqual(paired_outcomes(trials, "confirm_v1"), (16, 8, 0))
        self.assertEqual(paired_outcomes(trials, "reliability_v1"), (6, 0, 2))
        with self.assertRaises(ValueError):
            paired_outcomes(trials + [trials[0]], trials[0]["stage"])

    def test_replays_match_selected_trials(self):
        for case in ("cci-1145", "cci-1398"):
            plan, start = load_plan(case)
            trial, = [r for r in rows("trials.csv") if r["case_id"] == case
                      and r["arm"] == plan["payload"]["local_solver_arm"]
                      and int(r["seed"]) == plan["seed"]]
            bound, = [r for r in rows("bounds.csv") if r["case_id"] == case]
            self.assertEqual(trial["witness_sha256"], bound["witness_sha256"])
            self.assertEqual(Fraction(trial["certified_final_exact"]), Fraction(bound["bound"]))
            self.assertEqual(Fraction(trial["converted_start_exact"]),
                             Fraction(json.loads(start)["witness"]["container"]["radius"]))
            self.assertEqual(float(trial["allocation_cpu"]), plan["allocation"])

    def test_generated_documentation_is_current(self):
        self.assertEqual((ROOT / "docs/results.md").read_text(), results.render())
        self.assertEqual((ROOT / "docs/packings.svg").read_text(), figure.render())

    def test_results_use_native_markdown_previews(self):
        docs = ROOT / "docs"
        page = (docs / "results.md").read_text()
        self.assertNotIn("<img", page)
        for row in rows("bounds.csv"):
            case = row["case_id"]
            preview = f"thumbnails/{case}.png"
            image = f"gallery/images/{case}.svg"
            self.assertIn(f"[![{case}]({preview})]({image})", page)
            self.assertTrue((docs / image).is_file())
            self.assertEqual((docs / preview).read_bytes()[:8], bytes.fromhex("89504e470d0a1a0a"))

    def test_gallery_matches_the_study(self):
        screening = rows("screening.csv")
        public = {row["case_id"] for row in rows("bounds.csv")}
        folder = ROOT / "docs/gallery"
        images = folder / "images"
        self.assertEqual({p.stem for p in images.glob("*.svg")},
                         {row["instance_id"] for row in screening})
        for name, text in gallery.pages(screening, public):
            self.assertNotIn("<img", text)
            self.assertEqual((folder / name).read_text(), text)
        for row in screening:
            case = row["instance_id"]
            content = (images / f"{case}.svg").read_text()
            svg = ElementTree.fromstring(content)
            self.assertEqual(len(svg[-1][-1]), int(row["n"]), case)
            status = "Certified" if row["final_certified_bound_exact"] else "Numerical candidate"
            self.assertIn(status, svg[0].text)
            if case in public:
                data = json.loads((DATA / "witnesses" / f"{case}.json").read_text())
                self.assertEqual(content, gallery.draw(row, data), case)

    def test_neighborhood_colors(self):
        points = [(0, 0), (2, 0), (-2.02, 0), (0, 2.021)]
        self.assertEqual(gallery.close_counts(points), [2, 1, 1, 0])
