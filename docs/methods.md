# From a numerical layout to a verified bound

![Three examples at different scales](packings.svg)

## Geometry

For unit disks with centers $p_i$ in a disk of radius $R$ centered at the origin, minimize $R$ subject to

$$
R \ge 1, \qquad \|p_i\|^2 \le (R-1)^2, \qquad
\|p_i-p_j\|^2 \ge 4 \quad (i<j).
$$

Touching is allowed. At 1,398 disks there are 2,797 unknowns and 976,503 pair constraints. One arrangement satisfying all these inequalities suffices to prove an upper bound on the minimum radius. Proving optimality would also require a matching lower bound.

For unequal disks, the pair threshold is $(r_i+r_j)^2$ and the wall threshold is $(R-r_i)^2$, with $R\ge r_i$. A square of side $L$ requires each coordinate of center $i$ to lie in $[r_i,L-r_i]$. Each domino is a rigid rectangle with sides 1 and 2.

## Search

1. **Initialize.** Use public coordinates where available. Other cases start from simple constructions or estimates extracted from published diagrams. The two replayable runs start from the best layouts saved by an earlier round.
2. **Rearrange.** Alternate compression, local contact changes, boundary moves, simulated annealing and removal followed by reinsertion. A short L-BFGS-B solve penalizes squared penetrations and wall violations.
3. **Tighten.** A sparse linear program moves centers along linearized contact constraints while decreasing the enclosing radius. Tangent planes can underestimate the curved wall. The solver repairs each candidate and tests 13 step fractions from 1 down to 1/4096. It keeps the best actual improvement.
4. **Adapt.** Compare the repaired improvement with the prediction at the chosen step. The adaptive variant typically halves its displacement limit after an unsuccessful move and increases it by a factor of 1.5 after a sufficiently accurate, long step. [Exact update rules](../packing_engine/local_solver_v2.py)
5. **Verify.** Convert finite decimal coordinates to a common integer grid or rational numbers. The checker compares squared distances without floating-point tolerances. For dominoes, it checks exact rotations, containment of every corner and a separating axis for each pair.

The polygon experiments also varied rotation and translation together using [SLSQP](../packing_engine/nonlinear_polygons.py). The disk and polygon searches use different geometric constraints.

## Experiments

Both stages ran on **November 1, 2026**. The main scheduler ran from 04:05 to 07:27 UTC. The follow-up workers ran from 08:42 to 09:28 UTC. The December 26 comparison uses the November coordinates throughout. We kept the December reproduction runs separate.

The [screening table](../evidence/screening.csv) covers 598 cases. The initial round screened 589, followed by nine L-shaped containers. The second round selected 150 cases for longer searches. Another 273 formula evaluations are excluded from these counts.

| Family | Cases |
| --- | ---: |
| Equal disks in a circle | 90 |
| Equal disks in a square | 60 |
| Prescribed or variable disk radii | 119 |
| Regular polygons | 180 |
| Other shapes, including dominoes and L-trominoes | 89 |
| Squares in a square | 60 |

The follow-up study used [128 local searches](../evidence/trials.csv) on ten disk counts. It profiled the solver in 16 runs and tested four variants in 48 runs. Only adaptive step control advanced to confirmation. Neither extra linear cleanup nor a milder compression target justified further testing.

**Confirmation.** Six counts were held out from tuning. Each had four seeds and two solvers with the same starting layout and 300 CPU seconds per run. The adaptive solver finished with a smaller certified radius in 16 pairs, tied in eight and lost none. Eight wins exceeded a relative difference of 0.0000000001. The wins came from four counts, with ties at 724 and 825. The largest gain at 1,398 came from one seed.

**Replication.** Eight additional pairs at 1,145 disks used 180 CPU seconds per run. The adaptive solver won six and lost two. Both solvers found a large improvement in seven runs each. The limited sample and selection of cases from earlier experiments restrict how far these results generalize.

The [comparison table](results.md) uses each case's best saved bound across both studies. A comparison with a public table answers a different question from the paired comparison between two solvers.
