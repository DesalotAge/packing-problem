# Repository guide

| Path | Contents |
| --- | --- |
| [Gallery](gallery/README.md) | Diagrams for all 598 cases, with certification status |
| [evidence](../evidence/) | Dated comparisons, shortlisted coordinates, screening results and local trials |
| [experiments](../experiments/) | Two self-contained starting layouts, solver plans and pinned numerical dependencies |
| [scripts](../scripts/) | Offline verification, search replay and generation of the figure and results page |
| [packing_engine](../packing_engine/) | Geometry, solvers, verification and the original campaign infrastructure |
| [packing_engine/sources](../packing_engine/sources/) | Benchmark audits and starting configuration conversions |
| [packing_engine/pilots](../packing_engine/pilots/) | Experiments on search operators and alternative starting layouts |
| [packing_engine/analysis](../packing_engine/analysis/) | Campaign summaries, comparisons and diagnostics |
| [tests](../tests/) | Geometry, solver behavior, data integrity and scheduling tests |

## Run the tests

Use a fresh Python 3.11+ environment on macOS or Linux. The scheduler uses POSIX resource limits and process inspection. The raster tests use Pillow and OpenCV.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[image-seeds]'
python -m unittest discover -s tests
python -m scripts.verify
```

[CI](../.github/workflows/checks.yml) checks geometry and both replay plans before installing the test dependencies. To regenerate the documentation from the saved evidence, run `python -m scripts.results` and `python -m scripts.figure`. The results table uses PNG previews linked to the full SVG diagrams. After changing a diagram, refresh these previews with `python -m scripts.results --thumbnails` using `rsvg-convert` from librsvg. The previews ship with the repository.

Run `python -m scripts.gallery` to rebuild the six gallery pages and the 41 diagrams backed by public coordinates. It retains the other 557 diagrams as static illustrations. Regenerating those requires the original study directory with its full results table and layouts. With that archive available, use `python -m scripts.gallery --archive archive/2026-11-01`. The gallery prefers a verified layout over a numerical candidate. Colors illustrate neighborhood counts for equal disks and help distinguish individual pieces in other families. White outlines are drawing strokes, so gaps in the diagrams cannot establish feasibility.

## Read the evidence

- [bounds.csv](../evidence/bounds.csv) contains 41 exact bounds, dated comparison values, the method used, the original reference URL and the SHA-256 digest of each canonical JSON layout. The digest uses sorted keys and compact separators. Keep decimals as strings or rational numbers.
- [witnesses](../evidence/witnesses/) contains the coordinates used to verify every row. The [integer checker](../packing_engine/independent_circle_checker.py) takes an explicit disk count from the case ID. The [rational checker](../packing_engine/verify.py) handles the other families and provides a second check during numerical replay.
- [screening.csv](../evidence/screening.csv) summarizes 598 problems with their original benchmark dates. Blank fields mean that a stage or certificate was unavailable. The numerical columns can include uncertified candidates. The original source column records the starting benchmark and may differ from the later comparison.
- [trials.csv](../evidence/trials.csv) lists 128 follow-up runs. Pair by stage, case ID and seed. The verification command recalculates paired statistics from the saved endpoints. Only the 41 selected layouts ship with full coordinates.

The solver and verifier files used by the replays have pinned digests. Preserve their original bytes for historical replays. Test a new solver variant separately.

## Scope and sources

The public checkout includes the engine, summary data, 41 explicit layouts and two local search replays. The original scheduler databases, raw downloads, full trial logs and historical report generators' inputs stay outside Git. Campaign-specific modules require those inputs. The documented offline checks and replays are independent of them.

Benchmarks come from [Eckard Specht’s Packomania](https://www.packomania.com/), [Erich Friedman’s Packing Center](https://erich-friedman.github.io/packing/), [The Squares Project](https://squaremath.org/) and [MinMax Arena](https://minmaxarena.com/en/packing-problems). The 1,145-disk search began with a subset of a 1,146-disk layout from [Vidit Patankar’s optimization records](https://github.com/vidigoat/optimization-records). The 1,398-disk search began with Packomania coordinates. The included checkpoints already incorporate both rounds of refinement.
