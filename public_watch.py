#!/usr/bin/env python3
"""SoftMinZ public model-value watch — one script, one webpage.

Scrapes Artificial Analysis (free, no key), z-scores ten components
from nine benchmarks for the default all-benchmarks battery plus seven
components from six benchmarks for the science-subset battery, computes the SoftMinZ
index (a soft-minimum of the z-scores over the fully-benched cohort),
prices each model with an agentic-workload cost per task derived from raw
AA cost data, draws the SoftMinZ-vs-cost Pareto frontier, and emits a
single self-contained docs/index.html for GitHub Pages.

Published AA costs and its cache/pricing assumptions only; no added discounts or free-tier substitutions.

SOFTMINZ
--------
Every battery benchmark is z-scored across the same strictly complete cohort.
SoftMinZ is the negative natural log of the mean of e^{-z}:

    SoftMinZ = -ln[ (1/n) * sum_b exp(-z_b) ]

a smooth soft-minimum of the z-scores: min(z) <= SoftMinZ <= mean(z),
with SoftMinZ ~= mean(z) - Var(z)/2 to leading order. Balanced profiles
are rewarded; lopsided ones are discounted. Only fully-benched models are
scored, so n is the same battery size for every model.

COST PER TASK
-------------
Artificial Analysis publishes a per-benchmark "weighted cost per task"
for the benchmarks in its Intelligence Index (per-model split embedded
in public model-page payloads; the leaderboard payload
carries only the aggregate total, used here as a cross-check). We divide
each weighted cost by the benchmark's Intelligence Index weight to recover
the unweighted cost, then average over four expensive agentic workloads
(AA-Briefcase v1.1, Terminal-Bench 4.1, FrontierCode 2.0, and
Terminal-Bench-Science 0.1), weighted by task count:

    C_task = sum_b C_b * T_b / sum_b T_b
"""
import argparse
import base64
import collections
import datetime
import html as htmllib
import json
import math
import pathlib
import re
import statistics
import sys
import time
import urllib.request

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter

HERE = pathlib.Path(__file__).resolve().parent
DATA = HERE / 'data'
DOCS = HERE / 'docs'
TODAY = datetime.date.today().isoformat()
UA = {'User-Agent': 'Mozilla/5.0 (compatible; softminz-watch/1.0)'}
BASE = 'https://artificialanalysis.ai/evaluations/'
II_METHOD_URL = 'https://artificialanalysis.ai/methodology/intelligence-benchmarking'
REPO_URL = 'https://github.com/brendangerardlucas/softminz'

# AA Intelligence Index v5.0 scientific-computing subset (2026-10-28).
# v5.0.2 (2026-11): Terminal-Bench 4.1 replaces 4.0 (same 66 tasks, stricter verifiers).
# Never backfill a versioned benchmark with an older evaluation.
BATTERY = ['terminalbench_v41', 'frontiercode_v20', 'omniscience_v11_accuracy',
           'omniscience_v11_non_hallucination', 'hle_diamond',
           'critpt_v2_hard', 'terminalbench_science']
# STRICT COMPLETENESS: partial profiles neither score nor enter any z-pool.
BENCH_LABEL = {
    'terminalbench_v41': 'Terminal-Bench 4.1',
    'frontiercode_v20': 'FrontierCode 2.0',
    'omniscience_v11_accuracy': 'AA-Omniscience v1.1 — Accuracy',
    'omniscience_v11_non_hallucination': 'AA-Omniscience v1.1 — Non-hallucination',
    'omniscience_v11_combined': 'AA-Omniscience v1.1 — Net Score (combined)',
    'hle_diamond': 'HLE-Diamond',
    'critpt_v2_hard': 'CritPt v2 (Hard Subset)',
    'terminalbench_science': 'Terminal-Bench-Science 0.1',
    'briefcaseElo': 'AA-Briefcase v1.1',
    'automationBenchPartialScore': 'AutomationBench-AA',
    'gdpPdfAllPass': 'GDP.pdf',
}
BENCH_URL = {
    'terminalbench_v41': BASE + 'terminalbench-4-1',
    'frontiercode_v20': BASE + 'frontiercode-2-0',
    'omniscience_v11_accuracy': BASE + 'omniscience',
    'omniscience_v11_non_hallucination': BASE + 'omniscience',
    'omniscience_v11_combined': BASE + 'omniscience',
    'hle_diamond': BASE + 'hle-diamond',
    'critpt_v2_hard': BASE + 'critpt-v2',
    'terminalbench_science': BASE + 'terminal-bench-science',
    'briefcaseElo': BASE + 'aa-briefcase',
    'automationBenchPartialScore': BASE + 'automationbench-aa',
    'gdpPdfAllPass': BASE + 'gdp-pdf',
}
FIELD_MAP = {
    'terminalbench_v41': 'terminalBench41',
    'frontiercode_v20': 'frontierCode20',
    'omniscience_v11_accuracy': 'omniscienceAccuracy',
    'omniscience_v11_non_hallucination': 'omniscienceNonHallucination',
    'omniscience_v11_combined': 'omniscience',
    'hle_diamond': 'hleDiamond',
    'critpt_v2_hard': 'critptAgenticHard',
    'terminalbench_science': 'terminalBenchScience',
    'briefcaseElo': 'briefcaseElo',
    'automationBenchPartialScore': 'automationBenchPartialScore',
    'gdpPdfAllPass': 'gdpPdfAllPass',
    'intelligence_index': 'intelligenceIndex',
    'analystAgent': 'analystAgent',  # watch-only, never a scoring dimension
}
# Primary data source: the /leaderboards/models page embeds the COMPLETE
# leaderboard model dataset (every available battery field) in its
# Next.js flight payload. As of 2026-08-18 the individual /evaluations/*
# pages only embed the top ~30 records plus name stubs for the rest, so
# scraping them per-page no longer yields the full field. As of 2026-09-10
# the leaderboard's intelligenceIndexCostPerTask is only an aggregate
# total — the per-benchmark cost split comes from a /models carrier page
# (_fetch_cost_breakdown below).
MODELS_PAGE = 'https://artificialanalysis.ai/leaderboards/models'
MODELS_DIR = 'https://artificialanalysis.ai/models/'


def aggregate_cost(record):
    value = record.get('intelligenceIndexCostPerTask')
    if is_number(value):
        return value
    if isinstance(value, dict) and isinstance(value.get('cost'), dict):
        value = value['cost'].get('total')
        return value if is_number(value) else None
    return None


def _merge_slug_map(dst, src):
    """Merge AA-published {model id: per-variant slug} pairs, failing closed on drift.

    An id that maps to two slugs, or a slug claimed by two ids, means the source
    identity semantics changed; joining through such a map could pair a score
    with the wrong reasoning-effort variant.
    """
    taken = {slug: mid for mid, slug in dst.items()}
    for mid, slug in src.items():
        if dst.get(mid, slug) != slug:
            raise ValueError(f'model id {mid} published as both {dst[mid]} and {slug}')
        if taken.get(slug, mid) != mid:
            raise ValueError(f'variant slug {slug} published for two model ids')
        dst[mid] = slug
        taken[slug] = mid
    return dst


def _rekey_by_id(truth, id2slug):
    """Translate slug-keyed source rows to model ids; unmappable rows are dropped."""
    slug2id = {slug: mid for mid, slug in id2slug.items()}
    return {slug2id[s]: v for s, v in truth.items() if s in slug2id}


def _records_by_id(records):
    """{model id: record} for slug-keyed page records that publish an AA model id."""
    return {r['id']: r for r in records.values() if isinstance(r.get('id'), str) and r['id']}


def _fetch_cost_breakdown(records, max_age_h=12):
    """Merge exact-id v5 splits and require coverage of all published totals.

    AA 2026-11: leaderboard records carry a UUID ``id`` and a ``release.slug``
    shared by every reasoning-effort variant, not a per-variant slug. Each
    ``/models/<release.slug>`` page lists every variant of that release with its
    per-variant slug, id and complete v5 split. Splits are joined only by exact
    id, so a split is never copied to a sibling effort variant.

    Returns ({id: split}, source description, {id: per-variant slug}).
    """
    wanted = {mid for mid, r in records.items() if aggregate_cost(r) is not None}
    release_of = {mid: r['release']['slug'] for mid, r in records.items()}
    merged, slugs, pages, errors = {}, {}, [], []

    def read_release(release):
        path = DATA / f'model-cost-{release}.html'
        own = {mid for mid in wanted if release_of[mid] == release}

        def parse(age):
            page = _records_by_id(extract_records(flight(fetch(MODELS_DIR + release, path, age))))
            return page, {mid: split for mid, rec in page.items()
                          if (split := extract_cost_split(rec)) is not None}
        page, splits = parse(max_age_h)
        # A cached page can predate a newly listed variant or v5 component.
        if max_age_h > 0 and not own <= set(splits):
            page, splits = parse(0)
        _merge_slug_map(slugs, {mid: rec['slug'] for mid, rec in page.items()})
        for mid, split in splits.items():
            if mid in merged and any(abs(split[k] - merged[mid][k]) > 1e-6
                                     for k in II_BENCHMARK_SLUGS):
                raise ValueError(f'conflicting cost splits for {mid}')
            expected = aggregate_cost(records.get(mid, {}))
            if expected is not None and abs(sum(split.values()) - expected) > 1e-6:
                raise ValueError(f'cost split disagrees with leaderboard total for {mid}')
            merged[mid] = split
        if splits:
            pages.append(release)

    for release in sorted({release_of[mid] for mid in wanted}):
        # Release pages also embed other models' records; skip releases already covered.
        if {mid for mid in wanted if release_of[mid] == release} <= set(merged):
            continue
        try:
            read_release(release)
        except ValueError as exc:
            raise SystemExit(f'FATAL: invalid v5 cost source: {exc}') from exc
        except Exception as exc:
            errors.append(f'{release}: {exc}')
        time.sleep(0.25)
    missing = wanted - set(merged)
    if not merged or missing:
        names = sorted(f'{records[mid].get("name", mid)} ({mid})' for mid in missing)
        detail = f'missing published splits: {", ".join(names)}' if missing else 'no complete v5 splits'
        raise SystemExit(f'FATAL: {detail}; refusing incomplete cost coverage ({"; ".join(errors)}).')
    return merged, f'{len(pages)} release pages', slugs

