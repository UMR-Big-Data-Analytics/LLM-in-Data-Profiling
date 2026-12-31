"""Numbers that the paper gives only in the text, recomputed from results/side/ and results/recorded/.

    python reproduce.py side

Each entry of `values` is (section, statement, recomputed value, value in the paper). The paper's value is a string: '96.3' is
compared at the printed precision, '<=0.5' and '>92' are conditions, and '~3.5' ("roughly" in the paper) allows 20 %.
"""
import gzip
import json
import os
import statistics as st
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import reproduce as R

SIDE = Path(__file__).resolve().parents[1] / 'results' / 'side'
mean, pct, load = st.fmean, R.pct, R.load
PRICE = {'llm': (.10, .50), 'opus': (4., 20.)}      # US dollars per million input and output tokens
SAMPLES = ('main', 'test1', 'test2', 'test3')


def side(name):
    with gzip.open(SIDE / f'{name}.jsonl.gz', 'rt', encoding='utf-8') as fh:
        return [json.loads(line) for line in fh]


def of(units, sample):
    return [u for u in units if u['unit'].startswith(sample)]


def setup():
    M, S = side('fk-models'), '4.1'
    avg = lambda m: pct(mean(mean(u['recall'][m]) for u in M if m in u['recall']))
    others = {m: avg(m) for m in ('opus', 'gpt_6_luna', 'deepseek', 'qwen')}
    yield S, 'other LLMs, lowest recall for FKs', min(others.values()), '88'
    yield S, 'other LLMs, highest recall for FKs (Opus)', max(others.values()), '97'
    yield S, 'the LLM (Haiku) on the same schemas', avg('llm'), '96.3'
    runs = [pct(mean(u['recall']['llm'][r] for u in M)) for r in range(3)]
    yield S, 'largest difference between the three runs of the LLM', max(runs) - min(runs), '<=0.5'
    for m, w in (('opus', '~3.5'), ('llm', '~0.12')):
        yield S, f'cents per schema for proposing FKs, {m}', 100 * mean(sum(t * p for t, p in zip(u['tokens'][m], PRICE[m])) for u in M) / 1e6, w
    yield S, 'Gemini Decision 2 on 60 main schemas', avg('dm'), '95.5'
    yield S, 'Jev on the same schemas', avg('jev'), '86.0'
    I, S = side('ind-check'), '4.2'
    for k, w in (('declared', '2385'), ('valid_inds', '26306'), ('reachable', '1066'), ('relations', '1788'), ('empty_relations', '591')):
        yield S, f'GitHub instances: {k.replace("_", " ")}', sum(u[k] for u in I), w
    yield S, 'share of the declared FKs that are reachable', pct(mean(u['reachable'] / u['declared'] for u in I)), '72.9'
    rec = json.loads((SIDE / 'single-runs.json').read_text(encoding='utf-8'))['dm_recognition']
    for g, n in (('main', '60'), ('instances', '120')):
        yield '8', f'recognition test of the DM, {g}: schemas', len(rec[g]), n
        yield '8', f'recognition test of the DM, {g}: recognised', sum(r for _, r in rec[g].values()), '0'


