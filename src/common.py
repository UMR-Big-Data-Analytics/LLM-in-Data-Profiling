"""Loading schemas and calling the LLM."""
import gzip
import json
import os
import random
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
LLM = 'claude-haiku-5-5'
PRICE = 0.10e-6, 0.50e-6           # US dollars per input and output token when we ran the study


def read(path):
    with (gzip.open if str(path).endswith('.gz') else open)(path, 'rt', encoding='utf-8') as fh:
        return [json.loads(line) for line in fh]


def schemas(sample):
    """{unit: record} of a sample; GitHub schemas are only there after `python data/rebuild.py`."""
    out = {u['unit']: u for u in read(HERE / 'data' / 'schemapile.jsonl.gz') if u['unit'].startswith(sample + '-')}
    for folder in ('rebuilt', 'restricted'):       # restricted: the copies that we give to researchers on request
        p = HERE / 'data' / folder / f'{sample}.jsonl'
        if p.exists():
            out.update({u['unit']: u for u in read(p)})
    return out


def recorded(name):
    return read(HERE / 'results' / 'recorded' / f'{name}.jsonl.gz')


def bare(t):
    return str(t).strip().strip('"').lower().split('.')[-1]


def finder(schema):
    """Function (relation name, attribute name) -> 'i.j' or None, ignoring upper and lower case and schema qualifiers."""
    rel = {}
    for i, (t, *_) in enumerate(schema):
        rel.setdefault(bare(t), i)
        rel[str(t).strip().strip('"').lower()] = i
    col = {(i, str(c).strip().strip('"').lower()): j for i, (_, cols, *_) in enumerate(schema) for j, (c, _, _) in enumerate(cols)}

    def find(t, c):
        i = rel.get(str(t).strip().strip('"').lower(), rel.get(bare(t)))
        j = col.get((i, str(c).strip().strip('"').lower()))
        return None if j is None else f'{i}.{j}'
    return find


def attribute(schema, position, qualified=False):
    i, j = map(int, position.split('.'))
    t = schema[i][0]
    return (t if qualified else bare(t)), schema[i][1][j][0]


def parse_json(text):
    t = re.sub(r'^```(?:json)?\s*|\s*```$', '', (text or '').strip())
    try:
        return json.loads(t[t.index('{'):t.rindex('}') + 1])
    except ValueError:
        return None


def ask(jobs, max_tokens=24000):
    """jobs: {id: (system, prompt)} -> {id: parsed answer or None}. Shows a cost estimate and asks before it calls the API."""
    n = sum(len(s) + len(p) for s, p in jobs.values()) / 3.3
    print(f'{len(jobs)} calls to {LLM}, about {n:,.0f} input tokens and roughly ${n * PRICE[0] + 2000 * len(jobs) * PRICE[1]:.2f} at the prices of our study.')
    if '--yes' not in sys.argv:
        try:
            go = input('Continue? [y/N] ').strip().lower() == 'y'
        except EOFError:        # no terminal
            go = False
        if not go:
            sys.exit('No call made. Use --yes to skip this question.')
    if not os.environ.get('ANTHROPIC_API_KEY'):
        sys.exit('Set ANTHROPIC_API_KEY first.')
    import anthropic
    client, out = anthropic.Anthropic(max_retries=4), {}
    for i, (k, (system, prompt)) in enumerate(jobs.items(), 1):
        with client.messages.stream(model=LLM, max_tokens=max_tokens, system=system, messages=[{'role': 'user', 'content': prompt}]) as s:
            m = s.get_final_message()
        out[k] = parse_json(''.join(b.text for b in m.content if b.type == 'text'))
        print(f'{i}/{len(jobs)} {k}', flush=True)
    return out


# ------------------------------------------------------------------ records of the GitHub instances
def columns_of(unit):
    """{'i.j': [values as strings]} for the relations with records."""
    return {f'{i}.{j}': [r[j] for r in rows] for i, rows in ((int(k), v) for k, v in unit['records'].items()) for j in range(len(unit['schema'][i][1]))}


def sample_values(unit):
    """Up to three distinct values per attribute, drawn as in the study."""
    rng, out = random.Random(f"{unit['name']}|samples"), {}
    for i in sorted(map(int, unit['records'])):
        for j in range(len(unit['schema'][i][1])):
            v = sorted({r[j] for r in unit['records'][str(i)] if r[j] != ''})
            out[f'{i}.{j}'] = rng.sample(v, min(3, len(v)))
    return out