# Per-evaluation pages cross-check the leaderboard scrape using JSON-LD
# score rows or, when absent, their model payloads:
# page slug -> (payload field, JSON-LD label).
PAGES = {
    'terminalbench-4-1': ('terminalbench_v41', 'Terminal-Bench 4.1'),
    'frontiercode-2-0': ('frontiercode_v20', 'FrontierCode 2.0'),
    'omniscience': [
        ('omniscience_v11_accuracy', 'AA-Omniscience v1.1 Accuracy'),
        ('omniscience_v11_non_hallucination', 'AA-Omniscience v1.1 Non-Hallucination Rate'),
        ('omniscience_v11_combined', 'AA-Omniscience v1.1: Net'),
    ],
    'hle-diamond': ('hle_diamond', 'HLE-Diamond'),
    'critpt-v2': ('critpt_v2_hard', 'CritPt v2 (Hard Subset)'),
    'terminal-bench-science': ('terminalbench_science', 'Terminal-Bench-Science 0.1'),
    'aa-briefcase': ('briefcaseElo', 'AA-Briefcase'),
    'automationbench-aa': ('automationBenchPartialScore', 'AutomationBench-AA'),
    'gdp-pdf': ('gdpPdfAllPass', 'GDP.pdf'),
    'artificial-analysis-intelligence-index': ('intelligence_index', 'Intelligence Index'),
}
# Multi-evaluation pages (e.g. /evaluations/critpt-v2 carries both full critpt-v2
# and critpt-v2-hard initialModels blocks) require selecting the exact block slug.
EVAL_BLOCK_SLUG = {
    'critpt-v2': 'critpt-v2-hard',
}

# Fixed identity of the expensive-workload cost subset, not per-model selection.
II_COST_SLUGS = {'aa-briefcase', 'terminalbench-4-1', 'frontiercode-2-0',
                 'terminal-bench-science'}
# All nine components are required for the aggregate cost cross-check.
II_TABLE_NAMES = {
    'AA-Briefcase v1.1': 'aa-briefcase',
    'AutomationBench-AA': 'automationbench-aa',
    'GDP.pdf': 'gdp-pdf',
    'FrontierCode 2.0': 'frontiercode-2-0',
    'FrontierCode-AA 2.0': 'frontiercode-2-0',
    'Terminal-Bench 4.1': 'terminalbench-4-1',
    'Terminal-Bench-Science 0.1': 'terminal-bench-science',
    'CritPt v2 (Hard Subset)': 'critpt-v2-hard',
    'AA-Omniscience v1.1': 'omniscience',
    'HLE-Diamond': 'hle-diamond',
}
II_BENCHMARK_SLUGS = set(II_TABLE_NAMES.values())
COST_LABEL = {slug: label for label, slug in II_TABLE_NAMES.items()}
COST_SLUG_ALIASES = {}


# ---------------------------------------------------------------------------
# Scraping helpers (AA publishes per-model records inside Next.js flight
# payloads; each model is one nested JSON object, so fields can never leak
# between models. Overlapping evaluation-page scores cross-check the
# leaderboard values; missing comparison data is reported explicitly.)
# ---------------------------------------------------------------------------
def fetch(url, cache_path, max_age_h=12):
    p = pathlib.Path(cache_path)
    if p.exists():
        age = (datetime.datetime.now().timestamp() - p.stat().st_mtime) / 3600
        if age < max_age_h:
            return p.read_text(errors='ignore')
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=180) as r:
        raw = r.read().decode('utf-8', errors='ignore')
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(raw)
    return raw


def flight(raw):
    chunks = re.findall(r'self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)', raw)
    return ''.join(json.loads('"' + c + '"') for c in chunks)


def extract_records(payload):
    """{slug: record_dict} — each model's own nested object from the payload.

    Objects are found by brace-matching outward from each "shortName"
    anchor until one parses as a dict containing 'slug' and 'shortName'.
    Deserialising the whole record makes cross-model field leakage
    structurally impossible. (AA renamed short_name -> shortName in their
    flight payload on 2026-08-18; stub records without scores carry no
    shortName and are skipped automatically.)
    """
    out = {}
    for m in re.finditer(r'"shortName":"', payload):
        j = m.start()
        for _ in range(200):
            j = payload.rfind('{', 0, j)
            if j < 0:
                break
            depth, in_str, esc, end = 0, False, False, None
            cap = min(j + 2_000_000, len(payload))
            for k in range(j, cap):
                c = payload[k]
                if in_str:
                    if esc:
                        esc = False
                    elif c == '\\':
                        esc = True
                    elif c == '"':
                        in_str = False
                    continue
                if c == '"':
                    in_str = True
                elif c == '{':
                    depth += 1
                elif c == '}':
                    depth -= 1
                    if depth == 0:
                        end = k
                        break
            if end is None:
                break
            try:
                obj = json.loads(payload[j:end + 1])
            except Exception:
                continue
            if (isinstance(obj, dict) and 'slug' in obj and 'shortName' in obj
                    and len(obj) >= 10):
                s = obj['slug']
                if s not in out or len(obj) > len(out[s]):
                    out[s] = obj
                break
    return out


def leaderboard_records(payload):
    """{model id: record} from the leaderboard's single ``initialModels`` array.

    AA 2026-11: records are identified by a UUID ``id`` plus ``release.slug``
    (shared by all reasoning-effort variants) and ``suffix``; the per-variant
    top-level ``slug`` is gone. Parse the array itself rather than scanning for
    record-shaped objects, so unrelated page cards cannot leak in. Any identity
    ambiguity fails closed.
    """
    marker = '"initialModels":'
    count = payload.count(marker)
    if count != 1:
        raise ValueError(f'expected one initialModels array, found {count}')
    start = re.compile(r'\s*').match(payload, payload.index(marker) + len(marker)).end()
    models, _ = json.JSONDecoder().raw_decode(payload, start)
    if not isinstance(models, list) or not models:
        raise ValueError('initialModels is empty or not a list')
    out = {}
    for rec in models:
        if not isinstance(rec, dict):
            raise ValueError('non-object leaderboard record')
        mid, release = rec.get('id'), rec.get('release')
        if not isinstance(mid, str) or not mid:
            raise ValueError(f'leaderboard record without model id: {rec.get("name")!r}')
        if not isinstance(release, dict) or not isinstance(release.get('slug'), str) or not release['slug']:
            raise ValueError(f'leaderboard record {mid} without release slug')
        if mid in out:
            raise ValueError(f'duplicate leaderboard model id {mid}')
        out[mid] = rec
    return out


def _initial_model_blocks(payload):
    """Return [(container_slug_or_None, models_list)] for every initialModels block."""
    pattern = re.compile(r'"initialModels"\s*:')
    blocks, pos, decoder = [], 0, json.JSONDecoder()
    while True:
        match = pattern.search(payload, pos)
        if not match:
            break
        idx = match.start()
        j, found = idx, None
        for _ in range(200):
            j = payload.rfind('{', 0, j)
            if j < 0:
                break
            try:
                obj, end = decoder.raw_decode(payload, j)
            except Exception:
                continue
            if isinstance(obj, dict) and 'initialModels' in obj and end > idx:
                found = (obj, end)
                break
        if found is None:
            raise ValueError('unparseable initialModels container')
        obj, end = found
        models = obj['initialModels']
        if not isinstance(models, list):
            raise ValueError('initialModels is not a list')
        slug = obj.get('slug')
        if slug is not None and not isinstance(slug, str):
            raise ValueError('non-string initialModels container slug')
        blocks.append((slug, models))
        pos = end
    return blocks


def evaluation_records(payload, page_slug=None, block_slug=None):
    """Extract ({id: record}, scoped) from an evaluation-page flight payload.

    AA 2026-12: evaluation pages slimmed their records into per-evaluation
    ``initialModels`` containers carrying generic ``score`` (and top-level
    ``accuracy`` / ``hallucinationRate`` on Omniscience). Multi-evaluation pages
    such as ``/evaluations/critpt-v2`` carry separate containers keyed by
    ``slug`` (``critpt-v2`` vs ``critpt-v2-hard``); select only the exact
    requested container and fail closed on missing, duplicate or mismatched
    blocks. Legacy flat payloads without ``initialModels`` fall back to
    ``extract_records`` with ``scoped=False`` so generic ``score`` is never
    accepted from unscoped records.
    """
    blocks = _initial_model_blocks(payload)
    if not blocks:
        return _records_by_id(extract_records(payload)), False
    if block_slug is not None:
        matched = [models for slug, models in blocks if slug == block_slug]
        if len(matched) != 1:
            raise ValueError(f'expected one initialModels block for {block_slug!r}, found {len(matched)}')
        models = matched[0]
    else:
        if len(blocks) != 1:
            raise ValueError(f'expected one initialModels block, found {len(blocks)}')
        container_slug, models = blocks[0]
        if container_slug is not None and page_slug is not None and container_slug != page_slug:
            raise ValueError(f'initialModels container slug {container_slug!r} != {page_slug!r}')
    if not models:
        raise ValueError('evaluation initialModels is empty')
    out = {}
    for rec in models:
        if not isinstance(rec, dict):
            raise ValueError('non-object evaluation record')
        mid, slug = rec.get('id'), rec.get('slug')
        if not isinstance(mid, str) or not mid:
            raise ValueError(f'evaluation record without model id: {rec.get("name")!r}')
        if not isinstance(slug, str) or not slug:
            raise ValueError(f'evaluation record {mid} without variant slug')
        if mid in out:
            raise ValueError(f'duplicate evaluation model id {mid}')
        out[mid] = rec
    return out, True


def jsonld_scores(raw, label):
    """Ground truth {slug: value} from the page's JSON-LD 'X: Score' block."""
    truth = {}
    for b in re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', raw, re.S):
        try:
            d = json.loads(htmllib.unescape(b))
        except Exception:
            continue
        if not isinstance(d, dict) or 'data' not in d:
            continue
        name = str(d.get('name', ''))
        if not name.lower().endswith('score') or label.lower() not in name.lower():
            continue
        for row in d['data']:
            if 'detailsUrl' not in row:
                continue
            nums = [v for k, v in row.items()
                    if k != 'detailsUrl' and isinstance(v, (int, float))]
            if len(nums) == 1:
                truth[row['detailsUrl'].rsplit('/', 1)[-1]] = nums[0]
    return truth


