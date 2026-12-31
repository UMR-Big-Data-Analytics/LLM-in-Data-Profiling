"""RQ2: suggest the next ten candidates to check (Table 4), on the GitHub instances rebuilt by `python data/rebuild.py --sample instances`.

    python experiments/guide.py --class ind                                    # recheck every candidate on the rebuilt records
    python experiments/guide.py --class ind --method llm --checks 40 --limit 5 # ask the LLM, with the recorded previous checks
    python experiments/guide.py --class ucc --method llm --checks 10 --no-statistics

The candidates, the random previous checks and the ground truth are read from results/recorded/guide. Needs pandas.
"""
import argparse
import statistics as st
import sys
from functools import cached_property
from pathlib import Path

import pandas as pd

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / 'src'), str(Path(__file__).resolve().parents[1])]
import prompts as P  # noqa: E402
import reproduce as R  # noqa: E402
from common import ask, columns_of, finder, recorded, schemas  # noqa: E402


def profile(values, name):
    """One line of instance statistics; an empty string is a missing value."""
    s = pd.Series(values, dtype=str)
    nn = s[s != '']
    line = f'{name}: {nn.nunique()} distinct of {len(s)} rows, {round(100 * (1 - len(nn) / max(1, len(s))), 1)}% null'
    if len(nn):
        x = pd.to_numeric(nn, errors='coerce')
        if nn.str.fullmatch(r'-?\d+').all() or x.notna().all():
            line += f', range {x.min():g} .. {x.max():g}'
        elif nn.str.fullmatch(r'\d{4}-\d{2}-\d{2}.*').all():
            line += f', range {nn.min()[:16]} .. {nn.max()[:16]}'
        else:
            line += f', mean length {round(nn.str.len().mean(), 1)}'
        line += ', most frequent ' + ', '.join(f'{str(v)[:24]} ({k})' for v, k in nn.value_counts().head(3).items())
    return line


class IND:
    def __init__(self, unit, inst):
        self.s, self.col = inst['schema'], columns_of(inst)
        self.pairs = [c.split('>') for c in unit['candidates']]
        self.with_records = sorted(map(int, inst['records']))
        self.inst = inst

    def name(self, p):
        i, j = map(int, p.split('.'))
        return f"{self.s[i][0].split('.')[-1]}.{self.s[i][1][j][0]}"

    def text(self, i):
        return ' -> '.join(map(self.name, self.pairs[i]))

    def holds(self, i):
        a, b = (set(self.col[p]) - {''} for p in self.pairs[i])
        return a <= b

    @cached_property
    def parts(self):
        lines = ['Instance statistics (relations with records):']
        for i in self.with_records:
            t, cols = self.s[i][:2]
            lines.append(f"  {t.split('.')[-1]}: {len(self.inst['records'][str(i)])} records")
            lines += ['    ' + profile(self.col[f'{i}.{j}'], c) for j, (c, _, _) in enumerate(cols)]
        names = ', '.join(sorted(self.s[i][0].split('.')[-1] for i in self.with_records))
        return f'Here is a relational database schema.\n\n{P.schema_text(self.s)}', '\n'.join(lines), P.GUIDE_IND.replace('{relations}', names), P.GUIDE_IND_ASK

    def answer(self, obj):
        find, ix = finder(self.s), {tuple(p): i for i, p in reversed(list(enumerate(self.pairs)))}
        return [ix.get((find(c.get('source_table'), c.get('source_column')), find(c.get('target_table'), c.get('target_column'))), -1)
                for c in (obj or {}).get('candidates') or []]


