"""Recompute the tables and figures of the paper from the recorded answers and compare them with the printed values.

    python reproduce.py             # everything (about a minute), writes results/reproduced/
    python reproduce.py table3      # one of: table2, table3, table4, table5, figure3, figure4, intervals
    python reproduce.py side        # numbers that the paper gives only in the text (about a minute)

No API key, no GPU and no schema text is needed. The script uses only the Python standard library.
"""
import csv
import gzip
import json
import os
import random
import statistics as st
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / 'src'), str(HERE)]
from discovery import complete_discovery  # noqa: E402

REC, OUT = HERE / 'results' / 'recorded', HERE / 'results' / 'reproduced'
mean = st.fmean
CHECKS = []


def load(name):
    with gzip.open(REC / f'{name}.jsonl.gz', 'rt', encoding='utf-8') as fh:
        return [json.loads(line) for line in fh]


def pct(x):
    return 100 * x


# ------------------------------------------------------------------ proposing
unary = lambda k: '+' not in k


def recall(selected, truth):
    return len(set(selected) & truth) / len(truth)


def over_ties(orders, k, truth):
    """Mean recall of the first k entries over tie orders, given as [number, order] pairs."""
    return sum(n * recall(o[:k], truth) for n, o in orders) / sum(n for n, _ in orders)


def ind_recall(u, method):
    """Recall over all declared FKs with as many proposals as the LLM made in each repeat. Methods that score single
    attributes are completed by a common name rule for composite FKs, at the LLM's number of composite proposals."""
    T = {k for k, _ in u['truth']}
    U, C = {k for k in T if unary(k)}, {k for k in T if not unary(k)}
    if method == 'llm':
        return mean(recall(r, T) for r in u['llm'])
    if method == 'dm':
        return mean(recall(u['dm'][:len(r)], T) for r in u['llm'])
    out = []
    for r in u['llm']:
        b = sum(map(unary, r))
        runs = u[method] if method == 'encoder' else [u[method]]
        h = mean(over_ties(o, b, U) for o in runs) * len(U) if U else 0
        if C and len(r) > b:
            h += over_ties(u['composite_rule'], len(r) - b, C) * len(C)
        out.append(h / len(T))
    return mean(out)


def inst_recall(u, method):
    T = {k for k, _ in u['truth']}
    if method == 'llm':
        return mean(recall(r, T) for r in u['llm'])
    if method == 'dm':
        return mean(recall(u['dm'][:k], T) for k in u['llm_sizes'])
    if not u[method]:
        return 0.
    runs = u[method] if method == 'encoder' else [u[method]]
    return mean(over_ties(o, k, T) for o in runs for k in u['llm_sizes'])


def ucc_hits(rel, m):
    return mean(int(a == rel['truth']) for a in rel[m]) if m == 'llm' else int(rel[m] == rel['truth'])