# AA 2026-10-26: leaderboard benchmark values moved into a slug-keyed
# scores object; evaluation pages still carry the legacy flat fields.
SCORE_SLUGS = {
    'terminalBench41': 'terminalbench-4-1',
    'frontierCode20': 'frontiercode-2-0',
    'hleDiamond': 'hle-diamond',
    'critptAgenticHard': 'critpt-v2-hard',
    'terminalBenchScience': 'terminal-bench-science',
    'analystAgent': 'aa-analyst-agent',
    'omniscienceAccuracy': 'omniscience-accuracy',
    'omniscienceNonHallucination': 'omniscience-non-hallucination',
    'briefcaseElo': 'aa-briefcase',
    'automationBenchPartialScore': 'automationbench-aa',
    'gdpPdfAllPass': 'gdp-pdf',
}

# Full AA v5 suite: the seven science components plus the three remaining
# benchmark components. Omniscience still contributes accuracy and
# non-hallucination separately, so nine benchmarks yield ten components.
BATTERY_ALL = BATTERY + ['briefcaseElo', 'automationBenchPartialScore',
                         'gdpPdfAllPass']

def _combined_battery(battery):
    return [component for component in battery if component not in
            ('omniscience_v11_accuracy', 'omniscience_v11_non_hallucination')] + ['omniscience_v11_combined']

BATTERY_COMBINED = _combined_battery(BATTERY)
BATTERY_ALL_COMBINED = _combined_battery(BATTERY_ALL)


def is_number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _score_value(record, key):
    """Read the exact named evaluation; reject booleans/non-finite values."""
    value = record.get(key)
    if not is_number(value) and key != 'omniscience':
        scores = record.get('scores')
        value = scores.get(SCORE_SLUGS.get(key, key)) if isinstance(scores, dict) else None
    # Evaluation pages publish current v1.1 accuracy and hallucination rate
    # directly in this breakdown. Never use omniscienceV1 or its old total.
    components = ('omniscienceAccuracy', 'omniscienceNonHallucination')
    if not is_number(value) and key in components:
        breakdown = record.get('omniscienceBreakdown')
        if isinstance(breakdown, dict):
            if key == 'omniscienceAccuracy':
                value = breakdown.get('accuracy')
            else:
                rate = breakdown.get('hallucinationRate')
                value = 1. - rate if is_number(rate) and 0. <= rate <= 1. else None
    if (not is_number(value) or (key in components and not 0. <= value <= 1.)
            or (key == 'omniscience' and not -100. <= value <= 100.)):
        return None
    return value


def _evaluation_score(record, field, scoped=False):
    """Read a benchmark score from an evaluation-page cross-check record.

    Checks the explicit versioned field first; generic scoped keys (``score``,
    top-level ``accuracy`` / ``hallucinationRate``) are accepted only when
    ``scoped=True`` (parsed from the page's own ``initialModels`` container).
    """
    key = FIELD_MAP[field]
    value = _score_value(record, key)
    if value is not None or not scoped:
        return value
    if key == 'omniscienceAccuracy':
        cand = record.get('accuracy')
        return cand if is_number(cand) and 0. <= cand <= 1. else None
    if key == 'omniscienceNonHallucination':
        rate = record.get('hallucinationRate')
        return 1. - rate if is_number(rate) and 0. <= rate <= 1. else None
    if key == 'omniscience':
        cand = record.get('score')
        return cand if is_number(cand) and -100. <= cand <= 100. else None
    cand = record.get('score')
    return cand if is_number(cand) else None


def validate_omniscience_consistency(records):
    """Cross-check published v1.1 net against accuracy and non-hallucination when present."""
    checked = 0
    for slug, record in records.items():
        net = _score_value(record, 'omniscience')
        accuracy = _score_value(record, 'omniscienceAccuracy')
        nonhallucination = _score_value(record, 'omniscienceNonHallucination')
        if any(value is None for value in (net, accuracy, nonhallucination)):
            continue
        expected = 100. * (accuracy - (1. - accuracy) * (1. - nonhallucination))
        if not math.isclose(net, expected, abs_tol=1e-6, rel_tol=0.):
            raise ValueError(f'AA-Omniscience v1.1 net contradicts components for {slug}')
        checked += 1
    return checked


def extract_cost_split(record):
    """Return an exact v5 split; missing data is unavailable, contradictions fatal."""
    cost = record.get('intelligenceIndexCostPerTask')
    if not isinstance(cost, dict) or not isinstance(cost.get('evaluations'), list):
        return None
    split = {}
    for item in cost['evaluations']:
        if not isinstance(item, dict) or not isinstance(item.get('slug'), str):
            return None
        slug = COST_SLUG_ALIASES.get(item['slug'], item['slug'])
        value = item.get('weightedCostPerTask')
        if slug in split:
            raise ValueError(f'duplicate cost component: {slug}')
        if not is_number(value) or value < 0:
            return None
        split[slug] = value
    if set(split) != II_BENCHMARK_SLUGS:
        return None
    aggregate = cost.get('cost')
    total = aggregate.get('total') if isinstance(aggregate, dict) else None
    if not is_number(total) or total < 0:
        return None
    if not math.isclose(sum(split.values()), total, rel_tol=0., abs_tol=1e-6):
        raise ValueError('v5 cost split disagrees with its carrier aggregate')
    return split


def cost_per_task(weighted, ii_weights):
    """Deweight and task-count-average the same four workloads for every model."""
    total, tasks = 0.0, 0
    for slug in sorted(II_COST_SLUGS):
        cost = weighted.get(slug)
        info = ii_weights.get(slug, {})
        weight, count = info.get('weight'), info.get('tasks')
        if (not is_number(cost) or cost < 0 or not is_number(weight) or weight <= 0
                or type(count) is not int or count <= 0):
            return None
        total += (cost / weight) * count
        tasks += count
    return total / tasks if tasks and total > 0 else None


def scrape(max_age_h=12, ii_weights=None):
    models = collections.defaultdict(dict)
    report = {}
    if not ii_weights:
        raise ValueError('ii_weights is required — call load_ii_benchmarks() first')

    # --- primary scrape: the complete model dataset from /leaderboards/models,
    # keyed by AA's UUID model id (see leaderboard_records).
    try:
        raw = fetch(MODELS_PAGE, DATA / 'leaderboards-models.html', max_age_h)
        records = leaderboard_records(flight(raw))
    except Exception as e:
        report['leaderboards/models'] = f'FAILED: {e}'
        return dict(models), report
    if not records:
        report['leaderboards/models'] = 'FAILED: 0 records extracted'
        return dict(models), report
    net_checked = validate_omniscience_consistency(records)
    if not net_checked:
        raise ValueError('AA-Omniscience v1.1 net consistency check unavailable')
    report['omniscience/net-formula'] = f'validated ({net_checked} leaderboard triples)'

    counts = collections.Counter()
    for s, rec in records.items():
        nm = rec.get('name') or rec.get('shortName') or s
        models[s].setdefault('name', nm)
        for f, key in FIELD_MAP.items():
            v = _score_value(rec, key)
            if isinstance(v, (int, float)):
                models[s][f] = float(v)
                counts[f] += 1
        # leaderboard cost is an II-weighted aggregate, not the
        # per-benchmark split: keep it only as a cross-check of the split
        # fetched below (sum of split must equal the published total).
        total = aggregate_cost(rec)
        if total is not None:
            models[s]['_ii_cost_total'] = total
    # AA public model-page payloads carry per-benchmark splits. Release pages list
    # every variant: require every leaderboard aggregate-bearing model to have its
    # own exact-id validated v5 split.
    costmap, carrier, id2slug = _fetch_cost_breakdown(records, max_age_h)
    n_checked = n_bad = 0
    for s, weighted in costmap.items():
        if s not in models:
            continue
        cost = cost_per_task(weighted, ii_weights)
        if cost is not None:
            models[s]['cost_task'] = cost
            counts['cost_task'] += 1
        exp = models[s].pop('_ii_cost_total', None)
        if exp is not None:
            n_checked += 1
            if abs(sum(weighted.values()) - exp) > 1e-6:
                n_bad += 1
    if n_bad:
        print(f'FATAL: cost split sums disagree with leaderboard totals '
              f'({n_bad}/{n_checked}). Cost semantics drifted — refusing to publish.',
              file=sys.stderr)
        sys.exit(1)
    source_zeros = sum(1 for s, split in costmap.items() if s in models and sum(split.values()) == 0)
    report['models/release pages'] = (f'v5 cost split from {carrier} ({len(costmap)} complete source splits, '
                                       f'{n_checked} leaderboard totals cross-checked, '
                                       f'{counts["cost_task"]} positive leaderboard prices, '
                                       f'{source_zeros} source-zero prices excluded)')
    report['leaderboards/models'] = (
        f'{len(records)} records — '
        + ', '.join(f'{f}:{counts[f]}' for f in FIELD_MAP if counts[f]))

    # --- cross-validation: JSON-LD score rows when available; otherwise
    # the evaluation page's own model payload. AA's JSON-LD now sometimes
    # contains only Dataset metadata, without any numeric score rows.
    # Evaluation-page records publish the same UUID id as the leaderboard, so
    # joins are by exact id; slug-keyed JSON-LD rows are translated through the
    # AA-published id<->slug pairs, never by matching shared release slugs.
    # Mismatches reject that benchmark's values.
    for slug, page_checks in PAGES.items():
        checks = page_checks if isinstance(page_checks, list) else [page_checks]
        def report_key(field):
            return f'{slug}/{field}' if len(checks) > 1 else slug
        try:
            raw = fetch(BASE + slug, DATA / f'{slug}.html', max_age_h)
        except Exception as exc:
            for field, label in checks:
                report[report_key(field)] = f'validation FAILED: {exc}'
            time.sleep(0.5)
            continue
        eval_records = None
        eval_scoped = False
        for field, label in checks:
            key = report_key(field)
            try:
                if eval_records is None:
                    parsed, scoped = evaluation_records(
                        flight(raw), page_slug=slug, block_slug=EVAL_BLOCK_SLUG.get(slug))
                    _merge_slug_map(id2slug, {mid: rec['slug'] for mid, rec in parsed.items()})
                    eval_records, eval_scoped = parsed, scoped
                truth = _rekey_by_id(jsonld_scores(raw, label), id2slug)
                source = 'JSON-LD'
                if not truth:
                    truth = {mid: value for mid, rec in eval_records.items()
                             if (value := _evaluation_score(rec, field, scoped=eval_scoped)) is not None}
                    source = 'evaluation-page payload (JSON-LD score rows unavailable)'
                checked = bad = 0
                for s, exp in truth.items():
                    got = models.get(s, {}).get(field)
                    if got is None:
                        continue
                    checked += 1
                    if abs(got - exp) > 1e-6:
                        bad += 1
                if checked and bad:
                    for s in models:
                        models[s].pop(field, None)
                    report[key] = f'REJECTED ({bad}/{checked} mismatched vs {source})'
                elif not checked:
                    report[key] = 'validation UNAVAILABLE (no overlapping source scores)'
                else:
                    report[key] = f'validated ({checked} checked vs {source})'
            except Exception as exc:
                report[key] = f'validation FAILED: {exc}'
        time.sleep(0.5)
    # Per-variant slugs are kept only where AA publishes them next to the id.
    for mid, variant_slug in id2slug.items():
        if mid in models:
            models[mid]['variant_slug'] = variant_slug
    return dict(models), report


