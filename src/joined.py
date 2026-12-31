"""Builds the 18 joined relations from the rebuilt GitHub instances (data/joined_relations.json).

    python src/joined.py        # writes data/rebuilt/joined/<unit>.csv and checks the ground truth FDs on the records
"""
import csv
import json

from common import HERE, recorded, schemas


def build(spec, inst):
    """Starting from the first relation, every join adds the referenced record; records without a referenced record are dropped."""
    rows = [{0: r} for r in dict.fromkeys(map(tuple, inst['records'][str(spec['nodes'][0])]))]      # without exact duplicates
    for j in spec['joins']:
        index = {}
        for r in inst['records'][str(spec['nodes'][j['to']])]:
            k = tuple(r[c] for c in j['key'])
            if '' not in k:
                index.setdefault(k, r)
        rows = [{**x, j['to']: index[k]} for x in rows if (k := tuple(x[j['from']][c] for c in j['attributes'])) in index]
    return [[x[n][c] for n, c in spec['columns']] for x in rows]


def main():
    S = schemas('instances')
    truth = {u['unit']: u['truth'] for u in recorded('propose/fd-joined')}
    out = HERE / 'data' / 'rebuilt' / 'joined'
    out.mkdir(parents=True, exist_ok=True)
    for spec in json.loads((HERE / 'data' / 'joined_relations.json').read_text(encoding='utf-8')):
        if spec['instance'] not in S:
            print(spec['unit'], 'instance not rebuilt')
            continue
        inst = S[spec['instance']]
        rows, names = build(spec, inst), []
        for n, c in spec['columns']:
            base = inst['schema'][spec['nodes'][n]][1][c][0]
            names.append(base if base not in names else f'{base}_{n}')
        with open(out / f"{spec['unit']}.csv", 'w', newline='', encoding='utf-8') as fh:
            csv.writer(fh).writerows([names] + rows)
        ok = 0
        for f in truth[spec['unit']]:
            l, r = f.split('>')
            det = [int(c) for c in l.split('+')]
            ok += len({tuple(x[c] for c in det) for x in rows}) == len({tuple(x[c] for c in det + [int(r)]) for x in rows})
        print(spec['unit'], len(rows), 'records' if len(rows) == spec['records'] else f"records, expected {spec['records']}", f"{ok} of {len(truth[spec['unit']])} ground truth FDs hold")


if __name__ == '__main__':
    main()
