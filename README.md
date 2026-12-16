# SoftMinZ — Coding Agent & Reasoning Index

SoftMinZ ranks **model–harness–reasoning-level combinations** by **SoftMinZ**, a
nonlinear soft-minimum of standardized benchmark scores, against Artificial Analysis's
published **Coding Agent cost per task**.

## Performance: 4 core benchmarks + optional AA Safety Index toggle

Each scored candidate comes from the primary leaderboard table (`benchmarkRows`) of
the [Artificial Analysis Coding Agent Index v2.1](https://artificialanalysis.ai/agents/coding-agents):

1. [FrontierCode-AA 2.0](https://artificialanalysis.ai/agents/coding-agents) (132 tasks) — harness-specific coding agent score
2. [Terminal-Bench 4.1](https://artificialanalysis.ai/agents/coding-agents) (66 tasks) — harness-specific coding agent score
3. [CritPt v2 (Hard Subset)](https://artificialanalysis.ai/evaluations/critpt-v2) — joined by exact model and reasoning level from AA's Intelligence Index evaluation
4. [AA-Omniscience v1.1](https://artificialanalysis.ai/evaluations/omniscience) — joined by exact model and reasoning level:
   - **Separate rates** (default): **accuracy** and **non-hallucination rate** (`1 − hallucinationRate`), giving **K = 5** core components
   - **Combined Net Score** (toggle): AA's published v1.1 Net Score (`−100` to `100`), replacing the two rates with one component (**K = 4** core components)
5. [AA Safety Index](https://artificialanalysis.ai/evaluations/artificial-analysis-safety-index) (optional 3-way toggle, `0` to `100`):
   - **Not counted** (default): excluded (**K = 5** split / **K = 4** combined)
   - **Counted (`+z`)**: enters SoftMinZ as `+z` so higher Safety Index helps (**K = 6** split / **K = 5** combined)
   - **Inverted (`−z`)**: the negative of its z-score (`−z`) enters SoftMinZ so lower Safety Index / lower refusal helps (**K = 6** split / **K = 5** combined)

**Cross-harness modeling choice:** CritPt v2 (Hard Subset), AA-Omniscience v1.1, and
AA Safety Index are evaluated by Artificial Analysis on standalone model–reasoning
variants rather than inside each coding agent harness. SoftMinZ pairs each candidate's
harness-specific Coding Agent scores with its exact model–reasoning evaluation scores.
Multi-model routers, different dated releases, and cross-effort variants are never joined.

## Single-cohort normalization and SoftMinZ formula

Every one of the **six views** (2 Omniscience modes × 3 Safety Index modes) applies
strict completeness: a candidate must have finite scores on **all K components** of that
view to be scored or enter any normalization pool. Partial profiles are excluded, never
imputed.

All component means ($\mu_b$) and sample standard deviations ($s_b$, using the $N - 1$
denominator) are computed solely over that view's single surviving set of **$N$ complete
model–harness–reasoning candidates** — never from separate Intelligence Index versus
Coding Agent subsets:

```text
z_b  = (x_b − μ_b) / s_b                  (sample SD over the same N complete candidates)
z'_b = −z_b for AA Safety Index in inverted (−z) mode, else z_b
Z    = Σ_(b=1…K) exp(−z'_b)
SoftMinZ = −ln(Z / K)
```

Dividing $Z$ by $K$ takes the mean of the $K$ Boltzmann factors rather than a linear
average of z-scores. Weak dimensions exert greater local influence
($\partial\text{SoftMinZ}/\partial z'_b = \exp(-z'_b)/Z$), rewarding balanced profiles
and discounting weakness. Because toggling AA Safety Index changes both the surviving
complete cohort size $N$ and component count $K$, scores across toggle states are not
directly comparable.

## Cost per task

Cost uses Artificial Analysis's published **Coding Agent Index cost per task**
(`mean.costUsd`) directly — no custom cost formula. As documented in AA's
[Coding Agent benchmarking methodology](https://artificialanalysis.ai/methodology/coding-agents-benchmarking),
this is the average pay-per-token API cost per task across the Coding Agent Index using
provider token pricing and live cache-hit measurements (not consumer plans).

Missing or non-positive costs display as **—**, sort last in cost view, and are excluded
from the log-cost scatter plot and Pareto frontier (never treated as free). Unpriced
candidates remain performance-ranked and selectable in head-to-head comparisons.

## Head-to-head comparison

Each of the six views includes an independent head-to-head comparison panel bound to
that view's exact cohort and components. Choosing Candidate A and Candidate B displays
unrounded cohort z-scores (formatted to 3 decimals) and **Δz = A − B**, plus Mean z,
Worst z, SoftMinZ, and Cost per task. Selecting a pair never recomputes normalization.
The default view (`split-off`) is server-rendered with a working no-JavaScript CSS sort
toggle; Omniscience/Safety mode switching and interactive head-to-head selection use
embedded vanilla JavaScript (`view_controls.js`, `head_to_head.js`) with zero external
dependencies.

## Sources, fail-closed checks, and output

- **Coding Agent Index v2.1** (`/agents/coding-agents` + `/methodology/coding-agents-benchmarking`):
  parses `benchmarkRows` (resolving Next.js RSC path references), verifies unique row
  `id` and `displayLabel`, verifies `indexScore` against weighted eval rewards, and
  checks live methodology version (`v2.1`, FrontierCode-AA 2.0, Terminal-Bench 4.1).
  AA's separate Harness Comparison experiment (`comparisons`, running 13 extra harnesses
  each on only GPT-6 Luna and GLM-5.3-Flash) is excluded so those two models do not
  dominate the z-score pool.
- **Evaluation APIs & cross-checks**: loads AA's full public evaluation endpoints
  (`/api/evaluations/omniscience/models`, `/api/evaluations/critpt-v2-hard/models`,
  `/api/evaluations/artificial-analysis-safety-index/models`, which include models still
  listed in Coding Agents after rotation off `/leaderboards/models`), enforces
  cross-source model-name-to-UUID uniqueness, verifies the algebraic Omniscience Net
  Score formula (`100 * (a - (1 - a) * (1 - n))`) and `safetyIndex == score`, and
  cross-checks by exact UUID against both `/leaderboards/models` and each benchmark's
  SSR `/evaluations/*` page (explicitly selecting the `critpt-v2-hard` block on
  `/evaluations/critpt-v2`). Any mismatch, failed fetch, or unavailable overlap aborts
  generation before modifying `docs/`.
- **Output**: preserves `docs/CNAME` (`softminz.org`) and emits one self-contained
  `docs/index.html` plus six Pareto chart PNGs (`docs/softminz_pareto.png`,
  `docs/softminz_pareto_combined.png`, `docs/softminz_pareto_split-safety-pos.png`,
  `docs/softminz_pareto_combined-safety-pos.png`,
  `docs/softminz_pareto_split-safety-neg.png`,
  `docs/softminz_pareto_combined-safety-neg.png`) and their `data/` mirrors.

## Run and test

Requires Python 3.10+, matplotlib, `head_to_head.js`, and `view_controls.js`. No AA
API key. Node.js is optional for browser-code tests.

```bash
TZ=UTC python3 public_watch.py --fresh
python3 -m unittest -v test_public_watch
node --test test_head_to_head.js test_view_controls.js
```

## Publishing

The [brendangerardlucas/softminz](https://github.com/brendangerardlucas/softminz)
repository publishes GitHub Pages from `main:/docs` at <https://softminz.org/>.

## License

MIT. Benchmark data © Artificial Analysis.