# ---------------------------------------------------------------------------
# Live Intelligence Index weights — parsed from AA's methodology page on
# every run. No hardcoded fallback: if the page is unreachable or its table
# cannot be parsed, the run dies (see load_ii_benchmarks).
# ---------------------------------------------------------------------------
def _td_text(td):
    return htmllib.unescape(re.sub(r'<[^>]+>', '', td)).strip()


def parse_ii_methodology_weights(raw):
    """Parse {slug: {'weight': float, 'tasks': int}} from the methodology
    page HTML (table columns: Evaluation | Questions | ... | Weighting)."""
    weights = {}
    for tr in re.findall(r'<tr[^>]*>(.*?)</tr>', raw, re.S):
        cells = re.findall(r'<td[^>]*>(.*?)</td>', tr, re.S)
        if not cells:
            continue
        texts = [_td_text(c) for c in cells]
        slug = eval_idx = None
        for i, t in enumerate(texts):
            if t in II_TABLE_NAMES:
                slug, eval_idx = II_TABLE_NAMES[t], i
                break
        if slug is None or eval_idx is None or eval_idx + 1 >= len(texts):
            continue
        weight_cell = next((t for t in texts if t.endswith('%')), None)
        if weight_cell is None:
            continue
        m = re.search(r'^(\d[\d,]*)', texts[eval_idx + 1])
        if not m:
            continue
        weights[slug] = {'weight': float(weight_cell.rstrip('%')) / 100.0,
                         'tasks': int(m.group(1).replace(',', ''))}
    return weights


def load_ii_benchmarks(cache_dir, max_age_h=12):
    """Load II weights/task counts live from AA. Returns (dict, source_str).

    No fallback: if the page cannot be fetched or its table parsed, the run
    DIES rather than publish costs computed from stale weights. Requires
    every cost benchmark present with a positive weight."""
    DATA.mkdir(exist_ok=True)
    try:
        raw = fetch(II_METHOD_URL, pathlib.Path(cache_dir) / 'methodology.html', max_age_h)
    except Exception as e:
        print(f'FATAL: could not fetch AA methodology page: {e}', file=sys.stderr)
        sys.exit(1)
    parsed = parse_ii_methodology_weights(raw)
    missing = II_BENCHMARK_SLUGS - set(parsed)
    valid_version = bool(re.search(r'Intelligence Index v5\.0', _td_text(raw)))
    if (not valid_version or missing or set(parsed) != II_BENCHMARK_SLUGS
            or any(not is_number(v['weight']) or v['weight'] <= 0
                   or type(v['tasks']) is not int or v['tasks'] <= 0 for v in parsed.values())
            or not math.isclose(sum(v['weight'] for v in parsed.values()), 1., abs_tol=1e-6)):
        print(f'FATAL: AA methodology table unparseable or incomplete '
              f'(missing: {sorted(missing) or "none"}; parsed {len(parsed)} rows). '
              f'Refusing to publish costs from stale weights.', file=sys.stderr)
        sys.exit(1)
    return parsed, 'live (AA v5.0.2 methodology page, parsed this run)'


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# AA-AnalystAgent watch (user directive 2026-09-05): NOT scored (30-model
# frontier-only coverage; not yet representative). This standing check logs
# coverage every run; the directive is to strongly consider adding it to the
# battery once AA publishes broad evaluation.
# ---------------------------------------------------------------------------
ANALYST_AGENT_WATCH_THRESHOLD = 100


def _watch_analyst_agent(models):
    n = sum(1 for d in models.values() if d.get('analystAgent') is not None)
    total = len(models)
    line = (f'analystAgent watch: {n}/{total} models evaluated '
            f'(threshold {ANALYST_AGENT_WATCH_THRESHOLD})')
    if n >= ANALYST_AGENT_WATCH_THRESHOLD:
        line += ' — THRESHOLD REACHED: strongly consider adding to battery'
    print(line, file=sys.stderr)
    return n


def _tie(row):
    """Tie-break for equal displayed scores: model name, then the stable model key.

    Model keys are AA UUIDs since 2026-11, so ordering ties by key alone would
    look arbitrary; names keep tied rows in the readable order slugs used to give.
    """
    return (str(row.get('name', '')).casefold(), row['slug'])


def zscore_battery(models, battery=BATTERY):
    """Normalize every dimension over the same complete cohort; score all components or none."""
    rows = []
    for slug, d in models.items():
        r = {'slug': slug, 'name': d.get('name', slug), 'variant_slug': d.get('variant_slug')}
        for f in battery:
            r[f] = d.get(f)
        r['cost_task'] = d.get('cost_task')
        r['ii'] = d.get('intelligence_index')
        rows.append(r)

    # z-pools: STRICT — only models with the complete battery contribute
    # to the mean/SD (partial profiles neither receive a score nor move
    # the statistics).
    complete = [r for r in rows if all(is_number(r.get(f)) for f in battery)]
    zstats = {}
    for f in battery:
        vals = [r[f] for r in complete]
        if len(vals) >= 5:
            mu = sum(vals) / len(vals)
            # Sample SD (Bessel-corrected, n-1): the measured field is treated
            # as a sample of the evaluations one actually encounters, so the
            # z-scale estimates the underlying spread rather than describing
            # only today's cohort.
            sd = (sum((v - mu) ** 2 for v in vals) / (len(vals) - 1)) ** 0.5
            if sd > 0:
                zstats[f] = (mu, sd)

    n = len(battery)
    for r in rows:
        r['zscores'] = {}
        for f in battery:
            if is_number(r.get(f)) and f in zstats:
                r['zscores'][f] = (r[f] - zstats[f][0]) / zstats[f][1]
        r['battery_ok'] = all(is_number(r.get(f)) for f in battery)
        if r['battery_ok'] and set(zstats) == set(battery):
            zs = list(r['zscores'].values())
            r['softminz'] = round(-math.log(sum(math.exp(-z) for z in zs) / n), 2)
        else:
            r['softminz'] = None

    ranked = sorted([r for r in rows if r['softminz'] is not None],
                    key=lambda r: (-r['softminz'], *_tie(r)))
    for i, r in enumerate(ranked, 1):
        r['rank'] = i
    return ranked, rows, zstats


def pareto(items, xkey, ykey):
    """Best-in-class per price: no cheaper item has >= y."""
    pts = sorted([r for r in items if r.get(xkey) and r.get(ykey) is not None],
                 key=lambda r: r[xkey])
    front, best = [], -1e9
    for r in pts:
        if r[ykey] > best:
            front.append(r)
            best = r[ykey]
    return front


# ---------------------------------------------------------------------------
# Chart
# ---------------------------------------------------------------------------
def make_chart(ranked, front, out_path):
    pts = [r for r in ranked if r.get('cost_task') and r.get('softminz') is not None]
    fig, ax = plt.subplots(figsize=(11.5, 6.8))
    ax.scatter([r['cost_task'] for r in pts], [r['softminz'] for r in pts],
               s=30, color='#c7d0d9', alpha=0.75, zorder=2,
               label=f'Other models (n={len(pts) - len(front)})')
    fx = [r['cost_task'] for r in front]
    fy = [r['softminz'] for r in front]
    ax.plot(fx, fy, '--', color='#7a8894', lw=1.4, zorder=3, alpha=0.9)
    cmap = plt.get_cmap('turbo')
    marks = ['o', 's', 'D', '^', 'v', 'P', 'X', '*', 'h', '<', '>', 'p']
    for i, r in enumerate(front):
        ax.scatter([r['cost_task']], [r['softminz']],
                   s=132 if marks[i % len(marks)] != '*' else 210,
                   marker=marks[i % len(marks)],
                   color=cmap(0.06 + 0.88 * i / max(len(front) - 1, 1)),
                   edgecolors='white', linewidths=1.0, zorder=5,
                   label=f'{i + 1}. {r["name"][:40]}  (${r["cost_task"]:.3f})')
    ax.set_xscale('log')
    ax.set_xlabel('Agentic cost per task (USD, log scale)')
    ax.set_ylabel(r'SoftMinZ = $-\ln\left[\frac{1}{n}\sum_{b} e^{-z_b}\right]$'
                  ' (soft-min of battery z-scores)')
    ax.set_title('SoftMinZ vs cost per agentic task', fontweight='bold',
                 loc='left', fontsize=12)
    ax.xaxis.set_major_formatter(FuncFormatter(
        lambda v, _: f'${v:g}' if v >= 1 else f'${v:.3f}'.rstrip('0')))
    ax.grid(alpha=0.22)
    ax.legend(loc='center left', bbox_to_anchor=(1.005, 0.5), fontsize=8.2,
              title='Pareto frontier — cheapest first', title_fontsize=8.8,
              frameon=True, framealpha=0.95, borderpad=0.7, labelspacing=0.62)
    fig.tight_layout()
    fig.savefig(out_path, dpi=140, bbox_inches='tight')
    plt.close(fig)


