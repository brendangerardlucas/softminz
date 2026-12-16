#!/usr/bin/env python3
"""SoftMinZ public coding-agent & reasoning watch — one script, one webpage.

Scrapes Artificial Analysis (free, no key), combines FrontierCode-AA 2.0 and
Terminal-Bench 4.1 from the Coding Agent Index v2.1 with AA-Omniscience v1.1
and CritPt v2 (Hard Subset) from the Intelligence Index evaluations (plus an
optional AA Safety Index toggle: not counted, counted +z, or inverted -z),
scores model-harness-reasoning combinations by SoftMinZ over each view's single
surviving complete cohort, pairs each candidate with AA's published Coding Agent
cost per task, draws the SoftMinZ-vs-cost Pareto frontiers, and emits a single
self-contained docs/index.html for GitHub Pages.

SOFTMINZ
--------
Every component in a view is z-scored across that view's exact same surviving
complete set of N model-harness-reasoning candidates (sample SD with N - 1
denominator). SoftMinZ is the negative natural log of the mean of e^{-z'_b}
across the K components:

    SoftMinZ = -ln[ (1/K) * sum_{b=1..K} exp(-z'_b) ]

where z'_b = -z_b for AA Safety Index in inverted (-z) mode and z'_b = z_b
otherwise. Balanced profiles are rewarded; weak components are discounted.
Partial profiles are excluded, never imputed.

COST PER TASK
-------------
Directly uses AA's published Coding Agent Index cost per task (mean.costUsd,
pay-per-token API cost with AA's live cache-hit assumptions). Missing or
non-positive costs display as — and are excluded from the log-cost chart and
Pareto frontier, never treated as free.
"""
import argparse
import base64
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
EVAL_API_BASE = 'https://artificialanalysis.ai/api/evaluations/'
CODING_AGENTS_URL = 'https://artificialanalysis.ai/agents/coding-agents'
CODING_AGENTS_METHOD_URL = 'https://artificialanalysis.ai/methodology/coding-agents-benchmarking'
MODELS_PAGE = 'https://artificialanalysis.ai/leaderboards/models'
REPO_URL = 'https://github.com/brendangerardlucas/softminz'

# Core 4 benchmarks (5 components with split Omniscience; 4 with combined Net Score):
#   - Coding Agent Index v2.1 (harness-specific): FrontierCode-AA 2.0, Terminal-Bench 4.1
#   - Intelligence Index / AA Evaluations (model-reasoning): CritPt v2 (Hard Subset), AA-Omniscience v1.1
# Optional 5th benchmark via toggle: AA Safety Index (+z or -z).
# STRICT COMPLETENESS: partial profiles neither score nor enter any z-pool.
BATTERY_SPLIT = [
    'frontiercode_v20',
    'terminalbench_v41',
    'critpt_v2_hard',
    'omniscience_v11_accuracy',
    'omniscience_v11_non_hallucination',
]
BATTERY_COMBINED = [
    'frontiercode_v20',
    'terminalbench_v41',
    'critpt_v2_hard',
    'omniscience_v11_combined',
]
BATTERY = BATTERY_SPLIT

VIEWS = [
    {
        'key': 'split-off', 'mode': 'split', 'safety': 'off',
        'battery': list(BATTERY_SPLIT), 'signs': {},
        'chart': 'softminz_pareto.png',
        'label': 'separate Omniscience · Safety off',
    },
    {
        'key': 'combined-off', 'mode': 'combined', 'safety': 'off',
        'battery': list(BATTERY_COMBINED), 'signs': {},
        'chart': 'softminz_pareto_combined.png',
        'label': 'combined Omniscience · Safety off',
    },
    {
        'key': 'split-pos', 'mode': 'split', 'safety': 'pos',
        'battery': BATTERY_SPLIT + ['safety_index'], 'signs': {},
        'chart': 'softminz_pareto_split-safety-pos.png',
        'label': 'separate Omniscience · Safety +z',
    },
    {
        'key': 'combined-pos', 'mode': 'combined', 'safety': 'pos',
        'battery': BATTERY_COMBINED + ['safety_index'], 'signs': {},
        'chart': 'softminz_pareto_combined-safety-pos.png',
        'label': 'combined Omniscience · Safety +z',
    },
    {
        'key': 'split-neg', 'mode': 'split', 'safety': 'neg',
        'battery': BATTERY_SPLIT + ['safety_index'], 'signs': {'safety_index': -1},
        'chart': 'softminz_pareto_split-safety-neg.png',
        'label': 'separate Omniscience · Safety −z',
    },
    {
        'key': 'combined-neg', 'mode': 'combined', 'safety': 'neg',
        'battery': BATTERY_COMBINED + ['safety_index'], 'signs': {'safety_index': -1},
        'chart': 'softminz_pareto_combined-safety-neg.png',
        'label': 'combined Omniscience · Safety −z',
    },
]

BENCH_LABEL = {
    'frontiercode_v20': 'FrontierCode-AA 2.0 (Coding Agent)',
    'terminalbench_v41': 'Terminal-Bench 4.1 (Coding Agent)',
    'critpt_v2_hard': 'CritPt v2 (Hard Subset)',
    'omniscience_v11_accuracy': 'AA-Omniscience v1.1 — Accuracy',
    'omniscience_v11_non_hallucination': 'AA-Omniscience v1.1 — Non-hallucination',
    'omniscience_v11_combined': 'AA-Omniscience v1.1 — Net Score (combined)',
    'safety_index': 'AA Safety Index',
}
BENCH_URL = {
    'frontiercode_v20': CODING_AGENTS_URL,
    'terminalbench_v41': CODING_AGENTS_URL,
    'critpt_v2_hard': BASE + 'critpt-v2',
    'omniscience_v11_accuracy': BASE + 'omniscience',
    'omniscience_v11_non_hallucination': BASE + 'omniscience',
    'omniscience_v11_combined': BASE + 'omniscience',
    'safety_index': BASE + 'artificial-analysis-safety-index',
}
FIELD_MAP = {
    'terminalbench_v41': 'terminalBench41',
    'frontiercode_v20': 'frontierCode20',
    'omniscience_v11_accuracy': 'omniscienceAccuracy',
    'omniscience_v11_non_hallucination': 'omniscienceNonHallucination',
    'omniscience_v11_combined': 'omniscience',
    'critpt_v2_hard': 'critptAgenticHard',
    'safety_index': 'safetyIndex',
}
# Multi-evaluation pages (e.g. /evaluations/critpt-v2 carries both full critpt-v2
# and critpt-v2-hard initialModels blocks) require selecting the exact block slug.
EVAL_BLOCK_SLUG = {
    'critpt-v2': 'critpt-v2-hard',
}


def component_label(key, signs=None):
    """Human label for a component, explicitly marking inverted (−z) direction."""
    base = BENCH_LABEL[key]
    if key == 'safety_index':
        return f'{base} (inverted, −z)' if (signs or {}).get(key, 1) < 0 else f'{base} (+z)'
    return base