def table2():
    rows = []
    L = {s: load(f'propose/ind-{s}') for s in ('main', 'test1', 'test2', 'test3')}
    R = {s: {m: pct(mean(ind_recall(u, m) for u in us)) for m in ('llm', 'dm', 'fk_name_rule', 'encoder')} for s, us in L.items()}
    check('INDs, main', R['main'], dict(llm=96.3, dm=93.4, fk_name_rule=63.0, encoder=90.2), rows)
    for m, lo, hi in (('llm', 96.0, 100.0), ('dm', 94.6, 99.3), ('fk_name_rule', 64.4, 70.5), ('encoder', 90.3, 95.7)):
        v = [R[s][m] for s in ('test1', 'test2', 'test3')]
        check('INDs, tests (lowest and highest)', {m + ' low': min(v), m + ' high': max(v)}, {m + ' low': lo, m + ' high': hi}, rows)
    I = load('propose/ind-instances')
    check('INDs, instances', {m: pct(mean(inst_recall(u, m) for u in I)) for m in ('llm', 'dm', 'fk_name_rule', 'encoder', 'ml_fk')},
          dict(llm=98.4, dm=97.3, fk_name_rule=47.3, encoder=93.7, ml_fk=44.2), rows)
    n = sum(len(u['truth']) for u in I)
    check('INDs, instances, equal weight per FK', {'llm': pct(sum(inst_recall(u, 'llm') * len(u['truth']) for u in I) / n)}, {'llm': 80.0}, rows)
    ms = ('llm', 'dm', 'first_column_rule', 'key_classifier')
    M = load('propose/ucc-main')
    check('UCCs, main', {m: pct(mean(mean(ucc_hits(r, m) for r in u['relations']) for u in M)) for m in ms},
          dict(zip(ms, (94.2, 83.2, 82.9, 79.4))), rows)
    comp = [r for u in M for r in u['relations'] if len(r['truth']) > 1]
    check('UCCs, main, composite', {m: pct(mean(ucc_hits(r, m) for r in comp)) for m in ms}, dict(zip(ms, (75.0, 0.0, 0.0, 43.2))), rows)
    ms += ('minimal_ucc_rule',)
    check('UCCs, instances', {m: pct(mean(mean(ucc_hits(r, m) for r in u['relations']) for u in load('propose/ucc-instances'))) for m in ms},
          dict(zip(ms, (97.8, 91.4, 90.3, 86.6, 92.9))), rows)
    G = load('propose/fd-generated')
    one = lambda u, m: mean(recall(p, set(u['truth'])) for p in (u['llm'] if m == 'llm' else [u[m]]))
    ms = ('llm', 'dm', 'fd_templates', 'fd_classifier')
    check('FDs, generated columns', {m: pct(mean(one(u, m) for u in G)) for m in ms}, dict(zip(ms, (79.7, 3.1, 25.8, 0.0))), rows)
    J = load('propose/fd-joined')
    eq = lambda u, m: mean(recall(p if m == 'llm' else u[m][:len(p)], set(u['truth'])) for p in u['llm'])
    ms = ('llm', 'dm', 'structural_fd_rule', 'fd_classifier', 'rfi_plus')
    check('FDs, joined relations', {m: pct(mean(eq(u, m) for u in J)) for m in ms}, dict(zip(ms, (63.5, 76.8, 35.0, 52.0, 65.6))), rows)
    P, acc = load('propose/fd-parciak'), {}
    for u in P:                       # every ground truth FD has the same weight here
        T, w = set(u['truth']), len(u['truth'])
        acc.setdefault('llm', []).append(w * mean(recall(p, T) for p in u['llm']))
        acc.setdefault('dm', []).append(w * mean(recall(p, T) for p in u['dm']))
        acc.setdefault('fd_classifier', []).append(w * recall(u['fd_classifier'], T))
        for m in ('fd_naming_rule', 'mu_plus'):
            acc.setdefault(m, []).append(w * mean(over_ties(u[m], k, T) for k in u['llm_sizes']))
    n = sum(len(u['truth']) for u in P)
    check('FDs, Parciak et al.', {m: pct(sum(v) / n) for m, v in acc.items()}, dict(llm=60.8, dm=69.9, fd_naming_rule=13.5, fd_classifier=32.2, mu_plus=86.3), rows)
    write('table2', rows)


def unary_view(u):
    T = {k: cue for k, cue in u['truth'] if unary(k)}
    return T, [[k for k in r if unary(k)] for r in u['llm']]


def f1(p, T):
    h = len(set(p) & T)
    return 2 * h / (len(p) + len(T)) if h else 0.


def table3():
    rows, want = [], {'main': (4.4, 1.6, 5.1), 'test1': (5.4, 2.0, 4.0), 'test2': (2.3, 1.1, 3.9), 'test3': (4.2, 0.3, 7.1)}
    for s, w in want.items():
        d = [[], [], []]
        for u in load(f'propose/ind-{s}'):
            T, reps = unary_view(u)
            if not T:
                continue
            for i, k in enumerate((len(T), 10)):
                d[i].append(mean(recall(o[:k], set(T)) for o in u['llm_by_confidence']) - mean(over_ties(o, k, set(T)) for o in u['encoder']))
            d[2].append(mean(f1(p, set(T)) for p in reps) - mean(f1(p, set(T)) for p in u['encoder_chosen']))
        ks = ('number of declared FKs', 'ten proposals', 'chosen by each method')
        check(f'{s}: LLM minus Encoder', {k: pct(mean(v)) for k, v in zip(ks, d)}, dict(zip(ks, w)), rows)
    write('table3', rows)


