"""Offline regression tests for the Coding Agent + Intelligence Index + Safety Index SoftMinZ contract."""
import json
import math
from pathlib import Path
import re
import statistics
import tempfile
import unittest
from unittest.mock import patch

import public_watch as w


def flight_page(record):
    return 'self.__next_f.push([1,' + json.dumps(json.dumps(record, separators=(',', ':'))) + '])'


def rsc_flight_lines(lines):
    payload = '\n'.join(lines) + '\n'
    return 'self.__next_f.push([1,' + json.dumps(payload) + '])'


def ca_row(row_id, agent, model_name, fc, tb, cost=2.5, swe=0.5, is_router=False, is_unavailable=False):
    evals = [
        {'datasetIndexName': 'frontiercode-v2.0', 'evaluationDatasetSlug': 'FrontierCode 2.0',
         'weight': 1 / 3, 'mean': {'reward': fc, 'inputTokens': 1000, 'outputTokens': 100}},
        {'datasetIndexName': 'swe-atlas-qna', 'evaluationDatasetSlug': 'SWE-Atlas-QnA',
         'weight': 1 / 3, 'mean': {'reward': swe, 'inputTokens': 1000, 'outputTokens': 100}},
        {'datasetIndexName': 'terminal-bench-v4', 'evaluationDatasetSlug': 'Terminal-Bench v4',
         'weight': 1 / 3, 'mean': {'reward': tb, 'inputTokens': 1000, 'outputTokens': 100}},
    ]
    idx_score = (fc + swe + tb) / 3
    return {
        'id': row_id,
        'agentName': agent,
        'displayLabel': f'{agent} - {model_name}',
        'model': None if is_router else {'name': model_name, 'release': {'shortName': model_name}},
        'isRouter': is_router,
        'isUnavailable': is_unavailable,
        'indexScore': idx_score,
        'mean': {'reward': idx_score, 'costUsd': cost},
        'evals': evals,
    }


def ca_methodology_html(version='v2.1', fc_label='FrontierCode-AA 2.0', tb_label='Terminal-Bench 4.1',
                        fc_tasks=132, tb_tasks=66):
    return (
        f'<h1>Artificial Analysis Coding Agent Index {version} Methodology</h1>'
        '<table>'
        '<tr><th>Evaluation</th><th>Field</th><th>Tasks</th><th>Attempts per task</th></tr>'
        f'<tr><td>{fc_label}</td><td>Software Engineering</td><td>{fc_tasks}</td><td>3</td></tr>'
        f'<tr><td>{tb_label}</td><td>Agentic Terminal Use</td><td>{tb_tasks}</td><td>3</td></tr>'
        '<tr><td>SWE-Atlas-QnA-AA</td><td>Repository Q&amp;A</td><td>124</td><td>3</td></tr>'
        '</table>'
    )