def _records_by_id(records):
    """{model id: record} for slug-keyed page records that publish an AA model id."""
    return {r['id']: r for r in records.values() if isinstance(r.get('id'), str) and r['id']}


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


def parse_rsc_chunks(payload):
    """Parse Next.js RSC flight lines ``<hex_id>:<json_or_text>`` into a chunk map."""
    chunks = {}
    for line in payload.splitlines():
        m = re.match(r'^([0-9a-f]+):(.*)$', line)
        if not m:
            continue
        cid, rest = m.group(1), m.group(2)
        try:
            chunks[cid] = json.loads(rest)
        except Exception:
            chunks[cid] = rest
    return chunks


def _rsc_step(obj, seg):
    if isinstance(obj, list) and len(obj) == 4 and obj[0] == '$':
        if seg == 'props':
            return obj[3]
        if seg == 'type':
            return obj[1]
        if seg == 'key':
            return obj[2]
    if isinstance(obj, dict) and seg in obj:
        return obj[seg]
    if isinstance(obj, list):
        idx = int(seg)
        if 0 <= idx < len(obj):
            return obj[idx]
    raise ValueError(f'unresolvable RSC path segment {seg!r}')


def resolve_rsc_refs(value, chunks, _depth=0):
    """Resolve Next.js RSC path references (e.g. ``$6a:props:children:props:rows:0``)."""
    if _depth > 30:
        raise ValueError('RSC reference nesting limit exceeded')
    if isinstance(value, str) and value.startswith('$'):
        if ':' in value:
            parts = value[1:].split(':')
            if parts[0] not in chunks:
                raise ValueError(f'missing RSC chunk {parts[0]!r} for {value!r}')
            cur = chunks[parts[0]]
            for seg in parts[1:]:
                cur = _rsc_step(cur, seg)
            return resolve_rsc_refs(cur, chunks, _depth + 1)
        if len(value) >= 2 and value[1:] in chunks:
            return resolve_rsc_refs(chunks[value[1:]], chunks, _depth + 1)
    if isinstance(value, list):
        return [resolve_rsc_refs(item, chunks, _depth + 1) for item in value]
    if isinstance(value, dict):
        return {k: resolve_rsc_refs(v, chunks, _depth + 1) for k, v in value.items()}
    return value


def coding_agent_records(payload):
    """Extract {row_id: candidate_dict} from AA /agents/coding-agents ``benchmarkRows``.

    Resolves RSC path references, validates unique row ids and display labels,
    checks ``indexScore`` against the weighted eval rewards, and reads
    FrontierCode-AA 2.0, Terminal-Bench 4.1, and Coding Agent cost per task.
    """
    marker = '"benchmarkRows":'
    count = payload.count(marker)
    if count != 1:
        raise ValueError(f'expected one benchmarkRows array, found {count}')
    start = re.compile(r'\s*').match(payload, payload.index(marker) + len(marker)).end()
    raw_rows, _ = json.JSONDecoder().raw_decode(payload, start)
    if not isinstance(raw_rows, list) or not raw_rows:
        raise ValueError('benchmarkRows is empty or not a list')
    chunks = parse_rsc_chunks(payload)
    rows = [resolve_rsc_refs(item, chunks) for item in raw_rows]
    out, seen_labels = {}, set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError(f'non-object benchmarkRow: {type(row).__name__}')
        rid = row.get('id')
        label = row.get('displayLabel')
        if not isinstance(rid, str) or not rid:
            raise ValueError(f'coding-agent row without id: {label!r}')
        if not isinstance(label, str) or not label:
            raise ValueError(f'coding-agent row {rid} without displayLabel')
        if rid in out:
            raise ValueError(f'duplicate coding-agent row id {rid}')
        if label in seen_labels:
            raise ValueError(f'duplicate coding-agent displayLabel {label!r}')
        seen_labels.add(label)

        evals = row.get('evals')
        if not isinstance(evals, list):
            raise ValueError(f'coding-agent row {rid} missing evals list')
        eval_scores = {}
        wsum = wtot = 0.0
        for ev in evals:
            if not isinstance(ev, dict):
                continue
            ds = ev.get('datasetIndexName')
            mean = ev.get('mean') if isinstance(ev.get('mean'), dict) else {}
            reward = mean.get('reward')
            weight = ev.get('weight')
            if isinstance(ds, str) and is_number(reward) and 0.0 <= reward <= 1.0:
                eval_scores[ds] = float(reward)
                if is_number(weight) and weight > 0:
                    wsum += float(weight) * float(reward)
                    wtot += float(weight)
        idx_score = row.get('indexScore')
        if is_number(idx_score) and wtot > 0:
            if not math.isclose(wsum / wtot, float(idx_score), abs_tol=1e-6, rel_tol=0.0):
                raise ValueError(f'coding-agent indexScore contradicts eval rewards for {label!r}')

        is_router = bool(row.get('isRouter'))
        model_obj = row.get('model') if isinstance(row.get('model'), dict) else None
        model_name = None if (is_router or not model_obj) else model_obj.get('name')
        if model_name is not None and (not isinstance(model_name, str) or not model_name.strip()):
            model_name = None

        row_mean = row.get('mean') if isinstance(row.get('mean'), dict) else {}
        raw_cost = row_mean.get('costUsd')
        cost_task = float(raw_cost) if is_number(raw_cost) and raw_cost > 0 else None

        rec = {
            'name': label,
            'agent_name': row.get('agentName') or '',
            'model_name': model_name,
            'is_router': is_router,
            'is_unavailable': bool(row.get('isUnavailable')),
            'cost_task': cost_task,
        }
        if 'frontiercode-v2.0' in eval_scores:
            rec['frontiercode_v20'] = eval_scores['frontiercode-v2.0']
        if 'terminal-bench-v4' in eval_scores:
            rec['terminalbench_v41'] = eval_scores['terminal-bench-v4']
        out[rid] = rec
    return out


CA_TABLE_NAMES = {
    'FrontierCode-AA 2.0': 'frontiercode-2-0',
    'FrontierCode 2.0': 'frontiercode-2-0',
    'Terminal-Bench 4.1': 'terminalbench-4-1',
}


def parse_coding_agent_methodology(raw):
    """Parse Coding Agent Index version and required benchmark task counts."""
    text = _td_text(raw)
    m_ver = re.search(r'Coding Agent Index\s+v(\d+\.\d+)', text)
    version = m_ver.group(1) if m_ver else None
    tasks = {}
    for tr in re.findall(r'<tr[^>]*>(.*?)</tr>', raw, re.S):
        cells = [_td_text(c) for c in re.findall(r'<td[^>]*>(.*?)</td>', tr, re.S)]
        if len(cells) < 3:
            continue
        slug = CA_TABLE_NAMES.get(cells[0])
        if slug is None:
            continue
        m_t = re.search(r'^(\d[\d,]*)', cells[2])
        if m_t:
            tasks[slug] = int(m_t.group(1).replace(',', ''))
    return {'version': version, 'tasks': tasks}


