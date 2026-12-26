"""Repeat a saved local search, then check its output with two exact verifiers."""

import argparse
import hashlib
import json
import os
import time
from pathlib import Path

from packing_engine.local_phase_verify import canonical_sha, certify_start

ROOT = Path(__file__).resolve().parents[1]
SOLVER_FILES = {"search.py", "geometry.py", "lp_backtracking_v1.py", "local_solver_v2.py"}


def load_plan(case):
    folder = ROOT / "experiments" / case
    plan = json.loads((folder / "plan.json").read_text())
    start = (folder / "start.json").read_bytes()
    if hashlib.sha256(start).hexdigest() != plan["initial_checkpoint_sha256"]:
        raise ValueError("The initial checkpoint changed")
    if set(plan["solver_sha256"]) != SOLVER_FILES:
        raise ValueError("Unexpected solver file list")
    for name, digest in plan["solver_sha256"].items():
        if hashlib.sha256((ROOT / "packing_engine" / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"{name} differs from the original solver")

    job = plan["payload"]
    state = json.loads(start)
    if case != job["case_id"] or case != f"cci-{job['n']}" or job["id"] != state["instance_id"]:
        raise ValueError("Plan and checkpoint refer to different cases")
    if canonical_sha(state["witness"]) != plan["converted_start_witness_sha256"]:
        raise ValueError("Unexpected starting coordinates")
    job["initial_witness"] = state["witness"]
    return plan, start


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=["cci-1145", "cci-1398"])
    parser.add_argument("--output", type=Path, help="New directory for search and proof files")
    parser.add_argument("--check-only", action="store_true", help="Validate the plan without searching")
    args = parser.parse_args()
    plan, start = load_plan(args.case)
    job = plan["payload"]
    print(f"{args.case} | seed {plan['seed']} | {plan['allocation']:g} CPU seconds", flush=True)
    if args.check_only:
        print("Checkpoint and solver hashes match.")
        return

    for lib in ("OMP", "OPENBLAS", "MKL", "NUMEXPR", "VECLIB", "BLIS"):
        os.environ[lib + ("_MAXIMUM_THREADS" if lib == "VECLIB" else "_NUM_THREADS")] = "1"
    from packing_engine.local_solver_v2 import run_local_solver

    dest = args.output or ROOT / "runs" / args.case
    dest.mkdir(parents=True, exist_ok=False)
    checkpoint = dest / "checkpoint.json"
    checkpoint.write_bytes(start)
    first_hash = None

    def on_save(state):
        nonlocal first_hash
        if first_hash is None:
            first_hash = canonical_sha(state["witness"])
            if first_hash != plan["converted_start_witness_sha256"]:
                raise ValueError("The solver started from unexpected coordinates")

    # Preserve the original four-second allowance for finalizing the search.
    remaining = plan["allocation"] - 4 - time.process_time()
    if remaining <= 0:
        raise RuntimeError("CPU allocation exhausted during startup")
    result = run_local_solver(job, plan["seed"], remaining, str(checkpoint), on_save)
    search_cpu = time.process_time()
    witness = result["witness"]
    instance = dict(id=args.case, n=job["n"], family="circles_in_circle",
                    objective="minimize", objective_quantity="container_radius")
    proof = certify_start(instance, witness)
    proof.update(seed=plan["seed"], start_hash=first_hash, search_process_cpu=search_cpu)
    for name, data in [("witness", witness), ("certificate", proof)]:
        (dest / f"{name}.json").write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    if not first_hash or not proof["valid"]:
        raise SystemExit(f"Verification failed. Inspect {dest / 'certificate.json'}")
    print(f"Verified R = {witness['container']['radius']} | {dest}")


if __name__ == "__main__":
    main()