def figure3():
    rows = []
    want = {'main': (87.6, 68.5, 98.3, 94.9), 'test1': (98.2, 89.5, 99.9, 96.5), 'test2': (100.0, 76.5, 100.0, 98.7), 'test3': (84.8, 63.1, 97.9, 95.0)}
    for s, w in want.items():
        a = {(m, c): [] for c in (0, 1) for m in ('LLM', 'Encoder')}
        for u in load(f'propose/ind-{s}'):
            T, reps = unary_view(u)
            for c in (0, 1):
                G = {k for k, cue in T.items() if cue == c}
                if G:
                    a['LLM', c].append(mean(recall(p, G) for p in reps))
                    a['Encoder', c].append(mean(over_ties(o, len(p), G) for o in u['encoder'] for p in reps))
        ks = [(m, c) for c in (0, 1) for m in ('LLM', 'Encoder')]
        lab = lambda m, c: f"{m}, {'with' if c else 'without'} a direct name match"
        check(f'{s}', {lab(*k): pct(mean(a[k])) for k in ks}, {lab(*k): v for k, v in zip(ks, w)}, rows)
    write('figure3', rows)


# ------------------------------------------------------------------ guiding
def slot_scores(sug, u, eligible, k=10):
    """Data precision and FK precision (share of the k positions), normalized recall for both."""
    use = {i for i in sug[:k] if i in eligible}
    out = {}
    for name, flag in (('data', u['valid']), ('fk', u['declared'])):
        left = sum(flag[i] == '1' for i in eligible)
        hit = sum(flag[i] == '1' for i in use)
        out[name + ' precision'] = hit / min(k, len(eligible))
        out[name + ' recall'] = hit / min(k, left) if left else None
        if name == 'fk' and not left:
            out['fk precision'] = None
    return out


def per_unit(units, h, k=10):
    """{method: {measure: {unit: mean over histories and repeats}}}"""
    acc = {}
    for u in units:
        for s in u['states']:
            if s['h'] != h:
                continue
            E = set(range(u['candidates'])) - set(s['checked']) - set(s['implied'])
            for m, lists in s['suggestions'].items():
                for o in lists:
                    for name, v in slot_scores(o, u, E, k).items():
                        if v is not None:
                            acc.setdefault(m, {}).setdefault(name, {}).setdefault(u['unit'], []).append(v)
    return {m: {n: {x: mean(v) for x, v in d.items()} for n, d in ms.items()} for m, ms in acc.items()}


MODELS = ('llm', 'llm+statistics', 'dm', 'dm+statistics')