class UCC:
    def __init__(self, unit, inst):
        self.s, self.r, col = inst['schema'], unit['relation'], columns_of(inst)
        self.t, self.cols = self.s[self.r][0].split('.')[-1], self.s[self.r][1]
        self.values = [col[f'{self.r}.{j}'] for j in range(len(self.cols))]
        self.pairs = [tuple(map(int, p.split('+'))) for p in unit['pairs']]

    def text(self, i):
        return f'{self.t}({self.cols[self.pairs[i][0]][0]}, {self.cols[self.pairs[i][1]][0]})'

    def holds(self, i):
        a, b = self.pairs[i]
        return len(set(zip(self.values[a], self.values[b]))) == len(self.values[a])

    @cached_property
    def parts(self):
        n, rest = len(self.values[0]), sorted({j for p in self.pairs for j in p})
        shown = [j for j, v in enumerate(self.values) if j in rest or len(set(v)) == n]     # attributes that no record mentions are left out
        lines = [f'Statistics of the records of {self.t} ({n} records):'] + ['  ' + profile(self.values[j], self.cols[j][0]) for j in shown]
        rest = ', '.join(self.cols[j][0] for j in rest)
        return (f'Here is a relational database schema.\n\n{P.schema_text(self.s, keys=False, not_null=False)}', '\n'.join(lines),
                P.GUIDE_UCC.replace('{table}', self.t).replace('{columns}', rest), P.GUIDE_UCC_ASK)

    def answer(self, obj):
        pos, ix = {c.lower(): j for j, (c, _, _) in enumerate(self.cols)}, {frozenset(p): i for i, p in enumerate(self.pairs)}
        return [ix.get(frozenset(pos.get(str(c).lower(), -1) for c in p.get('columns') or []), -1) for p in (obj or {}).get('pairs') or []]


def load(cls):
    """[(recorded unit, IND or UCC object)] for the rebuilt instances."""
    S, out = schemas('instances'), []
    where = {u['unit']: u for u in recorded('guide/ind-complete')} if cls == 'ind' else {}
    for u in recorded(f'guide/{cls}'):
        inst = u['unit'] if cls == 'ind' else u['instance']
        if inst in S:
            out.append((u, IND(where[inst], S[inst]) if cls == 'ind' else UCC(u, S[inst])))
    return out


def prompt(u, x, state, statistics=True, outcomes=True):
    head, stats, task, question = x.parts
    return P.guide(head, task, question, [(x.text(i), u['valid'][i] == '1') for i in state['checked']], stats if statistics else None, outcomes)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--class', dest='cls', choices=('ind', 'ucc'), default='ind')
    ap.add_argument('--method', choices=('check', 'llm'), default='check')
    ap.add_argument('--checks', type=int, default=40, choices=(0, 10, 40))
    ap.add_argument('--no-statistics', action='store_true')
    ap.add_argument('--limit', type=int)
    ap.add_argument('--yes', action='store_true')
    a = ap.parse_args()
    units = load(a.cls)[:a.limit]
    if not units:
        sys.exit('Run `python data/rebuild.py --sample instances` first.')
    if a.method == 'check':
        n = [(x.holds(i), u['valid'][i] == '1') for u, x in units for i in range(u['candidates'])]
        print(f'{len(units)} units, {len(n)} candidates, {sum(p == q for p, q in n)} with the recorded validity')
        return
    states = {f"{u['unit']}|{s['history']}": (u, x, s) for u, x in units for s in u['states'] if s['h'] == a.checks}
    ans = ask({k: (P.SYSTEM, prompt(*v, statistics=not a.no_statistics)) for k, v in states.items()}, max_tokens=8000)
    acc, m = {}, 'llm' if a.no_statistics else 'llm+statistics'
    for k, (u, x, s) in states.items():
        E = set(range(u['candidates'])) - set(s['checked']) - set(s['implied'])
        new = R.slot_scores(x.answer(ans[k]), u, E)['data precision']
        acc.setdefault(u['unit'], []).append((new, st.fmean(R.slot_scores(o, u, E)['data precision'] for o in s['suggestions'][m])))
    new, old = (100 * st.fmean(st.fmean(v[i] for v in d) for d in acc.values()) for i in (0, 1))
    print(f'data precision {new:.1f} % (recorded answers for the same units: {old:.1f} %)')


if __name__ == '__main__':
    main()
