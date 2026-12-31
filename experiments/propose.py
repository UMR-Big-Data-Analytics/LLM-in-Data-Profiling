"""RQ1: propose dependencies from the schema (Table 2).

    python experiments/propose.py --class ind --method rule --sample test3          # FK Name Rule plus composite rule, no key needed
    python experiments/propose.py --class ind --method encoder --scores s206.jsonl  # scores from src/encoder.py
    python experiments/propose.py --class ind --method llm --limit 5                # calls the API after showing the cost
    python experiments/propose.py --class ucc --method rule | llm                   # First-Column Rule or LLM, main sample
    python experiments/propose.py --class fd  --method rule | llm --sample generated

Without `python data/rebuild.py`, only the SchemaPile schemas are used (150 of main, all of test3). The recorded values for
exactly these schemas are printed next to the new ones. Methods that rank get as many proposals as the LLM made in the study.
"""
import argparse
import statistics as st
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / 'src'), str(Path(__file__).resolve().parents[1])]
import baselines as B  # noqa: E402
import prompts as P  # noqa: E402
import reproduce as R  # noqa: E402
from common import ask, finder, read, recorded, schemas  # noqa: E402

mean = st.fmean


def ind_ids(find, answer):
    out = set()
    for f in (answer or {}).get('fks') or []:
        try:
            a = [find(f['source_table'], c) for c in f['source_columns']]
            b = [find(f['target_table'], c) for c in f['target_columns']]
            pairs = sorted(zip([c.lower() for c in f['source_columns']], [c.lower() for c in f['target_columns']], a, b))
            out.add(tuple(sorted((x, y) for *_, x, y in pairs)) if len(a) == len(b) and a else ('?', len(out)))
        except (KeyError, TypeError, AttributeError):
            continue
    return out


def as_pairs(ind):
    a, _, b = ind.partition('>')
    return tuple(sorted(zip(a.split('+'), b.split('+')))) if b else (ind,)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--class', dest='cls', choices=('ind', 'ucc', 'fd'), default='ind')
    ap.add_argument('--method', choices=('rule', 'encoder', 'llm'), default='rule')
    ap.add_argument('--sample')
    ap.add_argument('--scores')
    ap.add_argument('--limit', type=int)
    ap.add_argument('--yes', action='store_true', help='do not ask before calling the API')
    a = ap.parse_args()
    sample = a.sample or ('generated' if a.cls == 'fd' else 'main')
    rec = recorded({'ind': f'propose/ind-{sample}', 'ucc': 'propose/ucc-main', 'fd': 'propose/fd-generated'}[a.cls])
    S = schemas(sample)
    units = [u for u in rec if u['unit'] in S][:a.limit]
    print(f'{len(units)} of {len(rec)} schemas available')
    if not units:
        sys.exit('Run `python data/rebuild.py` first.')
    if a.method == 'llm':
        build = {'ind': P.propose_inds, 'ucc': P.propose_uccs, 'fd': P.propose_generated_columns}[a.cls]
        ans = ask({u['unit']: (P.SYSTEM if a.cls != 'fd' else P.SYSTEM_SCORING, build(S[u['unit']]['schema'])) for u in units})
    scores = {r['unit']: list(r['scores'].items()) for r in read(a.scores)} if a.scores else {}
    new, old = [], []
    for u in units:
        s, name = S[u['unit']]['schema'], u['unit']
        if a.cls == 'ind':
            T = {k for k, _ in u['truth']}
            if a.method == 'llm':
                t = {as_pairs(k) for k in T}
                new.append(len(ind_ids(finder(s), ans[name]) & t) / len(t))
                old.append(R.ind_recall(u, 'llm'))
            else:
                v = {**u, 'fk_name_rule' if a.method == 'rule' else 'encoder': None}
                orders = [[1, o] for o in B.tie_orders(B.fk_name_rule(s) if a.method == 'rule' else scores[name], limit=400)]
                key = 'fk_name_rule' if a.method == 'rule' else 'encoder'
                v[key] = orders if a.method == 'rule' else [orders]
                v['composite_rule'] = [[1, o] for o in B.tie_orders(B.composite_rule(s))]
                new.append(R.ind_recall(v, key))
                old.append(R.ind_recall(u, key))
        elif a.cls == 'ucc':
            find = finder(s)
            got = {}
            for k in (ans[name] or {}).get('keys') or [] if a.method == 'llm' else []:
                pos = [find(k.get('table'), c) for c in k.get('primary_key') or []]
                if pos and None not in pos:
                    got[int(pos[0].split('.')[0])] = sorted(int(p.split('.')[1]) for p in pos)
            new.append(mean(int((got.get(r['relation']) if a.method == 'llm' else B.first_column_rule(s)) == r['truth']) for r in u['relations']))
            old.append(mean(R.ucc_hits(r, 'llm' if a.method == 'llm' else 'first_column_rule') for r in u['relations']))
        else:
            find = finder(s)
            if a.method == 'llm':
                props = [(f.get('table'), f.get('determinant') or [], f.get('dependent')) for f in (ans[name] or {}).get('fds') or []][:10]
            else:
                props = B.fd_templates(s)
            got = {'+'.join(sorted(str(find(t, c)) for c in l)) + '>' + str(find(t, r)) for t, l, r in props}
            t = {'+'.join(sorted(k.split('>')[0].split('+'))) + '>' + k.split('>')[1] for k in u['truth']}
            new.append(len(got & t) / len(t))
            old.append(mean(R.recall(p, set(u['truth'])) for p in (u['llm'] if a.method == 'llm' else [u['fd_templates']])))
    print(f'{a.cls}, {a.method}, {sample}: {100 * mean(new):.1f} % (recorded run on the same schemas: {100 * mean(old):.1f} %)')


if __name__ == '__main__':
    main()