def propose_inds():
    S, L = '5.1', {s: load(f'propose/ind-{s}') for s in SAMPLES}
    size = lambda k: k.split('>')[0].count('+') + 1
    comp = [(size(k), k, u) for s in SAMPLES[:3] for u in L[s] for k, _ in u['truth'] if '+' in k]
    for lab, sel, n in (('two', lambda z: z == 2, '72'), ('more than two', lambda z: z > 2, '32')):
        g = [(k, u) for z, k, u in comp if sel(z)]
        yield S, f'FKs with {lab} attributes', len(g), n
        a = pct(mean(mean(k in r for r in u['llm']) for k, u in g))
        b = pct(mean(mean(sum(n * (k in o[:sum('+' in x for x in r)]) for n, o in u['composite_rule']) / sum(n for n, _ in u['composite_rule']) for r in u['llm']) for k, u in g))
        yield S, f'of these, found by the LLM ("most")', a, '>50'
        yield S, f'of these, found by the FK Name Rule relative to the LLM ("about half")', pct(b / a), None
    runs = json.loads((SIDE / 'single-runs.json').read_text(encoding='utf-8'))
    o = runs['opaque_names_institute']
    yield S, 'opaque names (Institute): recall of the LLM', pct(mean(o['llm_found']) / o['declared_fks']), '<=1'
    M = side('fk-models')
    yield S, 'without relation names: recall of the LLM', pct(mean(mean(u['recall']['llm_without_relation_names']) for u in M if 'llm_without_relation_names' in u['recall'])), '80'
    N = side('fk-names')
    v = {(t, m): pct(mean(u['recall'][t][m] for u in N)) for t in ('original', 'strongly abbreviated') for m in N[0]['recall'][t]}
    loss = {m: v['original', m] - v['strongly abbreviated', m] for _, m in v}
    yield S, 'strong abbreviations: points lost by the LLM', loss['llm'], None
    yield S, 'the Encoder loses more than the LLM by', loss['encoder'] - loss['llm'], '>0'
    yield S, 'training on all naming styles reduces the gap to the LLM by', v['strongly abbreviated', 'encoder_trained_on_all_styles'] - v['strongly abbreviated', 'encoder'], '>0'
    Q = side('fk-ranked-list')
    d = [pct(mean(u['declared']['llm_ranked_list'] - u['declared']['encoder'] for u in of(Q, s))) for s in SAMPLES[:3]]
    yield S, 'explicitly ranked list: test samples on which the Encoder is ahead', sum(x < 0 for x in d[1:]), '2'
    K = side('fk-no-keys')
    a = lambda s, m: pct(mean(u['recall'][m] for u in of(K, s)))
    yield S, 'no key declarations: largest change of the LLM', max(abs(a(s, 'llm_without_keys') - a(s, 'llm')) for s in SAMPLES), '<=1'
    lead = [a(s, 'llm_with_proposed_keys') - a(s, 'encoder_with_proposed_keys') for s in SAMPLES]
    yield S, 'both methods with proposed keys: smallest lead of the LLM', min(lead), '9.2'
    yield S, 'both methods with proposed keys: largest lead of the LLM', max(lead), '15.0'
    for lab, v in runs['ai_traces_recall'].items():
        yield S, f'newer repositories {lab} traces of AI tools: recall of the LLM', pct(mean(v)), None
    P = side('fk-prompts')
    b = {m: pct(mean(u['recall'][m] for u in P)) for m in P[0]['recall']}
    yield S, 'prompt variants: largest change of the recall', max(abs(x - b['standard']) for x in b.values()), '<=1'
    P = of(side('fk-pipeline'), 'main')
    g = lambda m, k: mean(u[m][k] for u in P)
    yield S, 'schema-only LLM-FK pipeline: gain in precision', pct(g('pipeline', 'precision') - g('single_prompt', 'precision')), '>0'
    tok = lambda m: g(m, 'input_tokens') + g(m, 'output_tokens')
    yield S, 'schema-only LLM-FK pipeline: tokens relative to one prompt', tok('pipeline') / tok('single_prompt'), '5'
    w = runs['review_of_undeclared_proposals']
    for m, n in (('llm', '37'), ('base_encoder', '19'), ('pairwise_classifier', '16')):
        yield S, f'blinded review: genuine among 40 proposals, {m}', w[m]['genuine'], n
    I, C = load('propose/ind-instances'), side('ind-check')
    big = max(I, key=lambda u: len(u['truth']))
    yield S, 'largest instance: declared FKs', len(big['truth']), '457'
    yield S, 'largest instance: relations', next(u['relations'] for u in C if u['unit'] == big['unit']), '221'
    yield S, 'largest instance: proposals of the LLM', sum(map(len, big['llm'])), '0'
    yield S, 'ML-FK on generated records with offset keys', pct(mean(u['proposing']['ml_fk_offset_keys'] for u in side('ind-ranking'))), '92.4'
    yield S, 'LLM-FK pipeline with records: reachable FKs', pct(mean(u['llm_fk_pipeline']['reachable_found'] / u['reachable'] for u in C)), '83.7'