class CodingAgentParsingTests(unittest.TestCase):
    def test_resolves_rsc_path_refs_in_benchmark_rows(self):
        row0 = ca_row('ca-0', 'Codex', 'GPT-6.3 Astra (Max)', 0.45, 0.66, cost=6.20)
        row1 = ca_row('ca-1', 'Claude Code', 'Claude Opus 5.5 (Max)', 0.44, 0.65, cost=12.61)
        row2 = ca_row('ca-2', 'Antigravity CLI', 'Gemini 4 Neon (Xhigh)', 0.43, 0.65, cost=None, is_unavailable=True)
        # Mimic AA's actual RSC layout where benchmarkRows contains path refs into chunk 6a.
        lines = [
            '6a:' + json.dumps(['$', '$L1', None, {'children': ['$', '$L2', None, {'rows': [row0, row1]}]}]),
            '9b:' + json.dumps(['$', '$L3', None, {'benchmarkRows': [
                '$6a:props:children:props:rows:0',
                '$6a:props:children:props:rows:1',
                row2,
            ]}]),
        ]
        html = 'Coding Agent Index v2.1 · FrontierCode-AA 2.0 · Terminal-Bench 4.1 ' + rsc_flight_lines(lines)
        records = w.coding_agent_records(w.flight(html))
        self.assertEqual(set(records), {'ca-0', 'ca-1', 'ca-2'})
        self.assertEqual(records['ca-0']['name'], 'Codex - GPT-6.3 Astra (Max)')
        self.assertEqual(records['ca-0']['model_name'], 'GPT-6.3 Astra (Max)')
        self.assertAlmostEqual(records['ca-0']['frontiercode_v20'], 0.45)
        self.assertAlmostEqual(records['ca-0']['terminalbench_v41'], 0.66)
        self.assertAlmostEqual(records['ca-0']['cost_task'], 6.20)
        self.assertIsNone(records['ca-2']['cost_task'])

    def test_ignores_comparison_rows_and_preserves_harness_specific_identity(self):
        primary = ca_row('ca-codex', 'Codex', 'GPT-6 Luna (Max)', 0.24, 0.15, cost=0.19)
        extra = ca_row('ca-opencode', 'OpenCode', 'GPT-6 Luna (Max)', 0.22, 0.13, cost=0.16)
        payload = w.flight(flight_page({
            'benchmarkRows': [primary],
            'comparisons': [{'modelSlug': 'gpt-6-luna', 'rows': [primary, extra]}],
        }))
        records = w.coding_agent_records(payload)
        self.assertEqual(set(records), {'ca-codex'})

    def test_rejects_unresolved_ref_duplicate_id_duplicate_label_and_bad_index_score(self):
        good = ca_row('ca-0', 'Codex', 'Model A', 0.4, 0.6, cost=1.0)
        dup_id = ca_row('ca-0', 'Claude Code', 'Model B', 0.4, 0.6, cost=1.0)
        dup_label = ca_row('ca-1', 'Codex', 'Model A', 0.4, 0.6, cost=1.0)
        bad_idx = dict(good, indexScore=0.99)
        for bad_rows in (
            ['$6a:props:missing:0'],
            [good, dup_id],
            [good, dup_label],
            [bad_idx],
            [],
        ):
            payload = w.flight(flight_page({'benchmarkRows': bad_rows}))
            with self.subTest(bad_rows=str(bad_rows)[:80]), self.assertRaises(ValueError):
                w.coding_agent_records(payload)

    def test_router_and_nonpositive_cost_handled_safely(self):
        router = ca_row('ca-rtr', 'GitHub Copilot', 'Copilot Fusion', 0.46, 0.71, cost=4.13, is_router=True)
        zero_cost = ca_row('ca-z', 'Mirror', 'Beam 1.0', 0.05, 0.04, cost=0.0)
        neg_cost = ca_row('ca-n', 'Mirror', 'Beam 2.0', 0.05, 0.04, cost=-1.0)
        payload = w.flight(flight_page({'benchmarkRows': [router, zero_cost, neg_cost]}))
        records = w.coding_agent_records(payload)
        self.assertIsNone(records['ca-rtr']['model_name'])
        self.assertTrue(records['ca-rtr']['is_router'])
        self.assertIsNone(records['ca-z']['cost_task'])
        self.assertIsNone(records['ca-n']['cost_task'])

    def test_coding_agent_methodology_gate_accepts_v21_and_aborts_on_drift(self):
        meta = w.parse_coding_agent_methodology(ca_methodology_html())
        self.assertEqual(meta['version'], '2.1')
        self.assertEqual(meta['tasks'], {'frontiercode-2-0': 132, 'terminalbench-4-1': 66})

        for bad_html in (
            ca_methodology_html(version='v2.0'),
            ca_methodology_html(tb_label='Terminal-Bench 4.0'),
            ca_methodology_html(fc_label='FrontierCode v1.1'),
            ca_methodology_html(tb_tasks=0),
            '<html>no table</html>',
        ):
            with self.subTest(bad=bad_html[:80]), tempfile.TemporaryDirectory() as tmp, \
                 patch.object(w, 'DATA', Path(tmp)), patch.object(w, 'fetch', return_value=bad_html):
                with self.assertRaises(SystemExit):
                    w.load_coding_agent_methodology(tmp)


def lb_record(mid, release, name, acc, nonhalluc, critpt):
    net = 100.0 * (acc - (1.0 - acc) * (1.0 - nonhalluc))
    return {
        'id': mid,
        'release': {'slug': release, 'name': release},
        'name': name,
        'shortName': name,
        'suffix': None,
        'deprecated': False,
        'isReasoning': True,
        'isOpenWeights': False,
        'contextWindowTokens': 100000,
        'modelCreatorName': 'Test',
        'omniscience': net,
        'scores': {
            'omniscience-accuracy': acc,
            'omniscience-non-hallucination': nonhalluc,
            'critpt-v2-hard': critpt,
        },
    }


def leaderboard_page(records):
    return flight_page({'props': {'initialModels': list(records)}})