def table4():
    rows, P = [], {}
    A = (('ind', 40, ('fk_name_rule', 'encoder'), (68.1, 78.6, 74.5, 82.0, 43.0, 66.4, 66.5)), ('ucc', 10, ('first_column_rule', 'key_classifier'), (21.0, 23.1, 23.8, 26.5, 20.7, 20.0, 24.8)),
         ('fd-joined', 40, ('structural_fd_rule', 'fd_classifier'), (60.4, 81.7, 80.9, 89.8, 29.6, 34.6, 47.4)), ('fd-crash', 40, ('structural_fd_rule', 'fd_classifier'), (45.0, 50.0, 43.3, 43.3, 10.0, 0.0, 10.0)),
         ('fd-meps', 40, ('structural_fd_rule', 'fd_classifier'), (4.6, 21.6, None, None, 3.6, 0.0, 9.3)))
    for r, h, ms, w in A:
        P[r] = load(f'guide/{r}')
        v = per_unit(P[r], h)
        ks = MODELS + ms + ('statistics_rule',)
        check(f'(a) {r}, data precision', {m: pct(mean(v[m]['data precision'].values())) for m in ks if m in v}, {m: x for m, x in zip(ks, w) if x is not None}, rows)
    v = per_unit(P['ucc'], 10, 1)
    ks = ('dm+statistics', 'statistics_rule', 'llm+statistics')
    check('next UCC check (Section 6.2, Figure 5)', {m: pct(mean(v[m]['data precision'].values())) for m in ks}, dict(zip(ks, (73.5, 58.2, 43.5))), rows)
    B = {'llm': '71.9 82.3 59.6 95.1 72.8 84.2 58.3 95.1 68.1 84.2 53.0 94.7', 'llm+statistics': '84.0 94.8 62.3 98.0 85.2 97.1 60.5 97.5 78.6 95.5 55.4 97.3',
         'dm': '76.5 87.3 60.3 95.7 76.6 88.4 58.5 95.3 74.5 91.6 52.8 94.4', 'dm+statistics': '87.8 98.6 46.3 76.6 87.2 99.2 44.0 75.4 82.0 99.2 38.3 75.1',
         'statistics_rule': '70.5 77.0 34.4 60.3 70.0 77.5 33.7 61.2 66.5 78.5 30.5 62.9', 'encoder': '72.2 82.6 60.2 95.7 70.7 82.0 58.9 95.8 66.4 81.7 53.7 95.8',
         'encoder+statistics': '82.5 93.1 62.2 97.7 81.7 93.2 60.8 97.8 77.2 93.8 55.6 97.7'}
    V = {h: per_unit(P['ind'], h) for h in (0, 10, 40)}
    ks = [(h, n) for h in (0, 10, 40) for n in ('data precision', 'data recall', 'fk precision', 'fk recall')]
    for m, w in B.items():
        check(f'(b) {m}', {f'h={h} {n}': pct(mean(V[h][m][n].values())) for h, n in ks}, {f'h={h} {n}': float(x) for (h, n), x in zip(ks, w.split())}, rows)
    write('table4', rows)


def discover(u):
    s = u['orders']['statistics_rule']
    return {**{m: complete_discovery(u, o) for m, o in u['orders'].items()}, 'llm+statistics': complete_discovery(u, s, u['llm_rounds'])}


def figure4():
    rows, U = [], load('guide/ind-complete')
    U.sort(key=lambda u: -len(u['candidates']))
    with ProcessPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
        runs = list(pool.map(discover, U))
    at = lambda out, c, i: ([o for o in out if o[0] <= c] or [out[0]])[-1][i]
    acc = {}
    for u, run in zip(U, runs):
        nv, nd = u['valid'].count('1'), u['declared'].count('1')
        for m, out in run.items():
            d = acc.setdefault('random' if m.startswith('random') else m, {})
            d.setdefault('done', []).append(out[-1][0] / len(u['candidates']))
            for c in range(10, 101, 10):
                d.setdefault(('valid', c), []).append(at(out, c, 1) / nv)
                d.setdefault(('fk', c), []).append(at(out, c, 2) / nd)
    val = {m: {k: pct(mean(v)) for k, v in d.items()} for m, d in acc.items()}
    check('valid INDs known after 50 checks', {m: val[m]['valid', 50] for m in ('dm+statistics', 'llm+statistics', 'statistics_rule', 'random')},
          {'dm+statistics': 89.8, 'llm+statistics': 87.1, 'statistics_rule': 79.9, 'random': 25.8}, rows)
    check('reachable FKs known after 20 checks', {m: val[m]['fk', 20] for m in ('llm+statistics', 'dm+statistics')}, {'llm+statistics': 97.9, 'dm+statistics': 83.0}, rows)
    check('share of candidates checked in total', {'random': val['random']['done']}, {'random': 73.5}, rows)
    write('figure4', rows)
    with open(OUT / 'figure4-curves.csv', 'w', newline='', encoding='utf-8') as fh:
        w = csv.writer(fh)
        w.writerow(['method', 'checks', 'valid INDs known (%)', 'reachable FKs known (%)'])
        for m, d in val.items():
            w.writerows([m, c, round(d['valid', c], 2), round(d['fk', c], 2)] for c in range(10, 101, 10))


# ------------------------------------------------------------------ ranking
def tie_median(score, truth, k, first=None):
    """Median number of hits among the first k over 30 seeded tie orders; higher scores first."""
    n, res = len(score), []
    keys = [(-(first[i] == '1') if first else 0, -score[i]) for i in range(n)]
    for s in range(30):
        rng = random.Random(s)
        tb = [rng.random() for _ in range(n)]
        order = sorted(range(n), key=lambda i: (keys[i], tb[i]))
        res.append(sum(truth[i] for i in order[:k]))
    return st.median(res)