def propose_uccs_fds():
    S, U = '5.2', side('ucc-order-propose')
    for m, w in (('first_column_shuffled', '20.2'), ('key_classifier_shuffled', '22.2'), ('llm_shuffled', '92.6'), ('dm_shuffled', '82.6'),
                 ('name_only_shuffled', '67.1'), ('key_classifier_trained_shuffled_shuffled', '44.9')):
        yield S, f'shuffled attributes: {m}', pct(mean(u['recall'][m] for u in U)), w
    S, F = '5.3', side('fd-data')
    for d, best in (('annotated', 'statistics+grouped_records'), ('joined', 'statistics+random_records')):
        v = {m: pct(mean(u['recall'][m] for u in F if u['data'] == d)) for m in F[0]['recall']}
        for m in ('schema', 'statistics', 'statistics+random_records', 'statistics+grouped_records'):
            yield S, f'{d} relations: recall of the LLM with {m}', v[m], None
        yield S, f'{d} relations: gain with statistics', v['statistics'] - v['schema'], '>0'
        yield S, f'{d} relations: {best} is best', int(max(v, key=v.get) == best), '1'


def validate():
    S, I = '5.4', side('ind-check')
    tot = lambda k: sum(mean(r[k] for r in u['llm']) for u in I)
    yield S, 'proposed INDs that hold', pct(tot('valid') / (tot('valid') + tot('invalid'))), '90.8'
    n = sum(u['valid_inds'] for u in I)
    yield S, 'confirmed INDs', tot('confirmed'), '1055'
    yield S, 'confirmed INDs and those that follow', tot('confirmed_or_implied'), '1059'
    yield S, 'share of all valid INDs', pct(tot('confirmed') / n), '4'
    yield S, 'share of all valid INDs with those that follow', pct(tot('confirmed_or_implied') / n), '4'
    yield S, 'reachable declared FKs among the confirmed INDs', pct(mean(mean(r['confirmed_declared'] for r in u['llm']) / u['reachable'] for u in I)), '98.0'
    U, r = side('ucc-check'), json.loads((SIDE / 'single-runs.json').read_text(encoding='utf-8'))
    for lab, v, w in (('primary keys proposed in three runs', sum(sum(u['proposed']) for u in U), '2594'), ('of these, unique', sum(sum(u['unique']) for u in U), '2592'),
                      ('relations in three runs', 3 * sum(u['relations'] for u in U), '2616'), ('first attribute unique', 3 * sum(u['first_attribute_unique'] for u in U), '2457')):
        yield S, lab, v, w
    m = r['meps_proposals']
    yield S, 'MEPS: ground truth FDs proposed', mean(m['proposed_exactly']), '16'
    yield S, 'MEPS: found by searching the subsets', m['found_with_subsets_mean'], '28'
    t = r['institute_ind_discovery_seconds']
    c, by = t['proposal_call'], {x['records']: x for x in t['runs']}
    yield S, 'Institute: seconds for the proposal call', c, '23'
    first = min(x['records'] for x in t['runs'] if c + x['restricted'] < x['complete'])
    yield S, 'Institute: million records from which restriction saves time', first / 1e6, '7.7'
    a, b = [by[k] for k in sorted(by)][-2:]
    yield S, 'Institute, 23 million records: declared FKs after restriction', a['restricted_declared_fks'], '94'
    yield S, 'Institute, 23 million records: declared FKs of the complete discovery', a['complete_declared_fks'], '95'
    yield S, 'Institute, 46 million records: seconds with restriction', c + b['restricted'], '63'
    yield S, 'Institute, 46 million records: seconds of the complete discovery', b['complete'], '165'
    yield S, 'crash-50k: ground truth FDs found in groups', min(x['ground_truth_fds_found'] for x in r['crash_fd_discovery']), '7'
    yield S, 'crash-50k: seconds including the call', mean(x['total_seconds'] for x in r['crash_fd_discovery']), '11'


