# LLM Index for Scientific Computing

Softminz ranks models by **SoftMinZ**, a soft-minimum of standardized benchmark
scores, against **cost per expensive agentic task**. This version follows the
Artificial Analysis Intelligence Index **v5.0** transition (2026-10-28) and its **v5.0.2**
update (2026-11), in which Terminal-Bench 4.1 replaces Terminal-Bench 4.0.

## Performance: ten z-components from nine benchmarks (default), seven from six (science subset)

The default ranking uses the full AA v5 suite:

1. [Terminal-Bench 4.1](https://artificialanalysis.ai/evaluations/terminalbench-4-1)
2. [FrontierCode 2.0](https://artificialanalysis.ai/evaluations/frontiercode-2-0)
3. [AA-Omniscience v1.1](https://artificialanalysis.ai/evaluations/omniscience):
   **accuracy** and **non-hallucination rate**, two separate components
4. [HLE-Diamond](https://artificialanalysis.ai/evaluations/hle-diamond)
5. [CritPt v2 (Hard Subset)](https://artificialanalysis.ai/evaluations/critpt-v2)
6. [Terminal-Bench-Science 0.1](https://artificialanalysis.ai/evaluations/terminal-bench-science)
7. [AA-Briefcase v1.1](https://artificialanalysis.ai/evaluations/aa-briefcase): Elo-style rating
8. [AutomationBench-AA](https://artificialanalysis.ai/evaluations/automationbench-aa): partial score
9. [GDP.pdf](https://artificialanalysis.ai/evaluations/gdp-pdf): all-pass rate

The benchmark toggle switches between the all-benchmarks ranking and the
**science subset** (items 1–6 above). A separate Omniscience toggle defaults to
**separate** accuracy and non-hallucination rate (1 minus AA's hallucination
rate), or replaces both with AA's published v1.1 **Net Score** (−100 to 100).
The all-benchmarks battery has ten separate or nine combined components; the
science battery has seven separate or six combined components. The Net Score is
not reconstructed from rates and never comes from the legacy v1 field.

Each of the four views has its own strict complete cohort: a model must have a
finite score on every component in that view to be ranked or contribute to its
normalization. Each component uses that cohort's sample standard deviation
(n − 1). With n equal to that view's component count:

```text
z_b = (score_b − cohort_mean_b) / cohort_sample_SD_b
Z = Σ_(i=1…n) exp(−z_i)
SoftMinZ = −ln(Z / n)
```

Each component contributes one Boltzmann factor to the partition sum; dividing
by the component count takes their **mean** before the negative logarithm. This is **not a
linear weighted average of z-scores**. Its local influence is
∂SoftMinZ/∂z_i = exp(−z_i)/Z, so weak dimensions exert more influence.
AA’s 10% accuracy / 5% non-hallucination weighting is not copied into the separate mode.
SoftMinZ lies between a model’s worst and mean z-score; it rewards balanced
performance and discounts weakness. Partial profiles are excluded, never imputed.
Tiny cohorts or zero-variance required dimensions abort before output replacement.

This replaces the previous battery: original HLE, original CritPt, SciCode, AA-LCR
are no longer used. The current v1.1 non-hallucination rate is explicitly included. Older versions
(FrontierCode 1.x, AA-Omniscience v1, original HLE/CritPt) and full CritPt v2 cannot
fill missing measurements for the named versions or hard subset. **Scores and ranks
across different batteries, modes or cohorts are not directly comparable.** AnalystAgent
remains watch-only, never silently added to a battery.

## Head-to-head comparison

Below the ranking tables in each view, choose **Model A** and **Model B** to compare every
scored model, including those without a published cost. Each view's panel shows both
models’ component z-scores for that view’s battery — ten or nine in the
all-benchmarks view, seven or six in the science view — and **Δz = A − B**: positive favors A,
negative favors B. Swap models to reverse the comparison; selecting the same model gives
zero deltas. Native labeled selectors support keyboard navigation.

Each comparison uses the **same complete-cohort normalization as its view's
ranking**.
Selecting a pair never recomputes its z-scores. Deltas use full-precision z-scores
before formatting to three decimals, not subtraction of rounded display values.
Near-zero differences can display as zero; these are SD units, not significance
tests. Mean z, worst z, SoftMinZ and published cost are summarized below.

The default is GPT-6.2 Astra High versus Claude Opus 5.5 Max when available, otherwise
two ranked models. The default table is server-rendered and readable without
JavaScript; changing selections requires JavaScript. All data and vanilla browser
code are embedded in the single generated HTML page: no dependencies, backend
comparison endpoint or selection-time network requests. Without JavaScript the
split-mode default comparison remains readable; the split benchmark and sort
links work individually, but changing one can reset the other because they share
a URL hash. Combined mode and independent controls require JavaScript.

## Cost: expensive workloads, same formula

Cost is a separate subset, fixed across models:

| Workload | v5 II weight* | Tasks* |
|---|---:|---:|
| AA-Briefcase v1.1 | 15% | 91 |
| Terminal-Bench 4.1 | 10% | 66 |
| FrontierCode 2.0 | 15% | 132 |
| Terminal-Bench-Science 0.1 | 15% | 70 |

*Current values from the [AA methodology table](https://artificialanalysis.ai/methodology/intelligence-benchmarking),
not runtime fallbacks. The generator parses weights and task counts for each run.
Today the four workloads total **359 tasks**.

These are the clear high-cost, long-running agentic workloads in the published v5
data. AA-Omniscience and HLE-Diamond have large numbers of cheap questions and are
excluded from this cost average. GDP.pdf, AutomationBench-AA and CritPt v2 (Hard
Subset) also have substantially lower typical per-task costs and are excluded.
Performance membership and cost membership are intentionally independent.
GDPval-AA and AA-LCR have left the v5 Intelligence Index, so their old weights are
not reused.

Retain the original cost calculation, using only AA’s published per-benchmark data:

```text
C_b = weightedCostPerTask_b / live_II_weight_b
C_task = Σ_b(C_b × task_count_b) / Σ_b(task_count_b)
         b ranges over the same four expensive workloads for every model
```

Task counts, **not II weights**, weight the final workload average. Repeats are not
multiplied into task counts: the inputs are already AA’s reported per-task costs.
No costs are inferred from token prices, another model, another reasoning level,
free tiers or added vendor discounts. AA’s published cache-hit and pricing
assumptions are retained; these are not cache-free estimates.

All **nine current v5 cost components**, including excluded cheap evaluations, must
be present and sum to the model’s published aggregate cost before its four-workload
price is accepted. A missing/invalid/nonpositive complete price is shown as **—**,
not zero. This positivity check applies to the complete four-workload average;
a literal zero in an individual published component is retained if that average
is positive. Unpriced models can still be performance-ranked but do not enter the
log-cost plot or Pareto frontier. The generated page reports actual priced coverage.

## Sources, checks and output

- Primary score data: [AA model leaderboard](https://artificialanalysis.ai/leaderboards/models)
  (nested slug-keyed scores; scoped per-evaluation `initialModels` payloads on evaluation pages).
- Model identity: since November 2026 the leaderboard identifies each reasoning-effort
  variant by AA's UUID model `id`; `release.slug` is shared by all variants of a release.
  Every join (evaluation-page cross-checks, cost splits from `/models/<release.slug>`
  pages) uses the exact `id`, never the shared release slug. Duplicate or missing ids,
  or an id published with two different variant slugs, abort generation.
- Each battery field and the headline Intelligence Index are checked against
  overlapping evaluation-page values, using JSON-LD or the page’s own payload.
  Mismatches, failed checks and unavailable required comparisons abort generation.
- Weights/task counts must match the current v5 methodology schema, be positive,
  and have weights summing to one. No stale-weight fallback.
- Preserve `docs/CNAME` (`softminz.org`). Publish one self-contained HTML page with
  embedded charts and eight ranking tables (two benchmark sets × two metric modes ×
  two sorts), plus identical PNGs for the four charts.

## Run and test

Generation requires Python 3.10+, matplotlib and the bundled `head_to_head.js`
and `view_controls.js` sources. No AA API key. Node.js is optional for browser-code tests.

```bash
TZ=UTC python3 public_watch.py --fresh
python3 -m unittest -v test_public_watch
node --test test_head_to_head.js test_view_controls.js
```

`--fresh` bypasses every source cache. Without it, the scrape cache in `data/` has
a maximum age of 12 hours. Outputs are `docs/index.html`,
`docs/softminz_pareto.png`, `docs/softminz_pareto_science.png`,
`docs/softminz_pareto_all-combined.png`, `docs/softminz_pareto_sci-combined.png`
and their `data/` mirrors.

## Publishing

The existing [brendangerardlucas/softminz](https://github.com/brendangerardlucas/softminz)
repository publishes GitHub Pages from `main:/docs` at <https://softminz.org/>.
Review only intended changes, pass tests/source/cost/artifact checks, push normally,
and verify the deployment at the exact pushed SHA plus the live page/chart/toggles.
A successful push alone is not deployment verification.

## License

MIT. Benchmark data © Artificial Analysis.
