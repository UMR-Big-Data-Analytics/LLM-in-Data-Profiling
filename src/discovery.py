"""Simulation of a complete IND discovery (Section 6.1, Figure 4)."""


def _bits(mask):
    while mask:
        low = mask & -mask
        yield low.bit_length() - 1
        mask ^= low


def complete_discovery(unit, order, llm_rounds=(), batch=10, own=None):
    """Check ten INDs per round and skip every candidate whose validity already follows, until none remain.

    unit        candidates 'a>b' (attribute a is included in attribute b) and the flags valid and declared
    order       candidate numbers, most promising first
    llm_rounds  the LLM's suggestions for the first rounds; `order` fills unused positions and takes over afterwards
    own         optional list that receives, per LLM round, the positions filled by the LLM and in total
    Returns one tuple per round: (checks so far, valid INDs known, declared FKs known).

    Two inferences are used: a<=b and b<=c imply a<=c, and a<=b together with a</=c implies b</=c.
    Attribute sets are Python integers used as bit masks.
    """
    names = {}
    pairs = [tuple(names.setdefault(x, len(names)) for x in c.split('>')) for c in unit['candidates']]
    valid, declared = ([x == '1' for x in unit[k]] for k in ('valid', 'declared'))
    n = len(names)
    succ, pred = [1 << i for i in range(n)], [1 << i for i in range(n)]   # reflexive, transitive closure of valid INDs
    impossible = [0] * n                                                  # impossible[a]: attributes that a is not included in
    refuted, by_source = [], {}
    for i, (a, b) in enumerate(pairs):
        by_source.setdefault(a, []).append((b, i))
    known, checks, n_valid, n_declared, out = [False] * len(pairs), 0, 0, 0, []
    rest = iter(order)
    for r in range(len(pairs) + 1):
        chosen = []
        if r < len(llm_rounds):
            for i in llm_rounds[r] or []:
                if i >= 0 and not known[i] and i not in chosen and len(chosen) < batch:
                    chosen.append(i)
            filled = len(chosen)
            for i in order:
                if len(chosen) >= batch:
                    break
                if not known[i] and i not in chosen:
                    chosen.append(i)
            if own is not None:
                own.append((filled, len(chosen)))
        else:
            for i in rest:
                if not known[i]:
                    chosen.append(i)
                    if len(chosen) == batch:
                        break
        if not chosen:
            break
        checks += len(chosen)
        fresh, grown = [], False
        for i in chosen:
            a, b = pairs[i]
            known[i] = True
            if valid[i]:
                n_valid += 1
                n_declared += declared[i]
                if not succ[a] >> b & 1:
                    grown = True
                    for x in _bits(pred[a]):
                        succ[x] |= succ[b]
                    for y in _bits(succ[b]):
                        pred[y] |= pred[a]
            else:
                fresh.append((a, b))
        refuted += fresh
        if grown:                       # new valid INDs can extend earlier refutations, so derive them again
            impossible = [0] * n
        for a, c in refuted if grown else fresh:
            for x in _bits(succ[a]):
                impossible[x] |= pred[c]
        for a, targets in by_source.items():
            decided = succ[a] | impossible[a]
            for b, i in targets:
                if not known[i] and decided >> b & 1:
                    known[i] = True
                    n_valid += valid[i]
                    n_declared += declared[i]
        out.append((checks, n_valid, n_declared))
    assert all(known) and n_valid == sum(valid) and n_declared == sum(declared)
    return out
