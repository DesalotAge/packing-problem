# Replay a local search

Each example includes the exact starting checkpoint, random seed, operator sequence, CPU allocation and hashes of the four numerical source files. Both runs use adaptive step control. Run commands from the repository root.

| Case | Seed | Search allocation | Plan | Starting layout |
| --- | ---: | ---: | --- | --- |
| 1,145 disks | 1532317560 | 180 CPU seconds | [Plan](cci-1145/plan.json) | [Checkpoint](cci-1145/start.json) |
| 1,398 disks | 218849839 | 300 CPU seconds | [Plan](cci-1398/plan.json) | [Checkpoint](cci-1398/start.json) |

## Check inputs or saved results

These commands use only the Python standard library. The first checks code and checkpoint hashes. The second independently checks the geometry of the saved result.

```sh
python3 -m scripts.replay cci-1398 --check-only
python3 -m scripts.verify cci-1398
```

## Run the optimization

The original environment used macOS on Apple silicon, CPython 3.14.6, NumPy 2.3.5 and SciPy 1.17.0. Use Python 3.14 for the pinned numerical dependencies.

```sh
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r experiments/requirements.txt
python -m scripts.replay cci-1145
python -m scripts.replay cci-1398
```

Each command creates a new directory under `runs/` with the case ID. Use `--output runs/another-attempt` for another run. Existing directories are never overwritten. The runner uses one numerical thread, checks the first recorded layout against the plan, and reserves four seconds of the search allocation for finishing. Verification takes additional time.

Read `witness.json` for the coordinates and `certificate.json` for the independent integer and rational checks. Compare the resulting radius against [bounds.csv](../evidence/bounds.csv). Both examples start after the original two rounds, so they replay the final refinement only.

A CPU deadline can change the number of completed iterations. Library versions, solver timeouts and processor speed can affect the final coordinates. The saved geometry can be checked exactly on any supported Python installation.
