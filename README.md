# Packing Discovery Engine

How small can a circle be and still hold **1,398 disks of radius 1**? The disks can touch, but none may overlap or cross the boundary. We found a layout that fits inside a circle of radius **40.025744**.

This was one of [598 packing problems](docs/gallery/README.md) we studied with AI assistance. AI helped design experiments, write the search algorithms and build independent checks. **Both search rounds and all 128 follow-up runs took place on November 1, 2026.**

Link to the chat: https://chatgpt.com/s/cx_6b32027783dc8191b8141cb0e5bdea11

## Results

On **December 26, 2026**, 55 days later, we compared the November layouts with the published bounds. **23 of 41 shortlisted layouts** still fit in smaller containers than [Packomania](https://www.packomania.com/) listed.

The largest relative improvements were for equal disks in a circle. The table shows how much smaller the enclosing radius was than the [published value](https://www.packomania.com/cci/txt/ratio.txt) for the same number of disks.

| Disks | Our radius · Nov 1 | Packomania · Dec 26 | Radius saved | Reduction |
| ---: | ---: | ---: | ---: | ---: |
| 1,398 | [40.025743737698114](evidence/witnesses/cci-1398.json) | 40.0302785932 | **0.004534856** | **0.01133%** |
| 1,145 | [36.261216598916931](evidence/witnesses/cci-1145.json) | 36.2638525400 | **0.002635941** | **0.00727%** |

| 1,398 disks | 1,145 disks |
| :---: | :---: |
| [![Layout of 1,398 unit disks](docs/gallery/images/cci-1398.svg)](docs/gallery/images/cci-1398.svg) | [![Layout of 1,145 unit disks](docs/gallery/images/cci-1145.svg)](docs/gallery/images/cci-1145.svg) |

Blue disks have six neighbors within 2.02 units of their centers. Orange disks have fewer. The curved wall breaks up the regular rows visible in the middle.

- **10** layouts improved the radius for equal disks in a circle, including the two above.
- **13** other disk layouts improved the published size by less than one part per billion.
- **17** layouts were larger than the published bounds. For **16 dominoes**, the published radius had too few digits to decide.

[See all 41 comparisons with diagrams](docs/results.md) · [Download the table](evidence/bounds.csv)

## Explore the 598 problems

Select a family to see every layout. The gallery distinguishes **86 certified packings** from **512 numerical candidates** that may still have small overlaps.

| [Disks in a circle · 90](docs/gallery/circle.md) | [Disks in a square · 60](docs/gallery/square.md) | [Unequal disks · 119](docs/gallery/radii.md) |
| :---: | :---: | :---: |
| [![100 unit disks in a circle](docs/gallery/images/cci-100.svg)](docs/gallery/circle.md) | [![308 unit disks in a square](docs/gallery/images/csq-308.svg)](docs/gallery/square.md) | [![Disks of radii 1 through 28](docs/gallery/images/csqn-28.svg)](docs/gallery/radii.md) |
| **[Regular polygons · 180](docs/gallery/polygons.md)** | **[Other shapes · 89](docs/gallery/shapes.md)** | **[Squares in a square · 60](docs/gallery/squares.md)** |
| [![10 pentagons in a circle](docs/gallery/images/pen-in-cir-10.svg)](docs/gallery/polygons.md) | [![16 dominoes in a circle](docs/gallery/images/dom-in-cir-16.svg)](docs/gallery/shapes.md) | [![175 squares with two tilted groups](docs/gallery/images/squares-175.svg)](docs/gallery/squares.md) |

## How the search works

1. **Start with a layout.** Use published coordinates when available. Otherwise, construct an initial arrangement or estimate positions from a diagram.
2. **Rearrange the pieces.** Simulated annealing lets the search explore less compact layouts temporarily. L-BFGS-B then reduces overlaps. For polygons, the solver can also change the angles.
3. **Tighten the packing.** A linear program proposes small moves for many disks at once. The solver tests shorter steps, repairs overlaps and adjusts the next step limit based on the actual gain.
4. **Check the geometry.** An independent verifier uses exact arithmetic. For 1,398 disks, it checks all **976,503 pairs** and verifies that every disk stays inside the circle.

In 24 paired trials with equal CPU budgets, adaptive steps produced **16 smaller radii and 8 ties**. A separate eight-pair test at 1,145 disks yielded six wins and two losses. [Experiment design and limitations](docs/methods.md)

## Verify a result

Run from the repository root with Python 3.11+ and the standard library. The first command checks one packing. The second checks all 41.

```sh
python3 -m scripts.verify cci-1398
python3 -m scripts.verify
```

Each verified layout proves an upper bound on the smallest possible container. Whether a tighter packing exists remains open.

[Repeat a search](experiments/README.md) · [Code and tests](docs/development.md) · [Screening data](evidence/screening.csv)