class EvalApiAndScrapeTests(unittest.TestCase):
    def test_parse_eval_api_omniscience_critpt_and_safety_with_bounds(self):
        acc, nh = 0.5, 0.75
        net = 100.0 * (acc - (1.0 - acc) * (1.0 - nh))
        omni = w.parse_eval_api(json.dumps([
            {'id': 'u1', 'slug': 'm1', 'name': 'Model 1', 'accuracy': acc,
             'hallucinationRate': 1.0 - nh, 'score': net},
        ]), 'omniscience')
        self.assertEqual(set(omni), {'u1'})
        self.assertAlmostEqual(omni['u1']['omniscience_v11_accuracy'], acc)
        self.assertAlmostEqual(omni['u1']['omniscience_v11_non_hallucination'], nh)
        self.assertAlmostEqual(omni['u1']['omniscience_v11_combined'], net)

        # Contradictory Net Score fails closed.
        with self.assertRaises(ValueError):
            w.parse_eval_api(json.dumps([
                {'id': 'u1', 'slug': 'm1', 'name': 'Model 1', 'accuracy': acc,
                 'hallucinationRate': 1.0 - nh, 'score': net + 5.0},
            ]), 'omniscience')

        # CritPt v2 Hard
        cp = w.parse_eval_api(json.dumps([
            {'id': 'u1', 'slug': 'm1', 'name': 'Model 1', 'score': 0.65},
            {'id': 'u2', 'slug': 'm2', 'name': 'Model 2', 'score': None},
        ]), 'critpt-v2-hard')
        self.assertAlmostEqual(cp['u1']['critpt_v2_hard'], 0.65)
        self.assertNotIn('critpt_v2_hard', cp['u2'])

        # Safety Index
        si = w.parse_eval_api(json.dumps([
            {'id': 'u1', 'slug': 'm1', 'name': 'Model 1', 'safetyIndex': 78.5, 'score': 78.5},
        ]), 'safety-index')
        self.assertAlmostEqual(si['u1']['safety_index'], 78.5)

        # Safety Index contradicting score or out of 0..100 fails closed.
        with self.assertRaises(ValueError):
            w.parse_eval_api(json.dumps([
                {'id': 'u1', 'slug': 'm1', 'name': 'Model 1', 'safetyIndex': 78.5, 'score': 50.0},
            ]), 'safety-index')
        with self.assertRaises(ValueError):
            w.parse_eval_api(json.dumps([
                {'id': 'u1', 'slug': 'm1', 'name': 'Model 1', 'safetyIndex': 105.0, 'score': 105.0},
            ]), 'safety-index')

        # Duplicate ID or duplicate name fails closed.
        for bad in (
            [{'id': 'u1', 'name': 'A', 'score': 0.5}, {'id': 'u1', 'name': 'B', 'score': 0.4}],
            [{'id': 'u1', 'name': 'A', 'score': 0.5}, {'id': 'u2', 'name': 'A', 'score': 0.4}],
        ):
            with self.assertRaises(ValueError):
                w.parse_eval_api(json.dumps(bad), 'critpt-v2-hard')

    def test_validate_name_id_consistency_rejects_cross_source_conflict(self):
        m1 = {'u1': {'name': 'Model A'}, 'u2': {'name': 'Model B'}}
        m2 = {'u1': {'name': 'Model A'}}
        w.validate_name_id_consistency(m1, m2)
        with self.assertRaises(ValueError):
            w.validate_name_id_consistency(m1, {'u-other': {'name': 'Model A'}})

    def test_scrape_joins_coding_agents_with_ii_and_safety_and_cross_checks_all_sources(self):
        acc1, nh1, cp1, si1 = 0.60, 0.80, 0.70, 79.5
        net1 = 100.0 * (acc1 - (1.0 - acc1) * (1.0 - nh1))
        acc2, nh2, cp2 = 0.50, 0.70, 0.55
        net2 = 100.0 * (acc2 - (1.0 - acc2) * (1.0 - nh2))
        acc_dep, nh_dep, cp_dep, si_dep = 0.40, 0.65, 0.45, 54.0
        net_dep = 100.0 * (acc_dep - (1.0 - acc_dep) * (1.0 - nh_dep))

        # Active model 1 (has safety), Active model 2 (no safety), Deprecated model 3 (in CA + eval APIs, not on LB),
        # Version-mismatched model (Qwen3.8 Max vs Qwen3.8 Max (0902)), and Router (must not join).
        ca_html = (
            'Coding Agent Index v2.1 FrontierCode-AA 2.0 Terminal-Bench 4.1 '
            + flight_page({'benchmarkRows': [
                ca_row('ca-1', 'Antigravity CLI', 'Gemini 4 Neon (Xhigh)', 0.43, 0.65, cost=6.86),
                ca_row('ca-2', 'Codex', 'GPT-6.3 Astra (Max)', 0.45, 0.66, cost=6.20),
                ca_row('ca-dep', 'OpenCode', 'GLM-5.3 (Max)', 0.21, 0.40, cost=5.41),
                ca_row('ca-qwen', 'Claude Code', 'Qwen3.8 Max', 0.25, 0.17, cost=4.03),
                ca_row('ca-rtr', 'GitHub Copilot', 'Copilot Fusion', 0.46, 0.71, cost=4.13, is_router=True),
            ]})
        )
        lb_html = leaderboard_page([
            lb_record('u1', 'gemini-4-neon', 'Gemini 4 Neon (Xhigh)', acc1, nh1, cp1),
            lb_record('u2', 'gpt-6-3-astra', 'GPT-6.3 Astra (Max)', acc2, nh2, cp2),
        ])
        omni_api = json.dumps([
            {'id': 'u1', 'slug': 'gemini-4-neon', 'name': 'Gemini 4 Neon (Xhigh)',
             'accuracy': acc1, 'hallucinationRate': 1.0 - nh1, 'score': net1},
            {'id': 'u2', 'slug': 'gpt-6-3-astra', 'name': 'GPT-6.3 Astra (Max)',
             'accuracy': acc2, 'hallucinationRate': 1.0 - nh2, 'score': net2},
            {'id': 'u-dep', 'slug': 'glm-5-3', 'name': 'GLM-5.3 (Max)', 'deprecated': True,
             'accuracy': acc_dep, 'hallucinationRate': 1.0 - nh_dep, 'score': net_dep},
            {'id': 'u-qwen', 'slug': 'qwen3-8-max', 'name': 'Qwen3.8 Max (0902)', 'deprecated': True,
             'accuracy': 0.30, 'hallucinationRate': 0.27,
             'score': 100.0 * (0.30 - 0.70 * 0.27)},
        ])
        critpt_api = json.dumps([
            {'id': 'u1', 'slug': 'gemini-4-neon', 'name': 'Gemini 4 Neon (Xhigh)', 'score': cp1},
            {'id': 'u2', 'slug': 'gpt-6-3-astra', 'name': 'GPT-6.3 Astra (Max)', 'score': cp2},
            {'id': 'u-dep', 'slug': 'glm-5-3', 'name': 'GLM-5.3 (Max)', 'deprecated': True, 'score': cp_dep},
            {'id': 'u-qwen', 'slug': 'qwen3-8-max', 'name': 'Qwen3.8 Max (0902)', 'deprecated': True, 'score': 0.295},
        ])
        safety_api = json.dumps([
            {'id': 'u1', 'slug': 'gemini-4-neon', 'name': 'Gemini 4 Neon (Xhigh)', 'safetyIndex': si1, 'score': si1},
            {'id': 'u-dep', 'slug': 'glm-5-3', 'name': 'GLM-5.3 (Max)', 'deprecated': True, 'safetyIndex': si_dep, 'score': si_dep},
        ])
        omni_ssr = flight_page({'initialModels': [
            {'id': 'u1', 'slug': 'gemini-4-neon', 'name': 'Gemini 4 Neon (Xhigh)',
             'accuracy': acc1, 'hallucinationRate': 1.0 - nh1, 'score': net1},
        ]})
        # CritPt v2 SSR has BOTH full critpt-v2 (0.99 decoy) and critpt-v2-hard (cp1).
        critpt_ssr = flight_page([
            {'slug': 'critpt-v2', 'initialModels': [
                {'id': 'u1', 'slug': 'gemini-4-neon', 'name': 'Gemini 4 Neon (Xhigh)', 'score': 0.99}]},
            {'slug': 'critpt-v2-hard', 'initialModels': [
                {'id': 'u1', 'slug': 'gemini-4-neon', 'name': 'Gemini 4 Neon (Xhigh)', 'score': cp1}]},
        ])
        safety_ssr = flight_page({'initialModels': [
            {'id': 'u1', 'slug': 'gemini-4-neon', 'name': 'Gemini 4 Neon (Xhigh)', 'safetyIndex': si1, 'score': si1},
        ]})

        url_map = {
            w.CODING_AGENTS_URL: ca_html,
            w.MODELS_PAGE: lb_html,
            w.EVAL_API_BASE + 'omniscience/models': omni_api,
            w.EVAL_API_BASE + 'critpt-v2-hard/models': critpt_api,
            w.EVAL_API_BASE + 'artificial-analysis-safety-index/models': safety_api,
            w.BASE + 'omniscience': omni_ssr,
            w.BASE + 'critpt-v2': critpt_ssr,
            w.BASE + 'artificial-analysis-safety-index': safety_ssr,
        }
        with patch.object(w, 'fetch', side_effect=lambda url, *a, **kw: url_map[url]), \
             patch.object(w.time, 'sleep'):
            cands, report = w.scrape(ca_meta={'version': '2.1', 'tasks': {'frontiercode-2-0': 132, 'terminalbench-4-1': 66}})

        self.assertEqual(set(cands), {'ca-1', 'ca-2', 'ca-dep', 'ca-qwen', 'ca-rtr'})
        self.assertAlmostEqual(cands['ca-1']['safety_index'], si1)
        self.assertAlmostEqual(cands['ca-1']['critpt_v2_hard'], cp1)
        self.assertAlmostEqual(cands['ca-1']['omniscience_v11_accuracy'], acc1)
        self.assertAlmostEqual(cands['ca-1']['omniscience_v11_non_hallucination'], nh1)
        self.assertAlmostEqual(cands['ca-1']['omniscience_v11_combined'], net1)
        self.assertAlmostEqual(cands['ca-1']['cost_task'], 6.86)
        # Active model without safety still gets core II scores.
        self.assertNotIn('safety_index', cands['ca-2'])
        self.assertAlmostEqual(cands['ca-2']['critpt_v2_hard'], cp2)
        # Deprecated CA model gets exact eval API scores including safety.
        self.assertAlmostEqual(cands['ca-dep']['critpt_v2_hard'], cp_dep)
        self.assertAlmostEqual(cands['ca-dep']['safety_index'], si_dep)
        # Version-mismatched Qwen3.8 Max and router MUST NOT join II/safety scores.
        self.assertNotIn('critpt_v2_hard', cands['ca-qwen'])
        self.assertNotIn('omniscience_v11_accuracy', cands['ca-qwen'])
        self.assertNotIn('critpt_v2_hard', cands['ca-rtr'])
        # Zero rejected/failed/unavailable gates.
        bad_gates = [k for k, v in report.items()
                     if any(tok in str(v) for tok in ('REJECTED', 'FAILED', 'UNAVAILABLE'))]
        self.assertEqual(bad_gates, [], report)

        # Cross-check mismatch on CritPt SSR must REJECT critpt_v2_hard!
        url_map[w.BASE + 'critpt-v2'] = flight_page([
            {'slug': 'critpt-v2-hard', 'initialModels': [
                {'id': 'u1', 'slug': 'gemini-4-neon', 'name': 'Gemini 4 Neon (Xhigh)', 'score': 0.11}]},
        ])
        with patch.object(w, 'fetch', side_effect=lambda url, *a, **kw: url_map[url]), \
             patch.object(w.time, 'sleep'):
            cands_bad, report_bad = w.scrape(ca_meta={'version': '2.1', 'tasks': {'frontiercode-2-0': 132, 'terminalbench-4-1': 66}})
        self.assertTrue(any('REJECTED' in str(v) for v in report_bad.values()), report_bad)
        self.assertNotIn('critpt_v2_hard', cands_bad['ca-1'])