def slots(name, h, arms=('llm+statistics', 'dm+statistics'), k=10):
    """Data precision at k, the LLM's also with its unused positions filled by the Statistics Rule, and the share of the
    distinct eligible suggestions that hold."""
    P, used = {}, {}
    for u in load(f'guide/{name}'):
        for s in u['states']:
            if s['h'] != h:
                continue
            E = set(range(u['candidates'])) - set(s['checked']) - set(s['implied'])
            n, hit = min(k, len(E)), lambda o: sum(u['valid'][i] == '1' for i in o)
            left = hit(E)
            P.setdefault('maximum', {}).setdefault(u['unit'], []).append(min(n, left) / n)
            P.setdefault('random', {}).setdefault(u['unit'], []).append(left / len(E))
            for m in arms:
                for o in s['suggestions'].get(m, ()):
                    good = list(dict.fromkeys(i for i in o[:k] if i in E))
                    if good:
                        used.setdefault(m, {}).setdefault(u['unit'], []).append(hit(good) / len(good))
                    P.setdefault(m, {}).setdefault(u['unit'], []).append(hit(good) / n)
                    fill = [i for i in s['suggestions']['statistics_rule'][0] if i in E and i not in good][:n - len(good)]
                    P.setdefault(m + ' filled', {}).setdefault(u['unit'], []).append(hit(good + fill) / n)
    return tuple({m: pct(mean(mean(v) for v in d.values())) for m, d in x.items()} for x in (P, used))


def replay(u):
    """Complete discovery: share of checks per method and, per round, the positions that the LLM fills itself."""
    from discovery import complete_discovery
    s, done = u['orders']['statistics_rule'], {}
    for m, o in u['orders'].items():
        done[m] = complete_discovery(u, o)[-1][0] / len(u['candidates'])
    fill = []
    done['llm+statistics'] = complete_discovery(u, s, u['llm_rounds'], own=fill)[-1][0] / len(u['candidates'])
    return done, fill


def guide():
    S = '6.1'
    v, used = slots('ind', 40)
    yield S, 'INDs: lead of the DM over the LLM, with statistics', v['dm+statistics'] - v['llm+statistics'], '3.4'
    yield S, 'INDs: lead if the Statistics Rule fills the unused positions', v['dm+statistics'] - v['llm+statistics filled'], '1.3'
    _, plain = slots('ind', 40, ('llm', 'dm'))
    for lab, w in (('with', used), ('without', plain)):
        a, b = w.values()
        yield S, f'INDs: distinct suggestions of the LLM that hold, {lab} statistics', a, None
        yield S, f'INDs: distinct suggestions of the DM that hold, {lab} statistics', b, None
    U = sorted(load('guide/ind-complete'), key=lambda u: -len(u['candidates']))
    with ProcessPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
        out = list(pool.map(replay, U))
    done = {m: pct(mean(d[m] for d, _ in out)) for m in out[0][0]}
    ordered = [x for m, x in done.items() if not m.startswith('random')]
    yield S, 'complete discovery: share checked with a random order', mean(x for m, x in done.items() if m.startswith('random')), '73.5'
    yield S, 'complete discovery: share checked, lowest of the other orders', min(ordered), '69'
    yield S, 'complete discovery: share checked, highest of the other orders', max(ordered), '71'
    own = [pct(sum(f[r][0] for _, f in out if len(f) > r) / sum(f[r][1] for _, f in out if len(f) > r)) for r in range(10)]
    yield S, 'complete discovery: positions filled by the LLM in round 4', own[3], '>50'
    yield S, 'complete discovery: the same, highest from round 5 on', max(own[4:]), '<50'
    p = PRICE['llm']
    yield '8', 'complete discovery: cents per schema for the LLM', 100 * mean(sum(i * p[0] + o * p[1] for i, o in u['llm_tokens']) for u in U) / 1e6, '2.7'
    yield '8', 'complete discovery: median seconds per round', st.median(x for u in U for x in u['llm_seconds']), '14'
    v, _ = slots('ucc', 10)
    yield '6.2', 'UCCs: highest possible data precision', v['maximum'], '27.1'
    yield '6.2', 'UCCs: random selection', v['random'], '18.9'
    yield '6.2', 'UCCs: lead of the DM over the LLM, with statistics', v['dm+statistics'] - v['llm+statistics'], '3.5'
    yield '6.2', 'UCCs: lead if the Statistics Rule fills the unused positions', v['dm+statistics'] - v['llm+statistics filled'], '1.0'
    v, used = slots('fd-joined', 40)
    yield '6.3', 'joined relations: distinct suggestions of the LLM that hold', used['llm+statistics'], '89.5'
    u, = load('guide/fd-crash')
    yield '6.3', 'crash-50k: candidates', u['candidates'], '2304'
    yield '6.3', 'crash-50k: candidates that hold', u['valid'].count('1'), '11'
    yield '6.3', 'crash-50k: of these, among the previous checks', sum(u['valid'][i] == '1' for s in u['states'] for i in s['checked']), '0'


