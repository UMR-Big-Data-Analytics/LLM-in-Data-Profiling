"""The methods without a language model that need only names, declarations or simple statistics.

A schema is a list of relations: (name, [(attribute, type, not_null), ...], primary_key, unique_attributes).
Attributes are addressed by position: '2.5' is attribute 5 of relation 2, '2.5>0.0' the IND from there to attribute 0 of
relation 0, and '2.5+2.6>0.0+0.1' a composite one. The recorded answers in results/recorded use the same notation.
"""
import itertools
import random
import re


# ------------------------------------------------------------------ FK Name Rule
KEY_WORDS = {'id', 'no', 'nr', 'num', 'number', 'code', 'key', 'seq', 'sequence'}


def words(name):
    s = re.sub(r'([a-z0-9])([A-Z])', r'\1 \2', str(name))
    s = re.sub(r'([A-Z]+)([A-Z][a-z])', r'\1 \2', s)
    return ['#key' if t in KEY_WORDS else t for t in re.split(r'[^A-Za-z0-9]+', s.lower()) if t]


def overlap(a, b):
    """Jaccard similarity of two word lists; words match if equal or if one is a prefix of the other (at least 3 letters)."""
    used, m = set(), 0
    for x in a:
        for j, y in enumerate(b):
            if j not in used and (x == y or (len(x) >= 3 and len(y) >= 3 and (x.startswith(y) or y.startswith(x)))):
                used.add(j)
                m += 1
                break
    return m / (len(a) + len(b) - m) if a and b else 0.


def name_score(attribute, key, relation):
    a = words(attribute)
    return max(overlap(a, words(key)), overlap(a, words(relation) + words(key)))


def type_class(t):
    t = str(t).lower()
    if re.search(r'date|time', t):
        return 'time'
    if re.search(r'bool|^bit$|boolean_char', t):
        return 'boolean'
    if re.search(r'int|serial|^number$|tech_id', t) and 'point' not in t and 'interval' not in t:
        return 'integer'
    return 'decimal' if re.search(r'decimal|numeric|double|float|real|money', t) else 'text'


def fk_name_rule(schema):
    """[(IND, score)] for all attributes of the same type class as a single-attribute primary key."""
    out = []
    for i, (t, cols, pk, _) in enumerate(schema):
        if len(pk) != 1 or pk[0] not in [c for c, _, _ in cols]:
            continue
        k = [c for c, _, _ in cols].index(pk[0])
        for j, (_, cols2, pk2, _) in enumerate(schema):
            for x, (c, ty, _) in enumerate(cols2):
                if (i, k) != (j, x) and not (len(pk2) == 1 and pk2[0] == c) and type_class(ty) == type_class(cols[k][1]):
                    out.append((f'{j}.{x}>{i}.{k}', name_score(c, pk[0], t)))
    return out


def composite_rule(schema, threshold=.5, top=5):
    """The best assignment of attributes to every composite key, for each referencing relation."""
    best = {}
    for i, (t, cols, pk, _) in enumerate(schema):
        pos = {c: n for n, (c, _, _) in enumerate(cols)}
        if len(pk) < 2 or not set(pk) <= set(pos):
            continue
        for j, (_, cols2, _, _) in enumerate(schema):
            per = [sorted(((name_score(c, k, t), c, x) for x, (c, ty, _) in enumerate(cols2) if type_class(ty) == type_class(cols[pos[k]][1])),
                          reverse=True) for k in pk]
            per = [[z for z in p if z[0] >= threshold][:top] for p in per]
            choice = None
            for combo in itertools.product(*per) if all(per) else ():
                names = [c for _, c, _ in combo]
                if len(set(names)) < len(names) or (i == j and (names == list(pk) or any(n != k and n in pk for n, k in zip(names, pk)))):
                    continue
                total = sum(s for s, _, _ in combo)
                if choice is None or total > choice[0]:
                    choice = (total, combo)
            if choice:
                pairs = sorted((c.lower(), k.lower(), x, pos[k]) for (_, c, x), k in zip(choice[1], pk))
                ind = '+'.join(f'{j}.{x}' for _, _, x, _ in pairs) + '>' + '+'.join(f'{i}.{k}' for *_, k in pairs)
                best[ind] = max(best.get(ind, 0.), choice[0] / len(pk))
    return list(best.items())


