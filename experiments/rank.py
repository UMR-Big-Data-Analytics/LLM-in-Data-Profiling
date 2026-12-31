"""RQ3: rank dependencies that hold on the data (Table 5) with the LLM.

    python experiments/rank.py --class fd --limit 1          # designed schemas, no download needed
    python experiments/rank.py --class ind [--keys] --limit 5
    python experiments/rank.py --class ucc --limit 20

INDs and UCCs need `python data/rebuild.py --sample instances`. The candidates are read from results/recorded/rank. The script
shows the estimated cost before it calls the API. The scores of all other methods are recorded; reproduce.py ranks with them.
"""
import argparse
import hashlib
import random
import statistics as st
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / 'src'), str(Path(__file__).resolve().parents[1])]
import prompts as P  # noqa: E402
import reproduce as R  # noqa: E402
from common import ask, attribute, columns_of, recorded, sample_values, schemas  # noqa: E402


def ind_prompts(u, inst, keys=False):
    """One prompt per 20 candidates; the ids are the numbers of the candidates."""
    s, name = inst['schema'], lambda p: '.'.join(attribute(inst['schema'], p)).lower()
    values = sample_values(inst)
    unique = {name(p): bool(set(v) - {''}) and len(set(v) - {''}) == len([x for x in v if x != '']) for p, v in columns_of(inst).items()}
    values = {name(p): v for p, v in values.items()}
    c = [(i, tuple(map(name, x.split('>')))) for i, x in enumerate(u['candidates'])]
    return [P.rank_inds(c[b:b + 20], values, unique, s if keys else None) for b in range(0, len(c), 20)]


def ucc_prompt(u, inst, repeat=1):
    """The combinations are listed in random order; returns the prompt and that order."""
    r = u['relation']
    t, cols = inst['schema'][r][0], [c.lower() for c, _, _ in inst['schema'][r][1]]
    t = t.strip('"').lower().split('.')[-1]
    order = [[cols[int(j)] for j in c.split('+')] for c in u['candidates']]
    ids = list(range(len(order)))
    sid = hashlib.sha256(inst['name'].encode()).hexdigest()[:12]
    random.Random(f"{sid}|{u['unit'].split('/')[1]}|{repeat}").shuffle(ids)
    values = sample_values(inst)
    return P.rank_uccs(t, len(inst['records'][str(r)]), cols, {c: values[f'{r}.{j}'] for j, c in enumerate(cols)}, [order[i] for i in ids]), ids


def fd_prompts(u, repeat=1, batch=25):
    ids = list(range(len(u['candidates'])))
    random.Random(f"t256|fd|{u['unit']}|{repeat}").shuffle(ids)
    c = u['candidates']
    return [(P.rank_fds([(j, c[i]['relation'], c[i]['determinant'], c[i]['dependent'], c[i]['samples']) for j, i in enumerate(ids[b:b + batch])]), ids[b:b + batch])
            for b in range(0, len(ids), batch)]


def scores(answer):
    out = {}
    for x in (answer or {}).get('scores') or []:
        try:
            out[int(x['id'])] = float(x['score'])
        except (KeyError, TypeError, ValueError):
            continue
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--class', dest='cls', choices=('ind', 'ucc', 'fd'), default='fd')
    ap.add_argument('--keys', action='store_true', help='show declared keys and list INDs that reference them first')
    ap.add_argument('--limit', type=int)
    ap.add_argument('--yes', action='store_true')
    a = ap.parse_args()
    S = schemas('instances')
    units = [u for u in recorded({'fd': 'rank/fd-designed'}.get(a.cls, f'rank/{a.cls}')) if a.cls == 'fd' or u['unit'].split('/')[0] in S][:a.limit]
    if not units:
        sys.exit('Run `python data/rebuild.py --sample instances` first.')
    jobs, order = {}, {}
    for u in units:
        k = u['unit']
        if a.cls == 'ind':
            jobs.update({(k, b): (P.SYSTEM_SCORING, p) for b, p in enumerate(ind_prompts(u, S[k], a.keys))})
        elif a.cls == 'ucc':
            p, order[k, 0] = ucc_prompt(u, S[k.split('/')[0]])
            jobs[k, 0] = (P.SYSTEM_SCORING, p)
        else:
            for b, (p, ids) in enumerate(fd_prompts(u)):
                jobs[k, b], order[k, b] = (P.SYSTEM_DESIGNED, p), ids
    ans = ask(jobs, max_tokens=12000)
    new, old = [], []
    for u in units:
        k, v = u['unit'], {}
        for (k2, b), x in ans.items():
            if k2 == k:
                v.update({(order[k, b][i] if (k, b) in order else i): s for i, s in scores(x).items() if (k, b) not in order or 0 <= i < len(order[k, b])})
        n = len(u['candidates'])
        if a.cls == 'ind':
            T, first = [int(x) for x in u['declared']], u['declared_key_target'] if a.keys else None
            hits = lambda s: R.tie_median(s, T, sum(T), first) / sum(T)
            new.append(hits([v.get(i, -1.) for i in range(n)]))
            old.append(st.fmean(hits(s) for s in u['llm+keys' if a.keys else 'llm']))
        else:
            k_, T = (1, [i == u['primary_key'] for i in range(n)]) if a.cls == 'ucc' else (7, [x == '1' for x in u['truth']])
            hits = lambda c: R.shuffled_median(c, (k_,), lambda o: sum(T[i] for i in o))[k_] / (1 if a.cls == 'ucc' else sum(T))
            new.append(hits([-v.get(i, -1.) for i in range(n)]))
            old.append(st.fmean(hits(c) for c in u['cost']['llm']))
    print(f'{a.cls}: {100 * st.fmean(new):.1f} % (recorded answers for the same units: {100 * st.fmean(old):.1f} %)')


if __name__ == '__main__':
    main()