def load_coding_agent_methodology(cache_dir, max_age_h=12):
    """Verify AA Coding Agent Index v2.1 includes FrontierCode-AA 2.0 and Terminal-Bench 4.1."""
    DATA.mkdir(exist_ok=True)
    try:
        raw = fetch(CODING_AGENTS_METHOD_URL,
                    pathlib.Path(cache_dir) / 'coding-agents-methodology.html',
                    max_age_h)
    except Exception as exc:
        print(f'FATAL: could not fetch AA Coding Agents methodology page: {exc}', file=sys.stderr)
        sys.exit(1)
    parsed = parse_coding_agent_methodology(raw)
    required = {'frontiercode-2-0', 'terminalbench-4-1'}
    tasks = parsed['tasks']
    if (parsed['version'] != '2.1' or set(tasks) != required
            or any(type(v) is not int or v <= 0 for v in tasks.values())):
        print(f'FATAL: AA Coding Agents methodology unparseable or drifted '
              f'(version={parsed["version"]!r}, tasks={tasks}). Refusing to publish.',
              file=sys.stderr)
        sys.exit(1)
    return parsed, f'live (AA Coding Agent Index v{parsed["version"]} methodology page, parsed this run)'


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
    'critptAgenticHard': 'critpt-v2-hard',
    'omniscienceAccuracy': 'omniscience-accuracy',
    'omniscienceNonHallucination': 'omniscience-non-hallucination',
}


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
            or (key == 'omniscience' and not -100. <= value <= 100.)
            or (key == 'safetyIndex' and not 0. <= value <= 100.)):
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
    if key == 'safetyIndex':
        cand = record.get('safetyIndex')
        if not is_number(cand):
            cand = record.get('score')
        return cand if is_number(cand) and 0. <= cand <= 100. else None
    cand = record.get('score')
    return cand if is_number(cand) else None


def parse_eval_api(raw, kind):
    """Parse AA public ``/api/evaluations/<slug>/models`` JSON into ``{id: dict}``.

    Enforces unique non-empty ``id`` and ``name`` across records, strict score
    bounds, Omniscience Net Score formula consistency, and Safety Index
    ``safetyIndex == score`` consistency.
    """
    items = json.loads(raw)
    if not isinstance(items, list) or not items:
        raise ValueError(f'{kind} API payload is empty or not a list')
    out, seen_names = {}, set()
    for rec in items:
        if not isinstance(rec, dict):
            raise ValueError(f'non-object record in {kind} API payload')
        mid = rec.get('id')
        name = rec.get('name')
        if not isinstance(mid, str) or not mid:
            raise ValueError(f'{kind} API record missing id: {name!r}')
        if not isinstance(name, str) or not name:
            raise ValueError(f'{kind} API record {mid} missing name')
        if mid in out:
            raise ValueError(f'duplicate id {mid} in {kind} API payload')
        if name in seen_names:
            raise ValueError(f'duplicate name {name!r} in {kind} API payload')
        seen_names.add(name)

        entry = {'id': mid, 'name': name, 'slug': rec.get('slug'),
                 'deprecated': bool(rec.get('deprecated'))}
        if kind == 'omniscience':
            acc = rec.get('accuracy')
            halluc = rec.get('hallucinationRate')
            net = rec.get('score')
            if is_number(acc) and 0.0 <= acc <= 1.0:
                entry['omniscience_v11_accuracy'] = float(acc)
            if is_number(halluc) and 0.0 <= halluc <= 1.0:
                entry['omniscience_v11_non_hallucination'] = float(1.0 - halluc)
            if is_number(net) and -100.0 <= net <= 100.0:
                entry['omniscience_v11_combined'] = float(net)
            if all(k in entry for k in ('omniscience_v11_accuracy',
                                        'omniscience_v11_non_hallucination',
                                        'omniscience_v11_combined')):
                a = entry['omniscience_v11_accuracy']
                nh = entry['omniscience_v11_non_hallucination']
                expected = 100.0 * (a - (1.0 - a) * (1.0 - nh))
                if not math.isclose(entry['omniscience_v11_combined'], expected,
                                    abs_tol=1e-6, rel_tol=0.0):
                    raise ValueError(f'AA-Omniscience v1.1 net contradicts components for {name!r}')
        elif kind == 'critpt-v2-hard':
            sc = rec.get('score')
            if is_number(sc) and 0.0 <= sc <= 1.0:
                entry['critpt_v2_hard'] = float(sc)
        elif kind == 'safety-index':
            si = rec.get('safetyIndex')
            sc = rec.get('score')
            if si is not None:
                if not is_number(si) or not (0.0 <= si <= 100.0):
                    raise ValueError(f'invalid safetyIndex {si!r} for {name!r}')
                if sc is not None:
                    if not is_number(sc) or not math.isclose(float(si), float(sc), abs_tol=1e-6, rel_tol=0.0):
                        raise ValueError(f'safetyIndex {si!r} disagrees with score {sc!r} for {name!r}')
                entry['safety_index'] = float(si)
        else:
            raise ValueError(f'unknown evaluation API kind: {kind!r}')
        out[mid] = entry
    return out


def validate_name_id_consistency(*id_maps):
    """Fail closed if the same model display name maps to two different AA UUIDs across sources."""
    name_to_id = {}
    for mapping in id_maps:
        for mid, rec in mapping.items():
            name = rec.get('name')
            if not isinstance(name, str) or not name:
                continue
            prev = name_to_id.get(name)
            if prev is not None and prev != mid:
                raise ValueError(f'model name {name!r} maps to conflicting AA ids {prev} vs {mid}')
            name_to_id[name] = mid
    return len(name_to_id)


def _cross_check_field(primary, reference, field, tol=1e-6):
    checked = bad = 0
    for mid, ref_val in reference.items():
        if ref_val is None or mid not in primary:
            continue
        got = primary[mid].get(field)
        if got is None:
            continue
        checked += 1
        if abs(float(got) - float(ref_val)) > tol:
            bad += 1
    return checked, bad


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