def tie_orders(scored, n=30, limit=None):
    """n orders by score, with ties broken at random."""
    for s in range(n):
        rng = random.Random(s)
        yield [k for k, _ in sorted(scored, key=lambda z: (-z[1], rng.random()))][:limit]


# ------------------------------------------------------------------ keys
def first_column_rule(relation):
    return [0]


def first_column_order(candidates):
    """Ranks UCCs (tuples of positions): fewer attributes first, then earlier attributes."""
    return sorted(candidates, key=lambda c: (len(c), sorted(c)))


# ------------------------------------------------------------------ Structural FD Rule
ID_WORDS = {'id', 'ids', 'key', 'keys', 'code', 'codes', 'uuid', 'guid', 'codigo', 'cod', 'no', 'num', 'number'}


def tokens(name):
    return set(re.findall(r'[^\W\d_]+', re.sub(r'([a-z])([A-Z])', r'\1_\2', name).casefold()))


def stems(name):
    return {re.sub(r'(?:uuid|guid|codigo|code|id)$', '', x) or x for x in tokens(name) - ID_WORDS}


def identifier_like(name):
    return bool(tokens(name) & ID_WORDS) or bool(re.search(r'(?:uuid|guid|codigo|code|id)$', name, re.I))


def structural_name_score(determinant, dependent, attributes):
    """1 if the determinant contains an identifier, plus the word overlap with the dependent attribute, minus 0.25 if another
    identifier of the relation shares more words with it."""
    left, right = set().union(*(stems(c) for c in determinant)), stems(dependent)
    shared = len(left & right)
    rivals = [len(stems(c) & right) for c in attributes if c not in determinant and identifier_like(c)]
    return float(any(map(identifier_like, determinant))) + shared / max(1, len(left | right)) - .25 * (max(rivals, default=0) > shared)


# ------------------------------------------------------------------ FD templates for generated columns
DERIVED = ['total', 'subtotal', 'sum', 'amount', 'balance', 'net', 'gross', 'count', 'days', 'nights', 'duration',
           'age', 'full', 'slug', 'normalized', 'normalised', 'lower', 'search', 'score', 'difference', 'margin']
TEXTUAL = {'full', 'slug', 'normalized', 'normalised', 'lower', 'search'}


def fd_templates(schema, limit=10):
    """[(relation, determinant attributes, dependent attribute)] for attributes whose name says that they are computed."""
    split = lambda x: [t for t in re.split(r'[^a-z0-9]+', x.lower()) if t]
    out = []
    for t, cols, pk, _ in schema:
        t, pk = t.strip('"').split('.')[-1].lower(), [p.lower() for p in pk]
        cols = [(c.lower(), str(ty)) for c, ty, _ in cols]
        for c, _ in cols:
            hit = next((i for i, d in enumerate(DERIVED) if d in split(c)), None)
            if hit is None:
                continue
            kind = r'char|text|string|citext' if DERIVED[hit] in TEXTUAL else r'int|numeric|decimal|real|double|float|money|serial|number'
            pool = [x for x, ty in cols if x != c and x not in pk and not x.endswith('_id') and x != 'id' and re.search(kind, ty, re.I)]
            stem = set(split(c)) - set(DERIVED)
            det = sorted([x for x in pool if stem & set(split(x))] or pool)
            if det:
                out.append((hit, t, det, c))
    return [(t, d, c) for _, t, d, c in sorted(out, key=lambda z: (z[0], z[1], z[3]))[:limit]]


# ------------------------------------------------------------------ Statistics Rule (guiding)
def instance_statistics(values):
    """Statistics of one attribute; empty strings are missing values."""
    v = [x for x in values if x != '']
    try:
        numbers = [float(x) for x in v]
    except ValueError:
        numbers = []
    return {'distinct': len(set(v)), 'range': (min(numbers), max(numbers)) if numbers else None}


def statistics_rule_ind(referencing, referenced):
    """Not more distinct values than the key, the same kind of values and, for numbers, a range within that of the key."""
    a, b = referencing['range'], referenced['range']
    return referencing['distinct'] <= referenced['distinct'] and (a is None) == (b is None) and (a is None or b[0] <= a[0] <= a[1] <= b[1])


def statistics_rule_ucc(n_distinct_a, n_distinct_b, n_records):
    return n_distinct_a * n_distinct_b >= n_records      # among the plausible pairs, the larger product comes first


def statistics_rule_fd(n_distinct_determinant, n_distinct_dependent):
    return n_distinct_determinant >= n_distinct_dependent
