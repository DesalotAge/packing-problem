"""Editorial publication rubric and references from retained primary metadata.
No numerical score represents mathematical significance or community interest.
"""
from pathlib import Path
import json

def evaluate(row):
    return {
        'mathematical_significance':'A rigorously admissible finite upper bound for an established benchmark; no global optimum or improved infinite family.',
        'improvement_magnitude':{'exact_guaranteed_gap':row['strict_guaranteed_gap'],'exact_guaranteed_relative_gap':row['guaranteed_relative_gap'],'tiny_refinement_flag':row['tiny_relative_gain_flag']},
        'novelty_confidence':'Strict comparison against the strongest compatible reports in the completed final public-source review; source-scope supported, universal priority unproved.' if row.get('final_source_review_clear') else 'Retained-source priority support; final refresh pending.',
        'structural_originality':'No new contact topology or structural theorem established. Do not market local numerical refinement as a new construction family.',
        'reproducibility':'Explicit exact witness, established independent canonical certificate, source comparisons and recorded experiment; deterministic certificate replay is distinct from CPU-limited optimizer replay.',
        'likely_community_interest':'Editorial assessment: relevant to maintainers and researchers of this established packing benchmark; potential for a reproducible multi-instance computational note, not evidence of measured community demand.'}

def bibliography(root):
    root=Path(root);base=root/'results/certified/cci-488-round-1-seed-2727676723/novelty_sources'
    load=lambda p:json.loads(p.read_text())
    vidit_tree=load(base/'vidigoat-optimization-records-tree.json')['sha'];moki_tree=load(base/'moki-tree.json')['sha'];release=load(base/'vidit-release-v1.json');archive=load(root/'catalog/extra_seeds/vidit-manifest.json')
    refs=[
      {'reference':'Eckard Specht, Packomania, circle-packing tables and coordinates (live benchmark collection).','url':'https://www.packomania.com/','version':'Individual HTML/ratio/coordinate snapshots dated2026-11-01; exact SHA256 values and retrieval times in case manifests.','role':'Primary cci/csq/ccin/csqn definitions and bounds; tables are not assumed globally optimal.'},
      {'reference':'Eduardo Basurto, Peter Gurin, Szabolcs Varga and Gerardo Odriozola, Densest packings and accelerated equilibration of hard body systems via out-of-equilibrium replica exchange Monte Carlo method, Computer Physics Communications (2026), article109990.','url':'https://doi.org/10.1016/j.cpc.2025.109990','version':'Supplementary materials1 and2, retained sm1.pdf/mmc2.pdf and text. Original publisher archive1-s2.0-S0010465525004916-mmc1.zip contains nested mmc1.zip→sm1.pdf and mmc2.zip→mmc2.pdf; supplement1 dated6August2025.','role':'Published circular-cavity competitors, density-to-radius interval conversion; other supplement containers are kept separate.'},
      {'reference':'Vidit Patankar, Optimization records, October2026; release v1.0.','url':'https://github.com/vidigoat/optimization-records','version':f"Release published{release['published_at']}; captured Git tree{vidit_tree}; release packings.zip SHA256{archive['archive_sha256']}. A commit SHA was not captured; the Git tree SHA is not mislabeled as a commit. SUMMARY.tsv and every used byte snapshot are content-pinned.",'role':'Pending public Packomania improvements; strongest-source comparisons include these despite older primary tables.'},
      {'reference':'Moki&Julio, Packings of equal circles, spheres and hyperspheres; release v2.6 (2026-09-26), supersession notice2026-10-18.','url':'https://doi.org/10.5281/zenodo.22981305','repository':'https://github.com/Hashirama1337s/moki-julio-circle-packing','version':f'Captured Git tree{moki_tree}; MANIFEST.csv, SUPERSEDED.csv and README content hashes retained. Commit SHA not captured.','role':'Compatible circle-square records and source scope; incompatible dimensions/containers excluded.'},
      {'reference':'GitHub maintainer muellan, AM Packing Benchmarks, public putative/quasi-optimum configuration repository.','url':'https://github.com/muellan/packing','version':'Retained author source manifest records Git tree and hashes; individual retrieval dates are null where not logged rather than invented.','role':'Equal/prescribed-circle tables and original coordinates; canonical radius/side normalizations are explicit.'},
      {'reference':'Lai, Hao, Xiao and Glover, Perturbation-based thresholding search for packing equal circles and spheres, INFORMS Journal on Computing; associated code/data archive.','url':'https://doi.org/10.1287/ijoc.2023.1290','repository':'https://github.com/INFORMSJoC/2022.0004','version':'Data DOI10.1287/ijoc.2023.1290.cd; retained seven PECS source files with full-precision headers and coordinates. The README disagrees on Lai’s initials between prose/BibTeX; initials are not guessed here.','role':'Stronger author precision and source-point-set similarity exclusion for tiny square-container gains.'},
      {'reference':'Frederic Laing, JetPacker, public shape-packing catalogue and JSON layouts.','url':'https://jetpacker.fredfunk.tech/','version':'Retained API category counts, explicit limit10000 queries, schema and source hashes; source advertises numerical verification, not accepted here as exact proof.','role':'Independent public-scope check and non-circle competitors; exact shape normalization is required.'},
      {'reference':'Erich Friedman, Packing Center; Dominoes in Circles and other finite shape-packing tables.','url':'https://erich-friedman.github.io/packing/','version':'Retained full pages, explicit author/date captions and truncated-value intervals; final relevant pages refreshed separately.','role':'Polygon/nonconvex benchmarks and definitions.'},
      {'reference':'MinMax Arena, Packing Problems, public problem definitions and score/benchmark JSON.','url':'https://minmaxarena.com/en/packing-problems','version':'Per-family JSON snapshots retain score precision and external benchmark intervals.','role':'Additional current public comparison; neither user scores nor rounded displays are silently treated as exact optimum proofs.'},
      {'reference':'The Squares Project, squaremath.org and jlevy/squares public witness repository.','url':'https://squaremath.org/','repository':'https://github.com/jlevy/squares','version':'Original catalogue/manifests and supplemental square witness hashes retained.','role':'Large-square benchmark scope; no square-packing record claimed by this run.'}
    ]
    refresh=root/'reports/final_source_refresh/latest.json'
    if refresh.exists():
        for row in load(refresh).get('sources',[]):
            if row.get('final_review_kind')=='bibliographic_commit':
                d=row['final_review_details'];idx=2 if '/vidigoat/'in row['url']else 3
                refs[idx]['version']=('Releasev1.0 published '+release['published_at']+'; packings.zip SHA256 '+archive['archive_sha256']+'. ' if idx==2 else 'Releasev2.6 and2026-10-18 supersession notice retained. ')+'Final commit endpoint pins commit '+d['commit']+', committed '+d['date']+', root tree '+d['tree']+'; raw response SHA256 '+row['sha256']+'.' 
    return refs