def shuffled_median(cost, ks, hits):
    """The same for the UCC and designed FD rankings, whose seeded orders shuffle the candidates; lower cost first."""
    res = {k: [] for k in ks}
    for s in range(30):
        o = list(range(len(cost)))
        random.Random(s).shuffle(o)
        o.sort(key=cost.__getitem__)
        for k in ks:
            res[k].append(hits(o[:k]))
    return {k: st.median(v) for k, v in res.items()}


def tie_mean(score, truth, k):
    """Expected number of hits among the first k if ties are broken at random."""
    s, h, left = [round(x, 12) for x in score], 0., k
    for v in sorted(set(s), reverse=True):
        g = [truth[i] for i, x in enumerate(s) if x == v]
        h += sum(g) * min(1, left / len(g))
        left -= len(g)
        if left <= 0:
            break
    return h


def rank_ind():
    v = {}
    for u in load('rank/ind'):
        T = [int(x) for x in u['declared']]
        r = sum(T)
        for m in ('llm', 'dm', 'fk_name_rule', 'encoder', 'ml_fk'):
            v.setdefault(('default', m), []).append(mean(tie_median(s, T, r) / r for s in u[m]))
            k = m + '+keys' if m in ('llm', 'encoder') else m
            v.setdefault(('keys first', m), []).append(mean(tie_median(s, T, r, u['declared_key_target']) / r for s in u[k]))
    return v


def rank_ucc():
    out = []
    for u in load('rank/ucc'):
        out.append((u['unit'].split('/')[0], {m: mean(shuffled_median(c, (1,), lambda o: int(o[0] == u['primary_key']))[1] for c in cs) for m, cs in u['cost'].items()}))
    return out


def table5():
    rows, v = [], rank_ind()
    ms = ('llm', 'dm', 'fk_name_rule', 'encoder', 'ml_fk')
    for s, w in (('default', (85.3, 93.5, 84.6, 81.5, 50.5)), ('keys first', (95.5, 93.8, 88.7, 95.4, 75.2))):
        check(f'INDs, {s}', {m: pct(mean(v[s, m])) for m in ms}, dict(zip(ms, w)), rows)
    k = rank_ucc()
    ms = ('llm', 'dm', 'first_column_rule', 'key_classifier', 'value_rule')
    check('UCCs', {m: pct(mean(d[m] for _, d in k)) for m in ms}, dict(zip(ms, (99.5, 99.3, 98.1, 98.8, 78.0))), rows)
    ms = ('dm', 'structural_fd_rule', 'fd_classifier', 'rfi_plus')
    J = load('rank/fd-joined')
    for b, w, lo, hi in ((10, (44.6, 64.5, 16.7, 32.9), 53.0, 56.1), (20, (62.8, 79.3, 29.1, 49.3), 70.3, 73.7)):
        r = {}
        for u in J:
            T, c = set(u['truth']), u['candidates']
            for m, s in u['score'].items():
                r.setdefault(m, []).append(mean(tie_mean(x, [int(z in T) for z in c], b) for x in s) / len(T))
            best = min(b, len(T & set(c))) / len(T)      # an unreadable response counts as 0 (low) or as a perfect list (high)
            hit = [None if o is None else recall([c[i] for i in o[:b]], T) for o in u['llm_rankings']]
            r.setdefault('llm low', []).append(mean(x or 0. for x in hit))
            r.setdefault('llm high', []).append(mean(best if x is None else x for x in hit))
        check(f'FDs, joined relations, first {b}', {m: pct(mean(x)) for m, x in r.items()}, {**dict(zip(ms, w)), 'llm low': lo, 'llm high': hi}, rows)
    D = {u['unit']: {m: mean(shuffled_median(c, (7,), lambda o: sum(u['truth'][i] == '1' for i in o))[7] for c in cs) for m, cs in u['cost'].items()} for u in load('rank/fd-designed')}
    ms = ('llm', 'dm', 'structural_fd_rule', 'fd_classifier', 'auto_relate')
    check('FDs, Institute, first 7', {m: 20 * D['institute'][m] for m in ms}, dict(zip(ms, (33.3, 40.0, 40.0, 0.0, 80.0))), rows)
    two = lambda m: D['shipping_customs'][m] + D['insurance_claims'][m]
    check('FDs, Shipping and Insurance, number among the first 7 (Section 7.3)', {m: two(m) for m in ('llm', 'dm', 'auto_relate')}, dict(llm=5.3, dm=5.0, auto_relate=6.0), rows)
    write('table5', rows)