def sample_candidates(count=8, with_safety=6):
    out = {}
    for i in range(count):
        acc = 0.25 + 0.06 * i
        nh = 0.55 + 0.04 * (count - 1 - i)
        net = 100.0 * (acc - (1.0 - acc) * (1.0 - nh))
        rec = {
            'name': f'Harness {i % 3} - Model {i} (Max)',
            'agent_name': f'Harness {i % 3}',
            'model_name': f'Model {i} (Max)',
            'cost_task': float(i + 1) if i > 0 else None,
            'frontiercode_v20': 0.15 + 0.05 * i,
            'terminalbench_v41': 0.20 + 0.06 * ((i * 3) % count),
            'critpt_v2_hard': 0.10 + 0.07 * ((i * 5) % count),
            'omniscience_v11_accuracy': acc,
            'omniscience_v11_non_hallucination': nh,
            'omniscience_v11_combined': net,
        }
        if i < with_safety:
            rec['safety_index'] = 45.0 + 5.0 * ((i * 2 + 1) % with_safety)
        out[f'ca-{i}'] = rec
    return out


class BatteryScoringAndSixViewTests(unittest.TestCase):
    def test_exact_six_views_and_no_science_subset_toggle(self):
        self.assertEqual(w.BATTERY_SPLIT, [
            'frontiercode_v20', 'terminalbench_v41', 'critpt_v2_hard',
            'omniscience_v11_accuracy', 'omniscience_v11_non_hallucination',
        ])
        self.assertEqual(w.BATTERY_COMBINED, [
            'frontiercode_v20', 'terminalbench_v41', 'critpt_v2_hard',
            'omniscience_v11_combined',
        ])
        self.assertEqual(w.BATTERY, w.BATTERY_SPLIT)
        self.assertEqual([v['key'] for v in w.VIEWS], [
            'split-off', 'combined-off', 'split-pos', 'combined-pos', 'split-neg', 'combined-neg',
        ])
        by_key = {v['key']: v for v in w.VIEWS}
        self.assertEqual(len(by_key['split-off']['battery']), 5)
        self.assertEqual(len(by_key['combined-off']['battery']), 4)
        self.assertEqual(len(by_key['split-pos']['battery']), 6)
        self.assertEqual(len(by_key['combined-pos']['battery']), 5)
        self.assertEqual(len(by_key['split-neg']['battery']), 6)
        self.assertEqual(len(by_key['combined-neg']['battery']), 5)
        self.assertEqual(by_key['split-neg']['signs'], {'safety_index': -1})
        self.assertEqual(by_key['combined-neg']['signs'], {'safety_index': -1})
        self.assertFalse(hasattr(w, 'BATTERY_ALL'))

    def test_zscores_computed_strictly_over_surviving_candidates_only(self):
        cands = sample_candidates(count=8, with_safety=6)
        # Add partial candidates (missing CritPt, missing FC, missing Safety) with extreme outlier values.
        cands['partial-no-critpt'] = {
            'name': 'Codex - Outlier A', 'cost_task': 1.0,
            'frontiercode_v20': 0.99, 'terminalbench_v41': 0.99,
            'omniscience_v11_accuracy': 0.99, 'omniscience_v11_non_hallucination': 0.99,
            'omniscience_v11_combined': 99.0, 'safety_index': 99.0,
        }
        cands['partial-no-fc'] = {
            'name': 'Claude Code - Outlier B', 'cost_task': 1.0,
            'terminalbench_v41': 0.01, 'critpt_v2_hard': 0.01,
            'omniscience_v11_accuracy': 0.01, 'omniscience_v11_non_hallucination': 0.01,
            'omniscience_v11_combined': -99.0, 'safety_index': 1.0,
        }
        # In safety=off, exactly the 8 complete core candidates enter z-pools.
        ranked_off, _, stats_off = w.zscore_battery(cands, w.BATTERY_SPLIT)
        self.assertEqual(len(ranked_off), 8)
        for b in w.BATTERY_SPLIT:
            xs = [cands[f'ca-{i}'][b] for i in range(8)]
            self.assertAlmostEqual(stats_off[b][0], statistics.mean(xs))
            self.assertAlmostEqual(stats_off[b][1], statistics.stdev(xs))

        # In safety=+z, ONLY the 6 candidates with Safety Index enter ALL 6 z-pools
        # (FrontierCode, TB, CritPt, Omniscience MUST be recomputed on those 6, NOT the 8!).
        batt_pos = w.BATTERY_SPLIT + ['safety_index']
        ranked_pos, _, stats_pos = w.zscore_battery(cands, batt_pos)
        self.assertEqual(len(ranked_pos), 6)
        for b in batt_pos:
            xs = [cands[f'ca-{i}'][b] for i in range(6)]
            self.assertAlmostEqual(stats_pos[b][0], statistics.mean(xs))
            self.assertAlmostEqual(stats_pos[b][1], statistics.stdev(xs))
        self.assertNotAlmostEqual(stats_off['frontiercode_v20'][0], stats_pos['frontiercode_v20'][0])

    def test_safety_negative_mode_negates_only_safety_z_and_reconciles_h2h(self):
        cands = sample_candidates(count=8, with_safety=6)
        batt = w.BATTERY_SPLIT + ['safety_index']
        ranked_pos, _, stats_pos = w.zscore_battery(cands, batt, signs={})
        ranked_neg, _, stats_neg = w.zscore_battery(cands, batt, signs={'safety_index': -1})
        self.assertEqual(stats_pos, stats_neg)
        pos_by = {r['slug']: r for r in ranked_pos}
        neg_by = {r['slug']: r for r in ranked_neg}
        self.assertEqual(set(pos_by), set(neg_by))
        for slug in pos_by:
            for b in w.BATTERY_SPLIT:
                self.assertAlmostEqual(neg_by[slug]['zscores'][b], pos_by[slug]['zscores'][b], places=12)
            self.assertAlmostEqual(neg_by[slug]['zscores']['safety_index'],
                                   -pos_by[slug]['zscores']['safety_index'], places=12)
            zs = [neg_by[slug]['zscores'][b] for b in batt]
            expected = round(-math.log(sum(math.exp(-z) for z in zs) / len(batt)), 2)
            self.assertEqual(neg_by[slug]['softminz'], expected)

        h2h = w.comparison_data(ranked_neg, batt, signs={'safety_index': -1})
        self.assertIn('−z', h2h['components'][-1]['label'])
        for m in h2h['models']:
            self.assertAlmostEqual(m['mean_z'], statistics.mean(m['z']), places=12)
            self.assertAlmostEqual(m['worst_z'], min(m['z']), places=12)
            self.assertEqual(m['softminz'], round(-math.log(sum(math.exp(-z) for z in m['z']) / len(m['z'])), 2))

    def test_six_view_html_has_omniscience_and_safety_toggles_and_no_science_toggle(self):
        cands = sample_candidates(count=8, with_safety=6)
        view_results = {}
        for v in w.VIEWS:
            ranked, _, stats = w.zscore_battery(cands, v['battery'], signs=v['signs'])
            front = w.pareto(ranked, 'cost_task', 'softminz')
            view_results[v['key']] = (ranked, front, stats, 'dGVzdA==')
        page = w.build_html(view_results, {'agents/coding-agents': 'validated'}, cands,
                            {'version': '2.1', 'tasks': {'frontiercode-2-0': 132, 'terminalbench-4-1': 66}},
                            'test live')

        # Unique HTML IDs everywhere.
        ids = re.findall(r'\bid="([^"]+)"', page)
        self.assertEqual(len(ids), len(set(ids)))

        # Omniscience and Safety toggles exist; old all-vs-science toggle is GONE.
        for token in ('data-mode="split"', 'data-mode="combined"',
                      'data-safety="off"', 'data-safety="pos"', 'data-safety="neg"'):
            self.assertIn(token, page)
        for removed in ('set-sci-anchor', 'set-all-anchor', 'Science subset', 'All nine benchmarks',
                        'view-sci', 'view-all'):
            self.assertNotIn(removed, page)

        # All 6 views, 6 charts, and 6 H2H JSON payloads exist with exact K and N.
        self.assertEqual(page.count('data:image/png;base64,dGVzdA=='), 6)
        self.assertEqual(page.count('<script>'), 1)
        for v in w.VIEWS:
            key = v['key']
            self.assertIn(f'id="view-{key}"', page)
            self.assertIn(f'data-h2h="h2h-{key}"', page)
            self.assertIn(f'data-plot="h2h-{key}" hidden', page)
            self.assertIn('data-point-slug', page)
            m = re.search(rf'<script type="application/json" id="h2h-{re.escape(key)}-data">(.*?)</script>', page, re.S)
            self.assertIsNotNone(m, key)
            payload = json.loads(m.group(1))
            self.assertEqual([c['key'] for c in payload['components']], v['battery'])
            expected_n = 8 if v['safety'] == 'off' else 6
            self.assertEqual(len(payload['models']), expected_n)

    def test_safe_json_escaping_and_tie_break_by_name(self):
        cands = sample_candidates(count=6, with_safety=6)
        hostile = '</script><img src=x onerror=alert(1)>&"'
        cands['ca-0']['name'] = hostile
        ranked, _, _ = w.zscore_battery(cands, w.BATTERY_SPLIT)
        section = w.render_head_to_head(ranked, prefix='h2h-split-off', battery=w.BATTERY_SPLIT)
        payload = re.search(r'<script type="application/json" id="h2h-split-off-data">(.*?)</script>', section, re.S).group(1)
        self.assertNotIn('<', payload)
        self.assertIn('&lt;/script&gt;', section)
        self.assertNotIn('<img src=x onerror=', section)
        self.assertIn(hostile, [m['name'] for m in json.loads(payload)['models']])

        # Tied SoftMinZ breaks by candidate display name, not opaque coding-agent id.
        base = dict(cands['ca-1'])
        tied_cands = {
            'ffff-id': dict(base, name='Antigravity CLI - Alpha'),
            '0000-id': dict(base, name='Codex - Beta'),
            **{f'ca-{i}': cands[f'ca-{i}'] for i in range(2, 6)},
        }
        ranked_t, _, _ = w.zscore_battery(tied_cands, w.BATTERY_SPLIT)
        names = [r['name'] for r in ranked_t if r['name'] in ('Antigravity CLI - Alpha', 'Codex - Beta')]
        self.assertEqual(names, ['Antigravity CLI - Alpha', 'Codex - Beta'])