# ---------------------------------------------------------------------------
# Webpage
# ---------------------------------------------------------------------------
CSS = """
:root { --ink:#1c2733; --mut:#5c6b7a; --line:#dde4ea; --accent:#0f2a43; --pareto:#0f6b3a; }
* { box-sizing:border-box; }
[hidden] { display:none !important; }
body { margin:0; color:var(--ink); background:#fbfcfd;
       font:16px/1.65 -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif; }
.wrap { max-width:1080px; margin:0 auto; padding:40px 22px 70px; }
h1 { font-size:1.7rem; margin:0 0 4px; color:var(--accent); }
h2 { font-size:1.25rem; margin:2.2em 0 .5em; color:var(--accent); }
h3 { font-size:1.02rem; margin:1.6em 0 .4em; }
.sub { color:var(--mut); margin:0 0 26px; }
.math { display:block; background:#f2f5f8; border:1px solid var(--line); border-radius:8px;
        padding:14px 18px; margin:12px 0; font-family:'SF Mono',Consolas,Menlo,monospace;
        font-size:15px; overflow-x:auto; text-align:center; }
.plot { width:100%; border:1px solid var(--line); border-radius:10px; margin:14px 0 8px; }
table { border-collapse:collapse; width:100%; font-size:14.5px; }
thead th { position:sticky; top:0; background:var(--accent); color:#fff; text-align:left;
           padding:8px 12px; font-weight:600; }
th.num, td.num { text-align:right; font-variant-numeric:tabular-nums; }
tbody td { padding:6px 12px; border-bottom:1px solid var(--line); }
tbody tr:nth-child(even) { background:#f4f7f9; }
tr.frontier td { font-weight:600; }
tbody tr:hover { background:#eaf1f6; }
.tblwrap { max-height:70vh; overflow:auto; border:1px solid var(--line); border-radius:10px; }
.sortctl { display:flex; align-items:center; gap:14px; margin:6px 0 10px; flex-wrap:wrap; }
.sortctl label { font-weight:600; color:var(--mut); font-size:14px; }
.seg { display:inline-flex; border:1px solid var(--line); border-radius:8px; overflow:hidden; }
.seg a { display:inline-block; border:0; background:#fff; color:var(--ink); padding:7px 16px;
         font-size:15px; font-weight:500; min-height:40px; min-width:110px; text-align:center;
         text-decoration:none; line-height:28px; }
.seg a + a { border-left:1px solid var(--line); }
.seg a.on, .seg a:active { background:var(--accent); color:#fff; font-weight:600; }
/* No-JS ranking toggle: :target swaps which table + button is active.
   Order inside #ranking: anchor spans, then .sortctl, then both tables. */
#rank-smz-anchor, #rank-cost-anchor { position:relative; top:-90px; visibility:hidden; }
#rank-cost-table { display:none; }
#rank-cost-anchor:target ~ #rank-cost-table { display:block; }
#rank-cost-anchor:target ~ #rank-smz-table { display:none; }
#rank-cost-anchor:target ~ .sortctl .seg a[href="#rank-cost-anchor"] { background:var(--accent); color:#fff; font-weight:600; }
#rank-cost-anchor:target ~ .sortctl .seg a[href="#rank-smz-anchor"] { background:#fff; color:var(--ink); font-weight:500; }
#ranknote { color:var(--mut); font-size:13px; }
#rank-cost-anchor:target ~ .sortctl #ranknote { display:none; }
#rank-cost-anchor:target ~ .sortctl #ranknote-cost { display:inline; }
#ranknote-cost { display:none; color:var(--mut); font-size:13px; }
/* No-JS benchmark-set toggle: :target swaps the all-benchmarks view (default)
   with the science-subset view. Order inside #ranking: set anchors, set
   .sortctl, then #view-all and #view-sci. */
#set-all-anchor, #set-sci-anchor { position:relative; top:-90px; visibility:hidden; }
#view-sci { display:none; }
#set-sci-anchor:target ~ #view-sci { display:block; }
#set-sci-anchor:target ~ #view-all { display:none; }
#set-sci-anchor:target ~ .sortctl .seg a[href="#set-sci-anchor"] { background:var(--accent); color:#fff; font-weight:600; }
#set-sci-anchor:target ~ .sortctl .seg a[href="#set-all-anchor"] { background:#fff; color:var(--ink); font-weight:500; }
#setnote-all { color:var(--mut); font-size:13px; }
#setnote-sci { display:none; color:var(--mut); font-size:13px; }
#set-sci-anchor:target ~ .sortctl #setnote-all { display:none; }
#set-sci-anchor:target ~ .sortctl #setnote-sci { display:inline; }
/* Sort toggle inside the all-benchmarks view. Order inside #view-all:
   anchor spans, then .sortctl, then both tables. */
#all9-smz-anchor, #all9-cost-anchor { position:relative; top:-90px; visibility:hidden; }
#all9-cost-table { display:none; }
#all9-cost-anchor:target ~ #all9-cost-table { display:block; }
#all9-cost-anchor:target ~ #all9-smz-table { display:none; }
#all9-cost-anchor:target ~ .sortctl .seg a[href="#all9-cost-anchor"] { background:var(--accent); color:#fff; font-weight:600; }
#all9-cost-anchor:target ~ .sortctl .seg a[href="#all9-smz-anchor"] { background:#fff; color:var(--ink); font-weight:500; }
#all9-note { color:var(--mut); font-size:13px; }
#all9-cost-anchor:target ~ .sortctl #all9-note { display:none; }
#all9-cost-anchor:target ~ .sortctl #all9-note-cost { display:inline; }
#all9-note-cost { display:none; color:var(--mut); font-size:13px; }
.note { color:var(--mut); font-size:13.5px; }
footer { margin-top:48px; padding-top:16px; border-top:1px solid var(--line);
         color:var(--mut); font-size:13.5px; }
code { background:#eef2f6; border-radius:4px; padding:1px 5px; font-size:.92em; }
"""


def esc(s):
    return htmllib.escape(str(s), quote=True)


def fmt_cost(v):
    return '—' if v is None else f'${v:.4f}'


CSS += """
#head-to-head, #head-to-head-all { scroll-margin-top:20px; }
#h2h-controls, #h2h-all-controls { border:0; padding:0; margin:0 0 12px; min-width:0; }
#h2h-controls legend, #h2h-all-controls legend { font-weight:600; margin-bottom:8px; }
.h2h-controls { display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1fr) auto; gap:12px; align-items:end; }
.h2h-controls label { display:block; min-width:0; font-size:14px; font-weight:600; }
.h2h-controls select { display:block; width:100%; max-width:100%; min-width:0; margin-top:5px; padding:10px 8px; min-height:44px; font:inherit; background:white; color:var(--ink); border:1px solid var(--line); border-radius:6px; }
.h2h-controls button { min-height:44px; padding:9px 14px; font:inherit; cursor:pointer; border:1px solid var(--accent); border-radius:6px; background:var(--accent); color:white; }
.h2h-controls :focus-visible { outline:3px solid #2580c5; outline-offset:2px; }
.h2h-wrap { overflow-x:auto; border:1px solid var(--line); border-radius:8px; margin:12px 0; }
.h2h-wrap table { min-width:600px; }
.h2h-wrap caption { text-align:left; padding:9px 12px; font-weight:600; }
.h2h-wrap tbody th { text-align:left; font-weight:500; padding:6px 12px; border-bottom:1px solid var(--line); }
.h2h-positive { color:#096136; font-weight:700; }
.h2h-negative { color:#a12832; font-weight:700; }
.h2h-tie { color:var(--mut); }
@media (max-width:700px) { .h2h-controls { grid-template-columns:minmax(0,1fr); } }
"""


def comparison_data(ranked, battery=BATTERY):
    """Export full-precision ranking-cohort z-scores, never pair-normalize."""
    models = []
    for row in ranked:
        zs = [float(row['zscores'][b]) for b in battery]
        models.append({'slug': str(row['slug']), 'name': str(row['name']), 'z': zs,
                       'mean_z': statistics.mean(zs), 'worst_z': min(zs),
                       'softminz': row['softminz'], 'cost_task': row.get('cost_task')})
    slugs = {m['slug'] for m in models}
    # Preferred pair is named by AA per-variant slug; models are keyed by AA id,
    # so resolve through each row's AA-published variant slug.
    by_variant = {row.get('variant_slug'): str(row['slug']) for row in ranked if row.get('variant_slug')}
    def preferred(variant):
        key = by_variant.get(variant, variant)
        return key if key in slugs else None
    default_a = preferred('gpt-6-2-astra-high') or (models[0]['slug'] if models else None)
    pref_b = preferred('claude-opus-5-5')
    default_b = pref_b if pref_b and pref_b != default_a else next(
        (m['slug'] for m in models if m['slug'] != default_a), default_a)
    return {'cohort_size': len(models), 'generated': TODAY,
            'components': [{'key': b, 'label': BENCH_LABEL[b]} for b in battery],
            'models': models, 'default_a': default_a, 'default_b': default_b}


def _comparison_number(value, signed=False, places=3):
    value = 0. if abs(value) < .5 * 10 ** (-places) else value
    text = f'{value:.{places}f}'.replace('-', '−')
    return ('+' if signed and value > 0 else '') + text