def scrape(max_age_h=12, ca_meta=None):
    """Scrape AA Coding Agents v2.1, Intelligence Index (Omniscience & CritPt v2 Hard),
    and AA Safety Index, cross-checking every source fail-closed.

    Returns ({coding_agent_row_id: candidate_dict}, report_dict).
    """
    report = {}
    if not ca_meta or ca_meta.get('version') != '2.1':
        raise ValueError('ca_meta (Coding Agent Index v2.1) is required — call load_coding_agent_methodology() first')

    # 1. Primary candidate universe: AA Coding Agent Index v2.1 benchmarkRows
    try:
        ca_raw = fetch(CODING_AGENTS_URL, DATA / 'coding-agents.html', max_age_h)
        ca_text = _td_text(ca_raw)
        if ('Coding Agent Index v2.1' not in ca_text
                or 'FrontierCode-AA 2.0' not in ca_text
                or 'Terminal-Bench 4.1' not in ca_text):
            raise ValueError('coding-agents page missing expected v2.1 / FrontierCode-AA 2.0 / Terminal-Bench 4.1 markers')
        candidates = coding_agent_records(flight(ca_raw))
    except Exception as exc:
        report['agents/coding-agents'] = f'FAILED: {exc}'
        return {}, report
    fc_n = sum(1 for c in candidates.values() if 'frontiercode_v20' in c)
    tb_n = sum(1 for c in candidates.values() if 'terminalbench_v41' in c)
    cost_n = sum(1 for c in candidates.values() if c.get('cost_task') is not None)
    report['agents/coding-agents'] = (
        f'validated ({len(candidates)} rows — frontiercode_v20:{fc_n}, '
        f'terminalbench_v41:{tb_n}, priced:{cost_n}, indexScore verified)')

    # 2. Active Intelligence Index leaderboard (cross-check anchor for Omniscience & CritPt v2 Hard)
    try:
        lb_raw = fetch(MODELS_PAGE, DATA / 'leaderboards-models.html', max_age_h)
        lb_records = leaderboard_records(flight(lb_raw))
        net_checked = validate_omniscience_consistency(lb_records)
        if not net_checked:
            raise ValueError('AA-Omniscience v1.1 net consistency check unavailable')
        report['leaderboards/models'] = f'validated ({len(lb_records)} active records, {net_checked} Omniscience triples)'
    except Exception as exc:
        report['leaderboards/models'] = f'FAILED: {exc}'
        return {}, report

    # 3. Full public evaluation JSON APIs (covering active + deprecated Coding Agent models)
    eval_apis = {}
    api_specs = [
        ('omniscience', 'omniscience', 'api-omniscience.json'),
        ('critpt-v2-hard', 'critpt-v2-hard', 'api-critpt-v2-hard.json'),
        ('artificial-analysis-safety-index', 'safety-index', 'api-safety-index.json'),
    ]
    for api_slug, kind, filename in api_specs:
        try:
            raw = fetch(EVAL_API_BASE + f'{api_slug}/models', DATA / filename, max_age_h)
            eval_apis[kind] = parse_eval_api(raw, kind)
            report[f'api/{api_slug}'] = f'loaded ({len(eval_apis[kind])} models)'
        except Exception as exc:
            report[f'api/{api_slug}'] = f'FAILED: {exc}'
            eval_apis[kind] = {}
        time.sleep(0.25)

    # Verify cross-source exact model-name -> UUID identity uniqueness.
    try:
        n_ident = validate_name_id_consistency(lb_records, *eval_apis.values())
        report['identity/name-uuid'] = f'validated ({n_ident} unique names, 0 conflicts)'
    except Exception as exc:
        report['identity/name-uuid'] = f'FAILED: {exc}'
        return {}, report

    # 4. Cross-check Omniscience & CritPt v2 Hard APIs against /leaderboards/models by UUID id
    lb_field_checks = [
        ('omniscience', 'omniscience_v11_accuracy', 'omniscienceAccuracy'),
        ('omniscience', 'omniscience_v11_non_hallucination', 'omniscienceNonHallucination'),
        ('omniscience', 'omniscience_v11_combined', 'omniscience'),
        ('critpt-v2-hard', 'critpt_v2_hard', 'critptAgenticHard'),
    ]
    for kind, field, lb_key in lb_field_checks:
        ref = {mid: _score_value(rec, lb_key) for mid, rec in lb_records.items()}
        checked, bad = _cross_check_field(eval_apis[kind], ref, field)
        rkey = f'leaderboard-check/{field}'
        if checked and bad:
            for rec in eval_apis[kind].values():
                rec.pop(field, None)
            report[rkey] = f'REJECTED ({bad}/{checked} mismatched vs /leaderboards/models)'
        elif not checked:
            report[rkey] = 'validation UNAVAILABLE (no overlapping leaderboard scores)'
        else:
            report[rkey] = f'validated ({checked} checked vs /leaderboards/models)'

    # 5. Cross-check all three evaluation APIs against their SSR /evaluations/* pages
    ssr_specs = [
        ('omniscience', 'omniscience', None, [
            'omniscience_v11_accuracy',
            'omniscience_v11_non_hallucination',
            'omniscience_v11_combined',
        ]),
        ('critpt-v2', 'critpt-v2-hard', EVAL_BLOCK_SLUG.get('critpt-v2'), ['critpt_v2_hard']),
        ('artificial-analysis-safety-index', 'safety-index', None, ['safety_index']),
    ]
    for page_slug, kind, block_slug, fields in ssr_specs:
        try:
            raw = fetch(BASE + page_slug, DATA / f'{page_slug}.html', max_age_h)
            parsed, scoped = evaluation_records(flight(raw), page_slug=page_slug, block_slug=block_slug)
        except Exception as exc:
            for field in fields:
                report[f'ssr-check/{field}'] = f'validation FAILED: {exc}'
            time.sleep(0.25)
            continue
        for field in fields:
            ref = {mid: _evaluation_score(rec, field, scoped=scoped) for mid, rec in parsed.items()}
            checked, bad = _cross_check_field(eval_apis[kind], ref, field)
            rkey = f'ssr-check/{field}'
            if checked and bad:
                for rec in eval_apis[kind].values():
                    rec.pop(field, None)
                report[rkey] = f'REJECTED ({bad}/{checked} mismatched vs /evaluations/{page_slug})'
            elif not checked:
                report[rkey] = f'validation UNAVAILABLE (no overlapping scores on /evaluations/{page_slug})'
            else:
                report[rkey] = f'validated ({checked} checked vs /evaluations/{page_slug})'
        time.sleep(0.25)

    # 6. Exact-name join from Coding Agent candidate model_name -> Omniscience, CritPt v2 Hard, Safety Index
    omni_by_name = {rec['name']: rec for rec in eval_apis['omniscience'].values()}
    critpt_by_name = {rec['name']: rec for rec in eval_apis['critpt-v2-hard'].values()}
    safety_by_name = {rec['name']: rec for rec in eval_apis['safety-index'].values()}

    for rid, cand in candidates.items():
        mname = cand.get('model_name')
        if not mname or cand.get('is_router'):
            continue
        om = omni_by_name.get(mname)
        if om:
            for field in ('omniscience_v11_accuracy', 'omniscience_v11_non_hallucination', 'omniscience_v11_combined'):
                if field in om:
                    cand[field] = om[field]
        cp = critpt_by_name.get(mname)
        if cp and 'critpt_v2_hard' in cp:
            cand['critpt_v2_hard'] = cp['critpt_v2_hard']
        si = safety_by_name.get(mname)
        if si and 'safety_index' in si:
            cand['safety_index'] = si['safety_index']

    return candidates, report


# ---------------------------------------------------------------------------
# Live Intelligence Index weights — parsed from AA's methodology page on
# every run. No hardcoded fallback: if the page is unreachable or its table
# cannot be parsed, the run dies (see load_ii_benchmarks).
# ---------------------------------------------------------------------------
def _td_text(td):
    return htmllib.unescape(re.sub(r'<[^>]+>', '', td)).strip()


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------
def _tie(row):
    """Tie-break for equal displayed scores: display name, then stable row key."""
    return (str(row.get('name', '')).casefold(), row['slug'])