# ------------------------------------------------------------------ intervals
def bootstrap(d, w=None, B=10000):
    """Mean difference with a 95 % interval over resampled schemas; w weights a schema by its number of relations."""
    rng = random.Random(259)
    z, m = list(zip(d, w or [1] * len(d))), []
    for _ in range(B):
        s = rng.choices(z, k=len(z))
        m.append(sum(a for a, _ in s) / sum(b for _, b in s))
    m.sort()
    return pct(sum(d) / sum(b for _, b in z)), pct(m[249]), pct(m[9750])


def intervals():
    rows, v = [], rank_ind()
    show = lambda lab, r, w: check(lab, dict(zip(('mean', 'low', 'high'), r)), dict(zip(('mean', 'low', 'high'), w)), rows)
    diff = lambda a, b: bootstrap([x - y for x, y in zip(a, b)])
    show('ranking INDs, default: DM minus LLM', diff(v['default', 'dm'], v['default', 'llm']), (8.3, 5.9, 10.8))
    show('ranking INDs, default: LLM minus FK Name Rule', diff(v['default', 'llm'], v['default', 'fk_name_rule']), (0.6, -2.8, 4.2))
    show('ranking INDs, keys first: LLM minus Encoder', diff(v['keys first', 'llm'], v['keys first', 'encoder']), (0.1, -0.8, 1.2))
    by = {}
    for s, d in rank_ucc():
        by.setdefault(s, []).append(d)
    for m, w in (('first_column_rule', (1.3, 0.0, 3.3)), ('key_classifier', (0.6, -0.5, 2.0))):
        show(f'ranking UCCs: LLM minus {m}', bootstrap([sum(d['llm'] - d[m] for d in x) for x in by.values()], [len(x) for x in by.values()]), w)
    write('intervals', rows)


# ------------------------------------------------------------------ numbers in the text
def side():
    from side import values
    rows = list(values())
    CHECKS.extend(r[-1] != 'DIFFERS' for r in rows if r[3])
    write('side', rows, ['section', 'statement', 'recomputed', 'paper', 'result'])


# ------------------------------------------------------------------ comparison with the paper
def check(row, got, want, rows):
    assert set(want) == set(got), (row, set(want) ^ set(got))
    for m in want:
        d = abs(got[m] - want[m])         # up to .06: the paper rounded a value that was already rounded, e.g. 21.548 to 21.55 to 21.6
        ok = 'ok' if d <= .0501 else 'ok (rounding)' if d <= .06 else 'DIFFERS'
        CHECKS.append(ok != 'DIFFERS')
        rows.append([row, m, f'{got[m]:.3f}', want[m], ok])


def write(name, rows, head=('row', 'method or measure', 'recomputed', 'paper', 'result')):
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / f'{name}.csv', 'w', newline='', encoding='utf-8') as fh:
        w = csv.writer(fh)
        w.writerow(head)
        w.writerows(rows)
    bad, n = [r for r in rows if r[-1] == 'DIFFERS'], sum(r[3] != '' for r in rows)
    print(f'{name}: {n - len(bad)} of {n} values match the paper', flush=True)
    for r in bad:
        print('   ', *r)


if __name__ == '__main__':
    parts = ('table2', 'table3', 'figure3', 'table4', 'figure4', 'table5', 'intervals')
    todo = sys.argv[1:] or parts
    if set(todo) - set(parts) - {'side'}:
        sys.exit('choose from: ' + ', '.join(parts) + ', side')
    for t in todo:
        globals()[t]()
    print(f'\n{sum(CHECKS)} of {len(CHECKS)} values match. Details: {OUT.relative_to(HERE)}')
    sys.exit(0 if all(CHECKS) else 1)