def render_head_to_head(ranked, prefix='h2h', battery=BATTERY,
                          set_label='science', section_id='head-to-head',
                          with_script=True):
    data = comparison_data(ranked, battery)
    p = prefix
    if not data['models']:
        return ''
    by_slug = {m['slug']: m for m in data['models']}
    a, b = by_slug[data['default_a']], by_slug[data['default_b']]
    ordered = sorted(data['models'], key=lambda m: (m['name'].casefold(), m['slug']))
    def options(selected):
        return ''.join(f'<option value="{esc(m["slug"])}"'
                       + (' selected' if m['slug'] == selected else '')
                       + f'>{esc(m["name"])}</option>' for m in ordered)
    rows = []
    for component, az, bz in zip(data['components'], a['z'], b['z']):
        delta = az - bz
        cls = 'h2h-tie' if abs(delta) < .0005 else 'h2h-positive' if delta > 0 else 'h2h-negative'
        winner = 'tie at displayed precision' if cls == 'h2h-tie' else \
            'favors ' + (a['name'] if delta > 0 else b['name'])
        display = _comparison_number(delta, signed=True)
        rows.append(f'<tr data-component="{esc(component["key"])}"><th scope="row">{esc(component["label"])}</th>'
                    f'<td class="num">{_comparison_number(az)}</td><td class="num">{_comparison_number(bz)}</td>'
                    f'<td class="num {cls}" aria-label="{esc(display + ", " + winner)}">{display}</td></tr>')
    summary = []
    for key, label, places in [('mean_z', 'Mean z', 3), ('worst_z', 'Worst z', 3), ('softminz', 'SoftMinZ', 2), ('cost_task', 'Cost per task', 4)]:
        tag = {'mean_z':'mean', 'worst_z':'worst', 'softminz':'score', 'cost_task':'cost'}[key]
        cells = []
        for side, model in [('a',a),('b',b)]:
            value = fmt_cost(model[key]) if key == 'cost_task' else _comparison_number(model[key], places=places)
            cells.append(f'<td class="num" id="{p}-{tag}-{side}">{value}</td>')
        summary.append(f'<tr><th scope="row">{label}</th>' + ''.join(cells) + '</tr>')
    # Escape raw-text script delimiters, then use only textContent in the client.
    payload = json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(',', ':'))
    payload = payload.replace('<', r'\u003c').replace('>', r'\u003e').replace('&', r'\u0026')
    script = (HERE / 'head_to_head.js').read_text()
    section = f'''<section id="{section_id}" data-h2h="{p}" aria-labelledby="{p}-title">
<h2 id="{p}-title">Head-to-head comparison</h2>
<p class="note">Choose any two scored models, including models without cost data.
All z-scores use the {len(battery)} {set_label} components over the same {data['cohort_size']}-model complete cohort as the {set_label} ranking;
selecting a pair does not recalculate the normalization.</p>
<fieldset id="{p}-controls" disabled><legend>Choose models</legend>
<div class="h2h-controls">
<label for="{p}-model-a">Model A<select id="{p}-model-a" name="model-a">{options(a['slug'])}</select></label>
<label for="{p}-model-b">Model B<select id="{p}-model-b" name="model-b">{options(b['slug'])}</select></label>
<button type="button" id="{p}-swap">Swap models</button>
</div></fieldset>
<p><strong>Δz = Model A − Model B.</strong> Positive favors A; negative favors B.
Differences use unrounded z-scores, displayed to three decimals. These are standard-deviation units, not significance tests.</p>
<p id="{p}-status" class="note" role="status" aria-live="polite" aria-atomic="true">Comparing {esc(a['name'])} against {esc(b['name'])}.</p>
<div class="h2h-wrap" role="region" aria-label="Head-to-head component table" tabindex="0">
<table><caption>Standardized component scores</caption><thead><tr><th scope="col">Component</th>
<th scope="col" class="num" id="{p}-a-header">{esc(a['name'])} z</th>
<th scope="col" class="num" id="{p}-b-header">{esc(b['name'])} z</th><th scope="col" class="num">Δz (A − B)</th></tr></thead>
<tbody id="{p}-rows">{''.join(rows)}</tbody></table></div>
<div class="h2h-wrap" role="region" aria-label="Head-to-head overall comparison" tabindex="0">
<table><caption>Overall comparison</caption><thead><tr><th scope="col">Metric</th>
<th scope="col" class="num" id="{p}-summary-a">{esc(a['name'])}</th>
<th scope="col" class="num" id="{p}-summary-b">{esc(b['name'])}</th></tr></thead><tbody>{''.join(summary)}</tbody></table></div>
<noscript><p class="note">Interactive model selection requires JavaScript. The default comparison above remains readable without it; the ranking controls still work.</p></noscript>
<script type="application/json" id="{p}-data">{payload}</script>
</section>'''
    if with_script:
        section += f'\n<script>{script}</script>'
    return section


def build_html(ranked_sci, front_sci, zstats_sci, ranked_all, front_all,
               zstats_all, report, models, img_b64_sci, img_b64_all,
               ii_weights, ii_source, variants=None):
    variants = variants or {}
    frontier_sci = {r['slug'] for r in front_sci}
    frontier_all = {r['slug'] for r in front_all}
    n_scored = len(ranked_all)
    n_measured = len(models)
    n_cost = sum(1 for r in ranked_all if r.get('cost_task') is not None)

    battery_items_sci = ''.join(
        f'<li><a href="{BENCH_URL[b]}">{esc(BENCH_LABEL[b])}</a></li>' for b in BATTERY)
    battery_items_all = ''.join(
        f'<li><a href="{BENCH_URL[b]}">{esc(BENCH_LABEL[b])}</a></li>' for b in BATTERY_ALL)
    cost_rows = ''.join(
        f'<tr><td>{esc(COST_LABEL[b])}</td><td class="num">{ii_weights[b]["weight"]:.0%}</td>'
        f'<td class="num">{ii_weights[b]["tasks"]:,}</td></tr>' for b in sorted(II_COST_SLUGS))
    all_weight_rows = ''.join(
        f'<tr><td>{esc(COST_LABEL[b])}</td><td class="num">{info["weight"]:.0%}</td>'
        f'<td class="num">{info["tasks"]:,}</td></tr>' for b, info in ii_weights.items())
    cost_total_tasks = sum(ii_weights[b]['tasks'] for b in II_COST_SLUGS)
    stats_rows_sci = ''.join(
        f'<tr><td>{esc(BENCH_LABEL[b])}</td><td class="num">{zstats_sci[b][0]:.6f}</td>'
        f'<td class="num">{zstats_sci[b][1]:.6f}</td></tr>' for b in BATTERY)
    stats_rows_all = ''.join(
        f'<tr><td>{esc(BENCH_LABEL[b])}</td><td class="num">{zstats_all[b][0]:.6f}</td>'
        f'<td class="num">{zstats_all[b][1]:.6f}</td></tr>' for b in BATTERY_ALL)

    rows_smz_sci = sorted(ranked_sci, key=lambda r: (-r['softminz'], *_tie(r)))
    rows_cost_sci = sorted(ranked_sci, key=lambda r: (r.get('cost_task') is None,
                                                     r.get('cost_task') or 0,
                                                     -r['softminz'], *_tie(r)))
    rows_smz_all = sorted(ranked_all, key=lambda r: (-r['softminz'], *_tie(r)))
    rows_cost_all = sorted(ranked_all, key=lambda r: (r.get('cost_task') is None,
                                                     r.get('cost_task') or 0,
                                                     -r['softminz'], *_tie(r)))

    def table_rows(rows, frontier_slugs):
        out = []
        for r in rows:
            cls = ' class="frontier"' if r['slug'] in frontier_slugs else ''
            out.append(
                f'<tr{cls}><td>{esc(r["name"])}</td>'
                f'<td class="num">{r["softminz"]:.2f}</td>'
                f'<td class="num">{fmt_cost(r.get("cost_task"))}</td></tr>')
        return chr(10).join(out)

    tbl_head = ('<thead><tr><th>Model / variant</th><th class="num">SoftMinZ</th>'
                '<th class="num">Cost per task</th></tr></thead>')

    h2h_all = render_head_to_head(ranked_all, prefix='h2h-all', battery=BATTERY_ALL,
                                  set_label='all-benchmarks',
                                  section_id='head-to-head-all', with_script=False)
    h2h_sci = render_head_to_head(ranked_sci, with_script=False)
    combined_views = []
    for key, battery in [('all-combined', BATTERY_ALL_COMBINED), ('sci-combined', BATTERY_COMBINED)]:
        if key not in variants:
            continue
        ranked, front, stats, image = variants[key]
        front_slugs = {r['slug'] for r in front}
        ordered_cost = sorted(ranked, key=lambda r: (r.get('cost_task') is None,
                              r.get('cost_task') or 0, -r['softminz'], *_tie(r)))
        h2h = render_head_to_head(ranked, prefix='h2h-' + key, battery=battery,
                                 set_label=key.replace('-', ' '),
                                 section_id='head-to-head-' + key, with_script=False)
        stat_rows = ''.join(f'<tr><td>{esc(BENCH_LABEL[b])}</td><td class="num">{stats[b][0]:.6f}</td><td class="num">{stats[b][1]:.6f}</td></tr>' for b in battery)
        combined_views.append(f'''<div id="view-{key}" class="combined-view" style="display:none">
<img class="plot" alt="{len(battery)}-component {key} SoftMinZ vs cost, Pareto frontier" src="data:image/png;base64,{image}">
<p class="note">{len(ranked)} complete models; {len(battery)} components. Bold rows are Pareto frontier members; unpriced models sort last.</p>
<div class="sortctl"><label>Rank by</label><span class="seg"><a href="#" data-sort="smz">Highest SoftMinZ</a><a href="#" data-sort="cost">Lowest cost per task</a></span></div>
<div class="tblwrap" id="{key}-smz-table"><table>{tbl_head}<tbody>{table_rows(ranked, front_slugs)}</tbody></table></div>
<div class="tblwrap" id="{key}-cost-table" style="display:none"><table>{tbl_head}<tbody>{table_rows(ordered_cost, front_slugs)}</tbody></table></div>
{h2h}
<h3>Cohort statistics: {key.replace('-', ' ')}</h3><table><thead><tr><th>Score component</th><th>Cohort mean</th><th>Sample SD</th></tr></thead><tbody>{stat_rows}</tbody></table>
</div>''')
    combined_html = '\n'.join(combined_views)
    scripts = (HERE / 'head_to_head.js').read_text()
    controls_script = (HERE / 'view_controls.js').read_text() if variants else ''

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>LLM Index for Scientific Computing</title>
<meta name="description" content="SoftMinZ — a soft-minimum index over the full AA v5 battery (ten components from nine benchmarks) with a science-subset view, ranked against raw cost per agentic task. Only models evaluated on every battery benchmark are scored. Updated daily from Artificial Analysis data.">
<meta property="og:title" content="LLM Index for Scientific Computing (SoftMinZ)">
<meta property="og:description" content="Frontier LLMs ranked by a soft-minimum performance index over all AA benchmarks, with a science-subset view, vs raw cost per agentic task. Updated daily.">
<meta property="og:type" content="website">
<meta property="og:url" content="https://softminz.org/">
<meta property="og:image" content="https://softminz.org/softminz_pareto.png">
<link rel="icon" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'><rect width='64' height='64' rx='12' fill='%230f2a43'/><text x='32' y='45' font-family='sans-serif' font-size='40' font-weight='700' fill='white' text-anchor='middle'>Z</text></svg>">
<style>{CSS}</style>
</head>
<body>
<div class="wrap">
<h1>LLM Index for Scientific Computing</h1>
<p class="sub">Generated {TODAY} · {n_scored} models scored in the default view from {n_measured} measured by
<a href="https://artificialanalysis.ai">Artificial Analysis</a> · raw cost data only</p>