def zscore_battery(models, battery=BATTERY, signs=None):
    """Normalize every component over the exact same surviving complete cohort.

    Only candidates with finite scores on ALL components in ``battery`` enter
    any normalization pool or receive a SoftMinZ score. ``signs`` may specify
    ``-1`` for a component (e.g. AA Safety Index in inverted ``-z`` mode),
    which negates that component's z-score before SoftMinZ aggregation.
    """
    signs = signs or {}
    rows = []
    for slug, d in models.items():
        r = {'slug': slug, 'name': d.get('name', slug)}
        for f in battery:
            r[f] = d.get(f)
        r['cost_task'] = d.get('cost_task')
        rows.append(r)

    complete = [r for r in rows if all(is_number(r.get(f)) for f in battery)]
    zstats = {}
    for f in battery:
        vals = [r[f] for r in complete]
        if len(vals) >= 5:
            mu = sum(vals) / len(vals)
            sd = (sum((v - mu) ** 2 for v in vals) / (len(vals) - 1)) ** 0.5
            if sd > 0:
                zstats[f] = (mu, sd)

    k_count = len(battery)
    for r in rows:
        r['zscores'] = {}
        r['battery_ok'] = all(is_number(r.get(f)) for f in battery)
        if r['battery_ok'] and set(zstats) == set(battery):
            for f in battery:
                sign = float(signs.get(f, 1.0))
                r['zscores'][f] = sign * (r[f] - zstats[f][0]) / zstats[f][1]
            zs = [r['zscores'][f] for f in battery]
            r['softminz'] = round(-math.log(sum(math.exp(-z) for z in zs) / k_count), 2)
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
def make_chart(ranked, front, out_path, title_suffix=''):
    pts = [r for r in ranked if r.get('cost_task') and r.get('softminz') is not None]
    fig, ax = plt.subplots(figsize=(11.8, 6.8))
    ax.scatter([r['cost_task'] for r in pts], [r['softminz'] for r in pts],
               s=36, color='#c7d0d9', alpha=0.8, zorder=2,
               label=f'Other plotted candidates (N={len(pts) - len(front)})')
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
                   label=f'{i + 1}. {r["name"][:58]}  (${r["cost_task"]:.3f})')
    ax.set_xscale('log')
    ax.set_xlabel('AA Coding Agent cost per task (USD, log scale)')
    ax.set_ylabel(r'SoftMinZ = $-\ln\left[\frac{1}{K}\sum_{b=1}^{K} e^{-z_b}\right]$'
                  ' (soft-min of cohort z-scores)')
    title = 'SoftMinZ vs AA Coding Agent cost per task'
    if title_suffix:
        title += f' — {title_suffix}'
    ax.set_title(title, fontweight='bold', loc='left', fontsize=11.5)
    ax.xaxis.set_major_formatter(FuncFormatter(
        lambda v, _: f'${v:g}' if v >= 1 else f'${v:.3f}'.rstrip('0')))
    ax.grid(alpha=0.22)
    ax.legend(loc='center left', bbox_to_anchor=(1.005, 0.5), fontsize=8.0,
              title='Pareto frontier — cheapest first', title_fontsize=8.6,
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
@media (max-width:600px) {
  .seg { max-width:100%; }
  .seg a { min-width:0; padding:7px 8px; font-size:13px; line-height:1.4; }
  .wrap { overflow-wrap:anywhere; }
}
.seg a + a { border-left:1px solid var(--line); }
.seg a.on, .seg a:active { background:var(--accent); color:#fff; font-weight:600; }
/* No-JS ranking sort toggle in the default view (split-off): :target swaps which table is visible. */
#rank-smz-anchor, #rank-cost-anchor { position:relative; top:-90px; visibility:hidden; }
#split-off-cost-table { display:none; }
#rank-cost-anchor:target ~ #split-off-cost-table { display:block; }
#rank-cost-anchor:target ~ #split-off-smz-table { display:none; }
#rank-cost-anchor:target ~ .sortctl .seg a[href="#rank-cost-anchor"] { background:var(--accent); color:#fff; font-weight:600; }
#rank-cost-anchor:target ~ .sortctl .seg a[href="#rank-smz-anchor"] { background:#fff; color:var(--ink); font-weight:500; }
#ranknote { color:var(--mut); font-size:13px; }
#rank-cost-anchor:target ~ .sortctl #ranknote { display:none; }
#rank-cost-anchor:target ~ .sortctl #ranknote-cost { display:inline; }
#ranknote-cost { display:none; color:var(--mut); font-size:13px; }
.note { color:var(--mut); font-size:13.5px; }
footer { margin-top:48px; padding-top:16px; border-top:1px solid var(--line);
         color:var(--mut); font-size:13.5px; }
code { background:#eef2f6; border-radius:4px; padding:1px 5px; font-size:.92em; }
section[data-h2h] { scroll-margin-top:20px; }
section[data-h2h] fieldset { border:0; padding:0; margin:0 0 12px; min-width:0; }
section[data-h2h] fieldset legend { font-weight:600; margin-bottom:8px; }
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


def esc(s):
    return htmllib.escape(str(s), quote=True)


def fmt_cost(v):
    return '—' if v is None else f'${v:.4f}'


def comparison_data(ranked, battery=BATTERY, signs=None):
    """Export full-precision single-cohort z-scores, never pair-normalize."""
    models = []
    for row in ranked:
        zs = [float(row['zscores'][b]) for b in battery]
        models.append({
            'slug': str(row['slug']),
            'name': str(row['name']),
            'z': zs,
            'mean_z': statistics.mean(zs),
            'worst_z': min(zs),
            'softminz': row['softminz'],
            'cost_task': row.get('cost_task'),
        })
    default_a = models[0]['slug'] if models else None
    default_b = models[1]['slug'] if len(models) > 1 else default_a
    return {
        'cohort_size': len(models),
        'generated': TODAY,
        'components': [{'key': b, 'label': component_label(b, signs)} for b in battery],
        'models': models,
        'default_a': default_a,
        'default_b': default_b,
    }


def _comparison_number(value, signed=False, places=3):
    value = 0. if abs(value) < .5 * 10 ** (-places) else value
    text = f'{value:.{places}f}'.replace('-', '−')
    return ('+' if signed and value > 0 else '') + text


def render_head_to_head(ranked, prefix='h2h-split-off', battery=BATTERY,
                        signs=None, set_label='separate Omniscience · Safety off',
                        section_id='head-to-head-split-off', with_script=False):
    data = comparison_data(ranked, battery, signs=signs)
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
        rows.append(
            f'<tr data-component="{esc(component["key"])}"><th scope="row">{esc(component["label"])}</th>'
            f'<td class="num">{_comparison_number(az)}</td><td class="num">{_comparison_number(bz)}</td>'
            f'<td class="num {cls}" aria-label="{esc(display + ", " + winner)}">{display}</td></tr>')

    summary = []
    for key, label, places in [('mean_z', 'Mean z', 3), ('worst_z', 'Worst z', 3),
                               ('softminz', 'SoftMinZ', 2), ('cost_task', 'Cost per task', 4)]:
        tag = {'mean_z': 'mean', 'worst_z': 'worst', 'softminz': 'score', 'cost_task': 'cost'}[key]
        cells = []
        for side, model in [('a', a), ('b', b)]:
            value = fmt_cost(model[key]) if key == 'cost_task' else _comparison_number(model[key], places=places)
            cells.append(f'<td class="num" id="{p}-{tag}-{side}">{value}</td>')
        summary.append(f'<tr><th scope="row">{label}</th>' + ''.join(cells) + '</tr>')

    payload = json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(',', ':'))
    payload = payload.replace('<', r'\u003c').replace('>', r'\u003e').replace('&', r'\u0026')
    section = f'''<section id="{section_id}" data-h2h="{p}" aria-labelledby="{p}-title">
<h2 id="{p}-title">Head-to-head comparison</h2>
<p class="note">Choose any two scored model–harness–reasoning candidates, including unpriced candidates.
All z-scores use the {len(battery)} components ({esc(set_label)}) over this view's exact same {data['cohort_size']}-candidate complete cohort;
selecting a pair does not recalculate the normalization.</p>
<fieldset id="{p}-controls" disabled><legend>Choose candidates</legend>
<div class="h2h-controls">
<label for="{p}-model-a">Candidate A<select id="{p}-model-a" name="model-a">{options(a['slug'])}</select></label>
<label for="{p}-model-b">Candidate B<select id="{p}-model-b" name="model-b">{options(b['slug'])}</select></label>
<button type="button" id="{p}-swap">Swap candidates</button>
</div></fieldset>
<p><strong>Δz = Candidate A − Candidate B.</strong> Positive favors A; negative favors B.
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
<noscript><p class="note">Interactive candidate selection requires JavaScript. The default comparison above remains readable without it.</p></noscript>
<script type="application/json" id="{p}-data">{payload}</script>
</section>'''
    if with_script:
        script = (HERE / 'head_to_head.js').read_text()
        section += f'\n<script>{script}</script>'
    return section


def build_html(view_results, report, candidates, ca_meta, ca_source):
    default_ranked, default_front, default_stats, _ = view_results['split-off']
    n_default = len(default_ranked)
    n_measured = len(candidates)
    n_default_priced = sum(1 for r in default_ranked if r.get('cost_task') is not None)
    n_safety = len(view_results['split-pos'][0])

    def table_rows(rows, frontier_slugs):
        out = []
        for r in rows:
            cls = ' class="frontier"' if r['slug'] in frontier_slugs else ''
            out.append(
                f'<tr{cls}><td>{esc(r["name"])}</td>'
                f'<td class="num">{r["softminz"]:.2f}</td>'
                f'<td class="num">{fmt_cost(r.get("cost_task"))}</td></tr>')
        return '\n'.join(out)

    tbl_head = ('<thead><tr><th>Harness &amp; model (reasoning)</th><th class="num">SoftMinZ</th>'
                '<th class="num">Cost per task</th></tr></thead>')

    view_blocks = []
    for v in VIEWS:
        key = v['key']
        battery = v['battery']
        signs = v['signs']
        ranked, front, stats, image = view_results[key]
        front_slugs = {r['slug'] for r in front}
        n_scored = len(ranked)
        n_priced = sum(1 for r in ranked if r.get('cost_task') is not None)
        n_unpriced = n_scored - n_priced
        n_front = len(front)
        n_other = n_priced - n_front
        ordered_smz = sorted(ranked, key=lambda r: (-r['softminz'], *_tie(r)))
        ordered_cost = sorted(ranked, key=lambda r: (
            r.get('cost_task') is None, r.get('cost_task') or 0, -r['softminz'], *_tie(r)))

        h2h = render_head_to_head(
            ordered_smz,
            prefix='h2h-' + key,
            battery=battery,
            signs=signs,
            set_label=v['label'],
            section_id='head-to-head-' + key,
            with_script=False,
        )

        stat_rows = []
        for b in battery:
            sign_txt = '−z (inverted)' if signs.get(b, 1) < 0 else '+z'
            stat_rows.append(
                f'<tr><td>{esc(component_label(b, signs))}</td>'
                f'<td>{sign_txt}</td>'
                f'<td class="num">{stats[b][0]:.6f}</td>'
                f'<td class="num">{stats[b][1]:.6f}</td></tr>')
        stat_html = ''.join(stat_rows)

        unpriced_note = (
            f' ({n_priced} plotted priced + {n_unpriced} unpriced shown as — and omitted from the log-cost chart)'
            if n_unpriced else f' (all {n_priced} priced and plotted)'
        )
        is_default = key == 'split-off'
        div_style = '' if is_default else ' style="display:none"'
        if is_default:
            sort_block = (
                '<span id="rank-smz-anchor"></span><span id="rank-cost-anchor"></span>\n'
                '<div class="sortctl">\n'
                '  <label>Rank by</label>\n'
                '  <span class="seg">\n'
                '    <a class="on" href="#rank-smz-anchor" data-sort="smz" aria-pressed="true">Highest SoftMinZ</a>'
                '<a href="#rank-cost-anchor" data-sort="cost" aria-pressed="false">Lowest cost per task</a>\n'
                '  </span>\n'
                '  <span id="ranknote">Best candidate first (highest SoftMinZ).</span>\n'
                '  <span id="ranknote-cost">Cheapest candidate first (lowest AA Coding Agent cost per task).</span>\n'
                '</div>'
            )
            cost_style = ''
        else:
            sort_block = (
                '<div class="sortctl"><label>Rank by</label><span class="seg">'
                '<a href="#" data-sort="smz" class="on" aria-pressed="true">Highest SoftMinZ</a>'
                '<a href="#" data-sort="cost" aria-pressed="false">Lowest cost per task</a>'
                '</span></div>'
            )
            cost_style = ' style="display:none"'

        view_blocks.append(f'''<div id="view-{key}" class="mode-view"{div_style}>
<div data-plot="h2h-{key}" hidden></div>
<img class="plot" alt="{len(battery)}-component SoftMinZ ({esc(v['label'])}) vs AA Coding Agent cost per task, Pareto frontier" src="data:image/png;base64,{image}">
<p class="note"><strong>N = {n_scored}</strong> complete candidates{unpriced_note}; <strong>K = {len(battery)}</strong> components ({esc(v['label'])}). Plotted points: {n_front} Pareto frontier (bold rows) + {n_other} other plotted candidates. Missing or non-positive cost prevents placement on a log-cost axis and sorts last in cost view.</p>
{sort_block}
<div class="tblwrap" id="{key}-smz-table"><table>{tbl_head}<tbody>
{table_rows(ordered_smz, front_slugs)}
</tbody></table></div>
<div class="tblwrap" id="{key}-cost-table"{cost_style}><table>{tbl_head}<tbody>
{table_rows(ordered_cost, front_slugs)}
</tbody></table></div>
{h2h}
<h3>Cohort statistics — {esc(v['label'])} (N = {n_scored}, K = {len(battery)})</h3>
<table><thead><tr><th>Score component</th><th>Direction</th><th class="num">Cohort mean (μ)</th><th class="num">Sample SD (s, N−1)</th></tr></thead><tbody>{stat_html}</tbody></table>
</div>''')

    all_views_html = '\n'.join(view_blocks)
    scripts = (HERE / 'head_to_head.js').read_text()
    controls_script = (HERE / 'view_controls.js').read_text()
    plot_script = (HERE / 'interactive_plot.js').read_text()
    plot_css = (HERE / 'interactive_plot.css').read_text()

    fc_tasks = ca_meta['tasks']['frontiercode-2-0']
    tb_tasks = ca_meta['tasks']['terminalbench-4-1']
    ca_ver = ca_meta['version']

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SoftMinZ — Coding Agent &amp; Reasoning Index</title>
<meta name="description" content="SoftMinZ ranks model–harness–reasoning combinations from Artificial Analysis Coding Agents (FrontierCode-AA 2.0, Terminal-Bench 4.1) and Intelligence Index evaluations (AA-Omniscience v1.1, CritPt v2 Hard), with optional AA Safety Index (+z/−z) and Omniscience mode toggles, against AA Coding Agent cost per task.">
<meta property="og:title" content="SoftMinZ — Coding Agent &amp; Reasoning Index">
<meta property="og:description" content="Model–harness–reasoning combinations ranked by SoftMinZ across FrontierCode-AA 2.0, Terminal-Bench 4.1, CritPt v2 Hard, and AA-Omniscience v1.1 (with optional AA Safety Index toggle) vs AA Coding Agent cost per task.">
<meta property="og:type" content="website">
<meta property="og:url" content="https://softminz.org/">
<meta property="og:image" content="https://softminz.org/softminz_pareto.png">
<link rel="icon" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'><rect width='64' height='64' rx='12' fill='%230f2a43'/><text x='32' y='45' font-family='sans-serif' font-size='40' font-weight='700' fill='white' text-anchor='middle'>Z</text></svg>">
<style>{CSS}
{plot_css}</style>
</head>
<body>
<div class="wrap">
<h1>SoftMinZ — Coding Agent &amp; Reasoning Index</h1>
<p class="sub">Generated {TODAY} · {n_default} model–harness–reasoning candidates scored in the default view from {n_measured} evaluated in the
<a href="{CODING_AGENTS_URL}">Artificial Analysis Coding Agent Index v{esc(ca_ver)}</a> · AA Coding Agent cost per task</p>

<h2>Full ranking</h2>
<p class="note">Ranks <strong>model–harness–reasoning combinations</strong> on four core benchmarks —
<strong>FrontierCode-AA 2.0</strong> and <strong>Terminal-Bench 4.1</strong> from the Coding Agent Index, paired with the underlying model's
<strong>CritPt v2 (Hard Subset)</strong> and <strong>AA-Omniscience v1.1</strong> scores from AA's Intelligence Index evaluations — plus an optional
<strong>AA Safety Index</strong> toggle (not counted, counted <code>+z</code>, or inverted <code>−z</code>).
Every view computes all component z-scores strictly over its own single surviving complete set of candidates.
Bold rows are that view's Pareto frontier members.</p>
<div id="ranking">
<div class="sortctl" id="mode-controls" hidden>
  <label>Omniscience metric</label><span class="seg">
  <a href="#" data-mode="split" class="on" aria-pressed="true">Separate rates</a><a href="#" data-mode="combined" aria-pressed="false">Combined Net Score</a></span>
</div>
<div class="sortctl" id="safety-controls" hidden>
  <label>AA Safety Index</label><span class="seg">
  <a href="#" data-safety="off" class="on" aria-pressed="true">Not counted</a><a href="#" data-safety="pos" aria-pressed="false">Counted (+z)</a><a href="#" data-safety="neg" aria-pressed="false">Inverted (−z)</a></span>
</div>
<noscript><p class="note">Without JavaScript, only the default 5-component view (separate Omniscience rates, AA Safety Index not counted) and its SoftMinZ/cost sort toggle are available; switching Omniscience/Safety modes or changing head-to-head selections requires JavaScript.</p></noscript>
{all_views_html}
<script>{scripts}
{controls_script}
{plot_script}</script>
</div>

<h2>What SoftMinZ measures</h2>
<p>SoftMinZ evaluates <strong>model–harness–reasoning-level combinations</strong> rather than standalone models.
Each candidate originates from the primary leaderboard table of the
<a href="{CODING_AGENTS_URL}">Artificial Analysis Coding Agent Index v{esc(ca_ver)}</a>:</p>
<ul>
  <li><a href="{CODING_AGENTS_URL}">FrontierCode-AA 2.0</a> ({fc_tasks} tasks) — harness-specific coding agent score.</li>
  <li><a href="{CODING_AGENTS_URL}">Terminal-Bench 4.1</a> ({tb_tasks} tasks) — harness-specific coding agent score.</li>
  <li><a href="{BENCH_URL['critpt_v2_hard']}">CritPt v2 (Hard Subset)</a> — joined by exact model and reasoning level from AA's Intelligence Index evaluation.</li>
  <li><a href="{BENCH_URL['omniscience_v11_accuracy']}">AA-Omniscience v1.1</a> — joined by exact model and reasoning level. Defaults to two separate components (<strong>accuracy</strong> and <strong>non-hallucination rate</strong> = 1 − hallucination rate, giving K = 5 core components); toggleable to AA's published <strong>Net Score</strong> (−100 to 100, giving K = 4 core components).</li>
  <li><a href="{BENCH_URL['safety_index']}">AA Safety Index</a> (optional toggle, 0–100 composite of CyberSecEval-AA, FORTRESS-AA, Iris Safety-AA, OR-Bench-AA, and AA-Safety-Adversarial) — joined by exact model and reasoning level. Can be <strong>not counted</strong> (default, N = {n_default}), <strong>counted (+z)</strong> (higher Safety Index helps, N = {n_safety}), or <strong>inverted (−z)</strong> (the negative of its z-score enters SoftMinZ so lower Safety Index / lower refusal helps, N = {n_safety}).</li>
</ul>
<p><strong>Cross-harness modeling choice:</strong> CritPt v2 (Hard Subset), AA-Omniscience v1.1, and AA Safety Index are evaluated by Artificial Analysis on the standalone model–reasoning variant rather than inside each coding agent harness. We take the explicit liberty of pairing each model–harness–reasoning candidate's harness-specific coding benchmarks with its exact model–reasoning evaluation scores. Multi-model routers and mismatched model releases (e.g. different dated checkpoints) are never joined; reasoning levels are never copied across variants.</p>

<h3>Single-cohort normalization &amp; SoftMinZ formula</h3>
<p>Strict completeness applies to every view: a candidate must have finite scores on <strong>every component K</strong> of the active view to be scored or enter any normalization pool. Partial profiles are excluded, never imputed. Crucially, <strong>all component means (μ<sub>b</sub>) and sample standard deviations (s<sub>b</sub>, using the N − 1 denominator) are computed solely over that view's surviving set of N complete model–harness–reasoning candidates</strong> — never from separate Intelligence Index versus Coding Agent subsets.</p>
<div class="math">z<sub>b</sub> = (x<sub>b</sub> − μ<sub>b</sub>) / s<sub>b</sub> &nbsp; (sample SD over the same N complete candidates, N − 1 denominator)<br>
z'<sub>b</sub> = −z<sub>b</sub> for AA Safety Index in inverted (−z) mode, else z<sub>b</sub><br>
Z = Σ<sub>b=1…K</sub> exp(−z'<sub>b</sub>) &nbsp; ; &nbsp; SoftMinZ = −ln(Z / K)</div>
<p>Dividing the partition function Z by K takes the mean of the K Boltzmann factors rather than a linear average of z-scores. A component's local sensitivity is exp(−z'<sub>b</sub>) / Z, so weaker components carry greater weight: balanced performance is rewarded, while strength on one benchmark cannot linearly cancel weakness on another. Because toggling AA Safety Index restricts the complete cohort (from N = {n_default} to N = {n_safety} today) and changes K, scores across different toggle states are not directly comparable.</p>
<p class="note">Candidates are taken from AA's primary Coding Agent Index table (<code>benchmarkRows</code>). AA's separate Harness Comparison side experiment (which runs 13 extra harnesses each on only GPT-6 Luna and GLM-5.3-Flash) is not merged into the primary cohort so those two models do not dominate the z-score distribution. Models still listed in the Coding Agent Index after rotation off AA's active Intelligence Index leaderboard are included whenever AA publishes their exact model–reasoning scores on its public evaluation endpoints.</p>

<h2>Cost per task</h2>
<p>Cost uses AA's published <strong>Coding Agent Index cost per task</strong> (<code>mean.costUsd</code>) directly — no custom cost formula. As documented in AA's <a href="{CODING_AGENTS_METHOD_URL}">Coding Agent benchmarking methodology</a>, this is the average pay-per-token API cost per task across the Coding Agent Index using provider token pricing and live cache-hit measurements (not consumer subscription plans).</p>
<p>Today {n_default_priced} of {n_default} scored candidates in the default view have a positive published cost. Candidates with missing or non-positive cost are still performance-ranked, display as <strong>—</strong>, sort last in cost view, and are excluded from the log-cost scatter plot and Pareto frontier (never treated as free).</p>

<h2>Reproducibility</h2>
<p class="note">Every upstream source is cross-checked fail-closed before replacing published artifacts: Coding Agent <code>benchmarkRows</code> are verified against each row's published <code>indexScore</code>; Coding Agent Index version and task counts are verified live from the <a href="{CODING_AGENTS_METHOD_URL}">AA Coding Agent methodology page</a> ({esc(ca_source)}); AA's full evaluation JSON endpoints for Omniscience, CritPt v2 Hard, and Safety Index are cross-checked by exact UUID against both the active <a href="{MODELS_PAGE}">model leaderboard</a> and each benchmark's SSR evaluation page (selecting the <code>critpt-v2-hard</code> container explicitly); Omniscience Net Score is algebraically verified against accuracy and non-hallucination rate; and exact model-name-to-UUID uniqueness is enforced across all sources.
Today's scrape: {esc('; '.join(f'{k}: {v}' for k, v in sorted(report.items())))}.
One script generates this page — see the <a href="{REPO_URL}">repository</a>.</p>

<footer>SoftMinZ watch · data ©
<a href="https://artificialanalysis.ai">Artificial Analysis</a> · generated {TODAY} ·
methodology and code in the <a href="{REPO_URL}">repository</a></footer>
</div>
</body>
</html>
"""


def main(max_age_h=12):
    DATA.mkdir(exist_ok=True)
    DOCS.mkdir(exist_ok=True)

    ca_meta, ca_source = load_coding_agent_methodology(DATA, max_age_h=max_age_h)
    print(f'Coding Agents methodology: {ca_source}', file=sys.stderr)
    for slug, tcount in sorted(ca_meta['tasks'].items()):
        print(f'  {slug:32s} tasks={tcount}', file=sys.stderr)

    print('Scraping Artificial Analysis...', file=sys.stderr)
    candidates, report = scrape(max_age_h=max_age_h, ca_meta=ca_meta)
    print(f'{len(candidates)} coding-agent rows scraped', file=sys.stderr)
    rejected = [k for k, v in report.items()
                if any(status in str(v) for status in ('REJECTED', 'FAILED', 'UNAVAILABLE'))]
    if rejected:
        print('FATAL: rejected/failed/unavailable gates:', ', '.join(rejected), file=sys.stderr)
        raise SystemExit(1)

    scored_views = {}
    for v in VIEWS:
        key = v['key']
        battery = v['battery']
        signs = v['signs']
        ranked, all_rows, stats = zscore_battery(candidates, battery, signs=signs)
        print(f'scored ({key}, K={len(battery)}): {len(ranked)} of {len(all_rows)}', file=sys.stderr)
        if not ranked or set(stats) != set(battery):
            print(f'FATAL: no complete {key} scored cohort/statistics; preserving published artifacts.',
                  file=sys.stderr)
            raise SystemExit(1)
        front = pareto(ranked, 'cost_task', 'softminz')
        print(f'pareto frontier ({key}): {len(front)}', file=sys.stderr)
        scored_views[key] = (ranked, front, stats)

    view_results = {}
    chart_bytes = {}
    for v in VIEWS:
        key = v['key']
        ranked, front, stats = scored_views[key]
        chart_path = DATA / v['chart']
        make_chart(ranked, front, chart_path, title_suffix=f"K={len(v['battery'])} · {v['label']}")
        raw_png = chart_path.read_bytes()
        chart_bytes[v['chart']] = raw_png
        view_results[key] = (ranked, front, stats, base64.b64encode(raw_png).decode())

    # Render the entire page (including both JS dependencies) before replacing
    # any published artifact. A late template or script failure preserves docs/.
    html = build_html(view_results, report, candidates, ca_meta, ca_source)
    for filename, content in chart_bytes.items():
        (DOCS / filename).write_bytes(content)
    cname = DOCS / 'CNAME'
    if not cname.exists():
        cname.write_text('softminz.org\n')
        print('restored docs/CNAME (custom-domain binding)', file=sys.stderr)
    page = DOCS / 'index.html'
    page.write_text(html)
    print(f'wrote {page} ({page.stat().st_size} bytes)', file=sys.stderr)

    for v in VIEWS:
        key = v['key']
        ranked, front, _, _ = view_results[key]
        print(f'\nTOP 5 ({key} — {v["label"]}, N={len(ranked)}, K={len(v["battery"])}):')
        for r in ranked[:5]:
            print(f"  {r['rank']:>3}. {r['name'][:52]:<52} SoftMinZ {r['softminz']:>6.2f}  {fmt_cost(r.get('cost_task'))}/task")
        print(f'PARETO FRONTIER ({key}, {len(front)}):')
        for r in front:
            print(f"  ${r['cost_task']:>7.4f}  SoftMinZ {r['softminz']:>6.2f}  {r['name']}")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fresh', action='store_true', help='bypass all source caches')
    args = parser.parse_args()
    main(max_age_h=0 if args.fresh else 12)