def rank():
    S, G, I = '7.1', side('ind-ranking'), load('rank/ind')
    yield S, 'the LLM with one IND per request, below 85.3', pct(mean(u['ranking']['llm_one_ind_per_request'] for u in G)), '<85.3'
    key = lambda flag: pct(sum(k == '1' for u in I for d, k in zip(u['declared'], u['declared_key_target']) if d >= flag) / sum(d >= flag for u in I for d in u['declared']))
    yield S, 'reachable FKs that reference a declared key ("almost all")', key('1'), '>95'
    yield S, 'valid INDs that reference a declared key', key('0'), '<50'
    for m in ('ml_fk', 'hopf'):
        yield S, f'offset keys, keys first: {m}', pct(mean(u['ranking'][f'{m}_offset_keys+keys'] for u in G)), '>92'
    S, U = '7.2', side('ucc-order-rank')
    yield S, 'relations', len(U), '424'
    for m, w in (('key_classifier_shuffled', '59.0'), ('first_column_shuffled', '46.5'), ('llm_shuffled', '99.1'), ('dm_shuffled', '99.1')):
        yield S, f'shuffled attributes: {m}', pct(mean(u['first'][m] for u in U)), w
    S, J = '7.3', load('rank/fd-joined')
    left = lambda c: c.split('>')[0].count('+') + 1
    T = [t for u in J for t in u['truth']]
    yield S, 'ground truth FDs', len(T), '271'
    yield S, 'of these, with one determinant attribute', sum(left(t) == 1 for t in T), '263'
    for lab, f, w in (('size alone', lambda c, s: -left(c), '33.2'), ('names alone', lambda c, s: s + left(c), '26.3'), ('size and names', lambda c, s: s, '64.5')):
        yield S, f'Structural FD Rule, first 10: {lab}', pct(mean(R.tie_mean([f(c, s) for c, s in zip(u['candidates'], u['score']['structural_fd_rule'][0])],
                                                                              [int(c in set(u['truth'])) for c in u['candidates']], 10) / len(u['truth']) for u in J)), w


def compare(got, want):
    if want is None:
        return 'no number in the text'
    if want[0] in '<>':
        op = want[:2] if want[1] == '=' else want[0]
        x = float(want[len(op):])
        return 'ok' if {'<': got < x, '<=': got <= x + 1e-9, '>': got > x, '>=': got >= x}[op] else 'DIFFERS'
    if want[0] == '~':
        return 'ok (roughly)' if abs(got / float(want[1:]) - 1) <= .2 else 'DIFFERS'
    u = 10. ** -(len(want.split('.')[1]) if '.' in want else 0)      # unit of the last printed digit
    d = abs(got - float(want))
    return 'ok' if d <= .5 * u + 1e-9 else 'ok (rounding)' if d <= .6 * u else 'DIFFERS'


def values():
    for part in (setup, propose_inds, propose_uccs_fds, validate, guide, rank):
        for section, what, got, want in part():
            yield [section, what, f'{got:.3f}'.rstrip('0').rstrip('.'), '' if want is None else want, compare(got, want)]
