"""Check the frozen comparison and every published packing using only Python."""

import argparse
import csv
import json
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path

from packing_engine.independent_circle_checker import check as check_unit_disks
from packing_engine.local_phase_verify import canonical_sha
from packing_engine.verify import verify_instance

DATA = Path(__file__).resolve().parents[1] / "evidence"


def compare(bound, reference):
    """Allow one unit of the last digit, or a truncated interval for '+'."""
    number = reference.removesuffix("+")
    unit = Fraction(1, 10 ** len(number.split(".")[1]))
    value = Fraction(number)
    low = value if reference.endswith("+") else value - unit
    if bound < low:
        return "smaller"
    if bound > value + unit:
        return "larger"
    return "unresolved"


def check_geometry(case, witness):
    kind, count = case.rsplit("-", 1)
    n = int(count)
    if kind == "cci":
        # The independent checker scales decimals to a common integer grid.
        result = check_unit_disks(witness, expected_n=n)
        return Fraction(result["objective_exact"])

    families = {"csq": "circles_in_square", "csqn": "circles_in_square",
                "ccin": "circles_in_circle", "dom-in-cir": "polygons_in_circle"}
    problem = dict(id=case, n=n, family=families[kind], objective="minimize",
                   objective_quantity="container_side" if kind.startswith("csq") else "container_radius")
    if kind in {"ccin", "csqn"}:
        problem.update(radii_mode="prescribed", radii=list(range(1, n + 1)))
    elif kind == "dom-in-cir":
        problem["shape"] = {"kind": "domino", "unit": "1"}
    result = verify_instance(witness, problem)
    if not result["valid"]:
        raise ValueError(f"{case}: {result['errors'][:3]}")
    return Fraction(result["objective"])


def check_row(row):
    case = row["case_id"]
    witness = json.loads((DATA / "witnesses" / (case + ".json")).read_text())
    if canonical_sha(witness) != row["witness_sha256"]:
        raise ValueError(f"{case}: coordinate digest mismatch")
    bound = check_geometry(case, witness)
    if bound != Fraction(row["bound"]):
        raise ValueError(f"{case}: reported bound differs from checked geometry")
    outcome = compare(bound, row["reference"])
    if outcome != row["comparison"]:
        raise ValueError(f"{case}: incorrect comparison")
    return outcome


def paired_outcomes(rows, stage):
    """Pair by count and seed. Both arms share the same starting geometry and CPU cap."""
    pairs = defaultdict(dict)
    for row in rows:
        if row["stage"] != stage:
            continue
        key = (row["case_id"], row["seed"])
        pair = pairs[key]
        if row["arm"] in pair or row["endpoint_status"] != "independently_certified":
            raise ValueError(f"{key}: duplicate or uncertified trial")
        pair[row["arm"]] = row
    counts = Counter()
    for key, pair in pairs.items():
        if set(pair) != {"adaptive_trust", "original_baseline"}:
            raise ValueError(f"{key}: unmatched trial")
        a, b = pair["adaptive_trust"], pair["original_baseline"]
        if any(a[k] != b[k] for k in ("converted_start_exact", "source_exact", "allocation_cpu", "replica")):
            raise ValueError(f"{key}: inconsistent pairing")
        x, y = Fraction(a["certified_final_exact"]), Fraction(b["certified_final_exact"])
        counts["wins" if x < y else "losses" if x > y else "ties"] += 1
    return tuple(counts[k] for k in ("wins", "ties", "losses"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", nargs="?", help="Check just one case, e.g. cci-1398")
    args = parser.parse_args()
    with (DATA / "bounds.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    ids = {row["case_id"] for row in rows}
    if len(ids) != len(rows) or ids != {p.stem for p in (DATA / "witnesses").glob("*.json")}:
        raise ValueError("Bounds and coordinate files do not match one-to-one")
    if args.case and args.case not in ids:
        parser.error(f"unknown case {args.case!r}")
    counts = Counter()
    for row in rows:
        if args.case and args.case != row["case_id"]:
            continue
        outcome = check_row(row)
        counts[outcome] += 1
        print(f"{row['case_id']:>14}  {row['bound']}  ({outcome})")
    if not args.case:
        print(f"Verified {len(rows)} packings against the December 26, 2026 snapshot.")
        print(f"{counts['smaller']} smaller, {counts['larger']} larger, {counts['unresolved']} unresolved.")
        with (DATA / "trials.csv").open() as stream:
            trials = list(csv.DictReader(stream))
        for stage in ("confirm_v1", "reliability_v1"):
            wins, ties, losses = paired_outcomes(trials, stage)
            print(f"{stage} from saved trial data: {wins} wins, {ties} ties, {losses} losses.")


if __name__ == "__main__":
    main()