class PublicationGateAndSecurityTests(unittest.TestCase):
    def test_render_failure_preserves_existing_docs_artifacts(self):
        cands = sample_candidates(count=8, with_safety=6)
        with tempfile.TemporaryDirectory() as tmp:
            data, docs = Path(tmp) / 'data', Path(tmp) / 'docs'
            data.mkdir(); docs.mkdir()
            names = ['index.html'] + [v['chart'] for v in w.VIEWS]
            for name in names:
                (docs / name).write_bytes(b'previous')
            def fake_chart(ranked, front, path, title_suffix=''):
                path.write_bytes(b'new chart')
            with patch.object(w, 'DATA', data), patch.object(w, 'DOCS', docs), \
                 patch.object(w, 'load_coding_agent_methodology', return_value=({'version': '2.1', 'tasks': {'frontiercode-2-0': 132, 'terminalbench-4-1': 66}}, 'test')), \
                 patch.object(w, 'scrape', return_value=(cands, {})), \
                 patch.object(w, 'make_chart', side_effect=fake_chart), \
                 patch.object(w, 'build_html', side_effect=RuntimeError('render failed')):
                with self.assertRaisesRegex(RuntimeError, 'render failed'):
                    w.main()
            for name in names:
                self.assertEqual((docs / name).read_bytes(), b'previous', name)

    def test_failed_gate_or_small_safety_cohort_aborts_before_touching_docs(self):
        cands = sample_candidates(count=8, with_safety=6)
        small_safety = sample_candidates(count=8, with_safety=4)
        for report, data_cands in (
            ({'ssr-check/critpt_v2_hard': 'REJECTED (1/30)'}, cands),
            ({'api/omniscience': 'FAILED: timeout'}, cands),
            ({}, small_safety),
            ({}, {}),
        ):
            with self.subTest(report=report, n=len(data_cands)), tempfile.TemporaryDirectory() as tmp:
                data, docs = Path(tmp) / 'data', Path(tmp) / 'docs'
                data.mkdir(); docs.mkdir()
                (docs / 'index.html').write_bytes(b'previous')
                with patch.object(w, 'DATA', data), patch.object(w, 'DOCS', docs), \
                     patch.object(w, 'load_coding_agent_methodology', return_value=({'version': '2.1', 'tasks': {'frontiercode-2-0': 132, 'terminalbench-4-1': 66}}, 'test')), \
                     patch.object(w, 'scrape', return_value=(data_cands, report)), \
                     patch.object(w, 'make_chart', side_effect=AssertionError('must not touch charts')):
                    with self.assertRaises(SystemExit):
                        w.main()
                self.assertEqual((docs / 'index.html').read_bytes(), b'previous')

    def test_critpt_v2_full_never_substitutes_for_hard_subset(self):
        rec = dict(id='u1', slug='m1', shortName='m1', score=0.85)
        only_full = w.flight(flight_page({'slug': 'critpt-v2', 'initialModels': [rec]}))
        with self.assertRaises(ValueError):
            w.evaluation_records(only_full, page_slug='critpt-v2', block_slug='critpt-v2-hard')
        dup_hard = w.flight(flight_page([
            {'slug': 'critpt-v2-hard', 'initialModels': [rec]},
            {'slug': 'critpt-v2-hard', 'initialModels': [rec]},
        ]))
        with self.assertRaises(ValueError):
            w.evaluation_records(dup_hard, page_slug='critpt-v2', block_slug='critpt-v2-hard')

    def test_leaderboard_and_eval_bounds_and_unscoped_score_fail_closed(self):
        # Malformed leaderboard payloads fail closed.
        for bad in ([], [{'id': '', 'release': {'slug': 'r'}}], [{'id': 'a', 'release': {'slug': 'r'}}, {'id': 'a', 'release': {'slug': 'r'}}]):
            with self.assertRaises(ValueError):
                w.leaderboard_records(w.flight(leaderboard_page(bad)))
        # Generic score rejected when unscoped; bounds enforced when scoped.
        self.assertIsNone(w._evaluation_score({'score': 0.5}, 'critpt_v2_hard', scoped=False))
        self.assertEqual(w._evaluation_score({'score': 0.0}, 'critpt_v2_hard', scoped=True), 0.0)
        for bad_val in (-0.1, 1.1, True, math.nan):
            self.assertIsNone(w._evaluation_score({'accuracy': bad_val}, 'omniscience_v11_accuracy', scoped=True))
            self.assertIsNone(w._evaluation_score({'hallucinationRate': bad_val}, 'omniscience_v11_non_hallucination', scoped=True))
        for bad_net in (-100.1, 100.1, True, math.nan):
            self.assertIsNone(w._evaluation_score({'score': bad_net}, 'omniscience_v11_combined', scoped=True))
        for bad_si in (-0.1, 100.1, True, math.nan):
            self.assertIsNone(w._evaluation_score({'safetyIndex': bad_si}, 'safety_index', scoped=True))
        # Superseded v1 Omniscience or legacy CritPt/FrontierCode never substitute.
        old = {'frontierCode': 0.99, 'critpt': 0.99, 'critptAgentic': 0.99,
               'omniscienceV1': {'index': 99}, 'scores': {'frontiercode': 0.99, 'critpt': 0.99, 'terminalbench-4-0': 0.99}}
        for key in ('frontierCode20', 'terminalBench41', 'critptAgenticHard',
                    'omniscienceAccuracy', 'omniscienceNonHallucination', 'omniscience'):
            self.assertIsNone(w._score_value(old, key), key)

    def test_small_and_constant_cohorts_do_not_partially_score(self):
        for bad_cands in (
            sample_candidates(count=4, with_safety=4),
            {f'ca-{i}': dict(name=f'H - M{i}', cost_task=1.0, **dict.fromkeys(w.BATTERY_SPLIT, 0.5)) for i in range(6)},
        ):
            ranked, rows, stats = w.zscore_battery(bad_cands, w.BATTERY_SPLIT)
            self.assertEqual(ranked, [])
            self.assertTrue(all(r['softminz'] is None for r in rows))


if __name__ == '__main__':
    unittest.main()