<h2>Full ranking</h2>
<p class="note">Two benchmark sets and two Omniscience modes. The default uses
all nine benchmarks with separate accuracy and non-hallucination components (ten total).
The science subset has seven; combined Net Score replaces the two rates with one,
giving nine and six components respectively. Each view uses its own complete cohort.
JavaScript lets the benchmark, Omniscience and sort controls work independently. Bold rows
are that view's Pareto frontier members. In cost view, models with no published
cost data sort last.</p>
<div id="ranking">
<span id="set-all-anchor"></span><span id="set-sci-anchor"></span>
<div class="sortctl">
  <label>Benchmark set</label>
  <span class="seg">
    <a class="on" href="#set-all-anchor">All nine benchmarks</a><a href="#set-sci-anchor">Science subset</a>
  </span>
  <span id="setnote-all">Ten-component SoftMinZ over the full v5 suite.</span>
  <span id="setnote-sci">Seven-component SoftMinZ over the science battery.</span>
</div>
<div class="sortctl" id="mode-controls" hidden>
  <label>Omniscience metric</label><span class="seg">
  <a href="#" data-mode="split" class="on" aria-pressed="true">Separate rates</a><a href="#" data-mode="combined" aria-pressed="false">Combined Net Score</a></span>
</div>
<noscript><p class="note">Without JavaScript, only split Omniscience is available. Benchmark and sort links use a single URL hash, so changing one may reset the other; interactive comparison also requires JavaScript.</p></noscript>
<div id="view-all">
<img class="plot" alt="Ten-component SoftMinZ vs cost per agentic task scatter with Pareto frontier"
     src="data:image/png;base64,{img_b64_all}">
<p class="note">Each point is a model: vertical position is the ten-component SoftMinZ
performance index, horizontal position the raw cost of one agentic task (log scale).
The dashed line is the Pareto frontier — models for which no cheaper model is at
least as good. Frontier members are colour- and shape-coded; everything else is grey.</p>
<span id="all9-smz-anchor"></span><span id="all9-cost-anchor"></span>
<div class="sortctl">
  <label>Rank by</label>
  <span class="seg">
    <a class="on" href="#all9-smz-anchor">Highest SoftMinZ</a><a href="#all9-cost-anchor">Lowest cost per task</a>
  </span>
  <span id="all9-note">Best model first (highest ten-component SoftMinZ).</span>
  <span id="all9-note-cost">Cheapest model first (lowest cost per task).</span>
</div>
<div class="tblwrap" id="all9-smz-table">
<table>
{tbl_head}
<tbody>
{table_rows(rows_smz_all, frontier_all)}
</tbody>
</table>
</div>
<div class="tblwrap" id="all9-cost-table">
<table>
{tbl_head}
<tbody>
{table_rows(rows_cost_all, frontier_all)}
</tbody>
</table>
</div>
{h2h_all}
</div>
<div id="view-sci">
<img class="plot" alt="Seven-component science SoftMinZ vs cost per agentic task scatter with Pareto frontier"
     src="data:image/png;base64,{img_b64_sci}">
<p class="note">Each point is a model: vertical position is the seven-component science
SoftMinZ performance index, horizontal position the raw cost of one agentic task (log
scale). The dashed line is the Pareto frontier — models for which no cheaper model is
at least as good. Frontier members are colour- and shape-coded; everything else is grey.</p>
<span id="rank-smz-anchor"></span><span id="rank-cost-anchor"></span>
<div class="sortctl">
  <label>Rank by</label>
  <span class="seg">
    <a class="on" href="#rank-smz-anchor">Highest SoftMinZ</a><a href="#rank-cost-anchor">Lowest cost per task</a>
  </span>
  <span id="ranknote">Best model first (highest seven-component SoftMinZ).</span>
  <span id="ranknote-cost">Cheapest model first (lowest cost per task).</span>
</div>
<div class="tblwrap" id="rank-smz-table">
<table>
{tbl_head}
<tbody>
{table_rows(rows_smz_sci, frontier_sci)}
</tbody>
</table>
</div>
<div class="tblwrap" id="rank-cost-table">
<table>
{tbl_head}
<tbody>
{table_rows(rows_cost_sci, frontier_sci)}
</tbody>
</table>
</div>
{h2h_sci}
</div>
{combined_html}
<script>{scripts}\n{controls_script}</script>
</div>

<h2>What SoftMinZ measures</h2>
<p>SoftMinZ standardizes each component across one complete cohort and takes a
nonlinear soft-minimum in the
<a href="{II_METHOD_URL}">Artificial Analysis Intelligence Index v5.0.2</a>.
Two benchmark sets are each available in two Omniscience modes. The default
<strong>all-benchmarks, separate-rates</strong> view has ten components from nine benchmarks;
the <strong>science subset, separate-rates</strong> view has seven components from six.
Combined Net Score replaces the two rates with one component in either set.</p>

<h3>Default: all nine benchmarks, separate rates (ten components)</h3>
<ul>{battery_items_all}</ul>
<p>AA-Briefcase v1.1 contributes its Elo-style rating; AutomationBench-AA its partial
score; GDP.pdf its all-pass rate. AA-Omniscience v1.1 contributes two distinct inputs:
<strong>accuracy</strong> and <strong>non-hallucination rate</strong> (1 minus AA’s
hallucination rate). Each of the ten components gets its own cohort mean, sample
standard deviation and z-score.</p>
<p>A model must have a finite score on <strong>all ten components</strong> to receive
the all-benchmarks SoftMinZ or contribute to any of its normalization pools. Partial
profiles are excluded from both the ranking and all z-score pools. Every component uses
the same complete cohort of {n_scored} models, with its mean and sample standard deviation:</p>
<div class="math">z<sub>b</sub> = (x<sub>b</sub> − μ<sub>b</sub>) / s<sub>b</sub>
&nbsp; ; &nbsp; s<sub>b</sub> uses the n − 1 denominator</div>
<div class="math">Z = Σ<sub>i=1…10</sub> exp(−z<sub>i</sub>)<br>
SoftMinZ = −ln(Z / 10)</div>
<table><thead><tr><th>Score component</th><th class="num">Cohort mean</th>
<th class="num">Sample SD</th></tr></thead><tbody>{stats_rows_all}</tbody></table>

<h3>Science subset, separate rates (seven components)</h3>
<ul>{battery_items_sci}</ul>
<p>Terminal-Bench 4.1 measures general terminal execution; FrontierCode 2.0 tests
changes to real software repositories; Terminal-Bench-Science 0.1 covers scientific
terminal workflows. CritPt v2's hard subset and HLE-Diamond test difficult scientific
reasoning and knowledge. AA-Omniscience v1.1 contributes
<strong>accuracy</strong> and <strong>non-hallucination rate</strong> as separate components.</p>
<p>A model must have a finite score on <strong>all seven components</strong> to receive
the science-subset SoftMinZ. Same strict complete-cohort rule, same sample
standard deviations:</p>
<div class="math">Z = Σ<sub>i=1…7</sub> exp(−z<sub>i</sub>)<br>
SoftMinZ = −ln(Z / 7)</div>
<table><thead><tr><th>Score component</th><th class="num">Cohort mean</th>
<th class="num">Sample SD</th></tr></thead><tbody>{stats_rows_sci}</tbody></table>

<h3>Complete cohort, sample z-scores</h3>
<p>The partition function is divided by the component count to take the <strong>mean of the
Boltzmann factors</strong>, not a linear average of the z-scores. AA's Intelligence
Index weights do <strong>not</strong> weight either performance score. A component's
local influence is exp(−z<sub>i</sub>) / Z, so weaker components matter more; there
are no fixed linear score weights. The soft-minimum lies
between a model's worst and mean z-score. Weak dimensions receive more influence:
balanced excellence is rewarded, while strength on one benchmark cannot linearly
cancel weakness on another.</p>
<p><strong>Combined mode scores AA-Omniscience v1.1 — Net Score (combined)</strong>,
the published −100 to 100 metric, in place of both separate rates. Combined all-benchmarks
and science views have nine and six components. Each of the four views has an independently
computed complete cohort and normalization; scores across modes are not directly comparable.
The former SciCode, AA-LCR, original HLE and original CritPt measurements are not used.
FrontierCode 1.x, full CritPt v2 and AA-Omniscience v1 cannot substitute for the named
versions or hard subset. Versions are not treated as interchangeable.</p>
<p class="note">The battery, evaluation versions and cohort changed with AA v5.0.
Since AA v5.0.2, Terminal-Bench 4.1 (the same 66 tasks with stricter verifiers) replaces
Terminal-Bench 4.0 in both performance and cost; 4.0 scores are never substituted.
These values and rankings are not directly comparable with either the former
pre-v5 battery or the initial six-component v5 score that used the combined Omniscience Index. Missing data is never filled with older benchmark versions.</p>
<p class="note">In separate mode, Omniscience accuracy and non-hallucination are used directly as separate rates,
not reconstructed from the combined Index. In combined mode, the published Net Score is used instead.
Briefcase Elo and the AutomationBench-AA and GDP.pdf rates enter as published. If the cohort is too small or any required spread is
zero, generation aborts rather than computing a partial-dimension index.</p>

<h2>Cost per expensive agentic task</h2>
<p>The cost axis is a <strong>separate workload selection</strong> from the science
performance battery. We retain the original technique: read AA's published weighted
per-benchmark cost per task, divide by that benchmark's current Intelligence Index
weight, and average the unweighted costs using task counts.</p>
<p>The four selected workloads are AA-Briefcase v1.1, Terminal-Bench 4.1,
FrontierCode 2.0 and Terminal-Bench-Science 0.1. They are the clear high-cost,
long-running agentic-workload group in the v5 published data. This is a fixed set for
every model, not a model-specific choice of whichever measurements look favorable.</p>
<table><thead><tr><th>Cost workload</th><th class="num">Live II weight</th>
<th class="num">Task count</th></tr></thead><tbody>{cost_rows}</tbody></table>
<div class="math">C<sub>b</sub> = weightedCostPerTask<sub>b</sub> / w<sub>b</sub><br>
C<sub>task</sub> = Σ<sub>b∈cost subset</sub> C<sub>b</sub> T<sub>b</sub>
/ Σ<sub>b∈cost subset</sub> T<sub>b</sub></div>
<p>Today's denominator is {cost_total_tasks:,} tasks across those four workloads.
Task counts and weights are parsed from AA's live methodology table. Repeats are not
multiplied into the task counts: the input is AA's published per-task cost, not the
cost of our rerunning its evaluations.</p>
<p>AA-Omniscience v1.1 and HLE-Diamond have many cheap questions and do not enter the
cost average. GDP.pdf, AutomationBench-AA and CritPt v2 (Hard Subset) are also excluded
from this cost subset because their typical published per-task costs are substantially
lower than the four selected workloads. A benchmark can be included in performance
without being included in cost, and vice versa. GDPval-AA and AA-LCR are no longer
members of the v5 Intelligence Index and supply no cost weights here.</p>
<p>All nine current Intelligence Index cost components, including the excluded cheap
ones, must be present in a cost split and must sum to AA's published total before the
four-workload cost is accepted. Costs are never inferred from token prices, a related
model or another reasoning level. Only {n_cost} of {n_scored} scored models have a
complete positive published cost today; the remainder show — and are excluded from
the log-cost chart and Pareto frontier, not treated as free. Source-zero prices are
also excluded rather than promoted as zero-cost winners. A zero in one published
component is retained if the complete four-workload average is positive. AA’s reported costs retain
its published cache-hit and pricing assumptions; they are not cache-free estimates.</p>

<h2>How this differs from AA's Intelligence Index v5.0.2</h2>
<p>AA's v5.0.2 index covers Knowledge Work, Coding, Science and General, at 25% each.
Its weights and task counts, parsed for this run, are shown below. AA-Omniscience's
15% share comprises 10% accuracy and 5% non-hallucination. In separate mode SoftMinZ
uses the two measured rates as independently standardized components, but does not
copy AA’s 2:1 performance weighting; in combined mode it uses the published Net Score.
In either mode every component enters the normalized partition sum once.</p>
<table><thead><tr><th>AA v5 evaluation</th><th class="num">Live II weight</th>
<th class="num">Task count</th></tr></thead><tbody>{all_weight_rows}</tbody></table>
<p>We use AA's weights only to undo its cost weighting. Our performance index uses
sample z-scores across a strict complete cohort and a nonlinear soft-minimum, rather
than AA's weighted average of normalized evaluation scores. The default battery covers
the same nine benchmarks as the Intelligence Index; the science-subset view narrows to
the six benchmarks most relevant to scientific computing.</p>

<h2>Reproducibility</h2>
<p class="note">Scraped scores are cross-checked against overlapping scores on each
evaluation page, using JSON-LD score rows when available and the evaluation-page model
payload otherwise. A benchmark whose parsed values disagree is rejected rather than
published; missing comparison data is reported as unavailable, never as validated, and aborts generation.
Intelligence Index weights and task counts used in the cost model are parsed live from
the <a href="{II_METHOD_URL}">AA methodology page</a> on every run (today: {esc(ii_source)});
if that page is unreachable or its table cannot be parsed, the run aborts rather than
publish costs computed from stale weights.
Today's scrape: {esc('; '.join(f'{k}: {v}' for k, v in sorted(report.items())))}.
One script generates this page — see the <a href="{REPO_URL}">repository</a>.</p>

<footer>SoftMinZ daily watch · data ©
<a href="https://artificialanalysis.ai">Artificial Analysis</a> · generated {TODAY} ·
methodology and code in the <a href="{REPO_URL}">repository</a></footer>
</div>
</body>
</html>
"""


def main(max_age_h=12):
    DATA.mkdir(exist_ok=True)
    DOCS.mkdir(exist_ok=True)

    ii_weights, ii_source = load_ii_benchmarks(DATA, max_age_h=max_age_h)
    print(f'II weights: {ii_source}', file=sys.stderr)
    for slug in sorted(ii_weights):
        w = ii_weights[slug]
        print(f"  {slug:48s} weight={w['weight']:.2f} tasks={w['tasks']}", file=sys.stderr)

    print('Scraping Artificial Analysis...', file=sys.stderr)
    models, report = scrape(max_age_h=max_age_h, ii_weights=ii_weights)
    print(f'{len(models)} models scraped', file=sys.stderr)
    _watch_analyst_agent(models)
    rejected = [k for k, v in report.items()
                if any(status in str(v) for status in ('REJECTED', 'FAILED', 'UNAVAILABLE'))]
    if rejected:
        print('FATAL: rejected/failed/unavailable pages:', ', '.join(rejected), file=sys.stderr)
        raise SystemExit(1)

    ranked_sci, all_rows, zstats_sci = zscore_battery(models)
    print(f'scored (science battery-passing): {len(ranked_sci)} of {len(all_rows)}', file=sys.stderr)
    if not ranked_sci or set(zstats_sci) != set(BATTERY):
        print('FATAL: no complete science scored cohort/statistics; preserving published artifacts.',
              file=sys.stderr)
        raise SystemExit(1)

    ranked_all, _, zstats_all = zscore_battery(models, BATTERY_ALL)
    print(f'scored (all-benchmarks battery-passing): {len(ranked_all)} of {len(all_rows)}', file=sys.stderr)
    if not ranked_all or set(zstats_all) != set(BATTERY_ALL):
        print('FATAL: no complete all-benchmarks scored cohort/statistics; preserving published artifacts.',
              file=sys.stderr)
        raise SystemExit(1)

    combined = {}
    for key, battery in [('all-combined', BATTERY_ALL_COMBINED), ('sci-combined', BATTERY_COMBINED)]:
        ranked, _, stats = zscore_battery(models, battery)
        print(f'scored ({key}): {len(ranked)} of {len(all_rows)}', file=sys.stderr)
        if not ranked or set(stats) != set(battery):
            print(f'FATAL: no complete {key} scored cohort/statistics; preserving published artifacts.', file=sys.stderr)
            raise SystemExit(1)
        front = pareto(ranked, 'cost_task', 'softminz')
        combined[key] = (ranked, front, stats)
        print(f'pareto frontier ({key}): {len(front)}', file=sys.stderr)

    front_sci = pareto(ranked_sci, 'cost_task', 'softminz')
    front_all = pareto(ranked_all, 'cost_task', 'softminz')
    print(f'pareto frontier: {len(front_sci)} science models, {len(front_all)} all-benchmarks models', file=sys.stderr)

    img_sci = DATA / 'softminz_pareto_science.png'
    make_chart(ranked_sci, front_sci, img_sci)
    img_b64_sci = base64.b64encode(img_sci.read_bytes()).decode()
    img_all = DATA / 'softminz_pareto.png'
    make_chart(ranked_all, front_all, img_all)
    img_b64_all = base64.b64encode(img_all.read_bytes()).decode()
    variants = {}
    for key, (ranked, front, stats) in combined.items():
        filename = f'softminz_pareto_{key}.png'
        path = DATA / filename
        make_chart(ranked, front, path)
        image = path.read_bytes()
        variants[key] = (ranked, front, stats, base64.b64encode(image).decode())

    # Render the entire page (including both JS dependencies) before replacing
    # any published artifact. A late template or script failure preserves docs/.
    html = build_html(ranked_sci, front_sci, zstats_sci, ranked_all,
                      front_all, zstats_all, report, models,
                      img_b64_sci, img_b64_all, ii_weights, ii_source,
                      variants=variants)
    outputs = {'softminz_pareto_science.png': img_sci.read_bytes(),
               'softminz_pareto.png': img_all.read_bytes()}
    outputs.update({f'softminz_pareto_{key}.png': base64.b64decode(value[3])
                    for key, value in variants.items()})
    for filename, content in outputs.items():
        (DOCS / filename).write_bytes(content)
    cname = DOCS / 'CNAME'
    if not cname.exists():
        cname.write_text('softminz.org\n')
        print('restored docs/CNAME (custom-domain binding)', file=sys.stderr)
    page = DOCS / 'index.html'
    page.write_text(html)
    print(f'wrote {page} ({page.stat().st_size} bytes)', file=sys.stderr)

    print('\nTOP 10 BY ALL-BENCHMARKS SOFTMINZ:')
    for r in ranked_all[:10]:
        c = fmt_cost(r.get('cost_task'))
        print(f"  {r['rank']:>3}. {r['name'][:36]:<36} SoftMinZ {r['softminz']:>6}  {c}/task")
    print('\nTOP 10 BY SCIENCE SOFTMINZ:')
    for r in ranked_sci[:10]:
        c = fmt_cost(r.get('cost_task'))
        print(f"  {r['rank']:>3}. {r['name'][:36]:<36} SoftMinZ {r['softminz']:>6}  {c}/task")
    print('\nPARETO FRONTIER ALL-BENCHMARKS (cheapest first):')
    for r in front_all:
        print(f"  ${r['cost_task']:>7.4f}  SoftMinZ {r['softminz']:>6}  {r['name']}")
    print('\nPARETO FRONTIER SCIENCE (cheapest first):')
    for r in front_sci:
        print(f"  ${r['cost_task']:>7.4f}  SoftMinZ {r['softminz']:>6}  {r['name']}")
    g = next((r for r in ranked_all if 'gemini-3-1-pro' in (r.get('variant_slug') or '')), None)
    if g:
        print(f"\nGemini 3.1 Pro: rank {g['rank']}, SoftMinZ {g['softminz']}, {fmt_cost(g.get('cost_task'))}/task")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fresh', action='store_true', help='bypass all source caches')
    args = parser.parse_args()
    main(max_age_h=0 if args.fresh else 12)
