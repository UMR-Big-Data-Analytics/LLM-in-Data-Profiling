"""Reads the CREATE TABLE and ALTER TABLE statements of an SQL file. The file is only parsed, never executed."""
import re

IDENT = r'(?:"[^"]+"|`[^`]+`|\[[^\]]+\]|[A-Za-z_][\w$]*)'
QNAME = rf"{IDENT}(?:\s*\.\s*{IDENT})*"


def unq(x):
    x = x.strip()
    parts = re.findall(IDENT, x)
    last = parts[-1] if parts else x
    return last.strip('"`[]')


def strip_comments(s):
    s = re.sub(r"/\*.*?\*/", " ", s, flags=re.S)
    s = re.sub(r"--[^\n]*", " ", s)
    s = re.sub(r"(?m)^\s*#[^\n]*", " ", s)
    return s


def split_top(s, sep=","):
    out, depth, cur, q = [], 0, [], None
    for ch in s:
        if q:
            cur.append(ch)
            if ch == q:
                q = None
            continue
        if ch in "'\"`":
            q = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == sep and depth == 0:
            out.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    out.append("".join(cur))
    return [x.strip() for x in out if x.strip()]


def statements(s):
    return split_top(s, ";")


def cols_list(x):
    return [unq(c) for c in split_top(x)]


def parse_sql(text):
    tables = {}
    order = []

    def table(name):
        k = unq(name)
        if k.lower() not in {t.lower() for t in tables}:
            tables[k] = {"COLUMNS": {}, "PRIMARY_KEYS": [], "FOREIGN_KEYS": []}
            order.append(k)
        return next(t for t in tables if t.lower() == k.lower())

    def add_fk(t, cols, ref_t, ref_cols):
        tables[t]["FOREIGN_KEYS"].append({"COLUMNS": cols, "FOREIGN_TABLE": unq(ref_t), "REFERRED_COLUMNS": ref_cols})

    for st in statements(strip_comments(text)):
        m = re.match(rf"(?is)^\s*create\s+(?:or\s+replace\s+)?(?:(?:global\s+|local\s+)?(?:temporary|temp)\s+)?(?:unlogged\s+)?table\s+(?:if\s+not\s+exists\s+)?({QNAME})\s*\((.*)\)", st)
        if m:
            t = table(m.group(1))
            body = m.group(2)
            # drop trailing table options after the closing parenthesis of the element list
            for el in split_top(body):
                e = el.strip()
                low = e.lower()
                cm = re.match(rf"(?is)^constraint\s+{IDENT}\s+(.*)$", e)
                if cm:
                    e = cm.group(1).strip()
                    low = e.lower()
                pk = re.match(r"(?is)^primary\s+key\s*(?:\w+\s*)?\((.*?)\)", e)
                uq = re.match(rf"(?is)^unique(?:\s+(?:key|index))?(?:\s+{IDENT})?\s*\((.*?)\)", e)
                fk = re.match(rf"(?is)^foreign\s+key(?:\s+{IDENT})?\s*\((.*?)\)\s*references\s+({QNAME})\s*(?:\((.*?)\))?", e)
                if pk:
                    tables[t]["PRIMARY_KEYS"] = cols_list(pk.group(1))
                    continue
                if uq:
                    cl = cols_list(uq.group(1))
                    if len(cl) == 1:
                        tables[t].setdefault("_unique", set()).add(cl[0].lower())
                    continue
                if fk:
                    add_fk(t, cols_list(fk.group(1)), fk.group(2), cols_list(fk.group(3)) if fk.group(3) else [])
                    continue
                if re.match(r"(?is)^(key|index|fulltext|spatial|check|exclude|period|like)\b", low):
                    continue
                cmatch = re.match(rf"(?is)^({IDENT})\s+(.*)$", e)
                if not cmatch:
                    continue
                cname, rest = unq(cmatch.group(1)), cmatch.group(2)
                tm = re.match(r"(?is)^([A-Za-z_][\w ]*?(?:\([^)]*\))?(?:\s*\[\])?)(?=\s+(?:not|null|primary|unique|references|default|constraint|check|auto_increment|identity|generated|collate|comment|on|character|charset|unsigned|signed|zerofill)\b|\s*$)", rest)
                ctype = (tm.group(1) if tm else rest.split()[0] if rest.split() else "").strip()
                rl = rest.lower()
                col = {"TYPE": ctype, "NULLABLE": not re.search(r"\bnot\s+null\b", rl) and "primary key" not in rl,
                       "UNIQUE": bool(re.search(r"\bunique\b", rl)), "IS_PRIMARY": "primary key" in rl}
                tables[t]["COLUMNS"][cname] = col
                if col["IS_PRIMARY"]:
                    tables[t]["PRIMARY_KEYS"] = [cname]
                rm = re.search(rf"(?is)\breferences\s+({QNAME})\s*(?:\((.*?)\))?", rest)
                if rm:
                    add_fk(t, [cname], rm.group(1), cols_list(rm.group(2)) if rm.group(2) else [])
            continue
        m = re.match(rf"(?is)^\s*alter\s+table\s+(?:only\s+)?(?:if\s+exists\s+)?({QNAME})\s+(.*)$", st)
        if m:
            name = unq(m.group(1))
            t = next((x for x in tables if x.lower() == name.lower()), None)
            if not t:
                continue
            for act in split_top(m.group(2)):
                a = re.sub(rf"(?is)^add\s+(?:constraint\s+{IDENT}\s+)?", "", act.strip())
                if a == act.strip() and not act.strip().lower().startswith("add"):
                    continue
                pk = re.match(r"(?is)^primary\s+key\s*\((.*?)\)", a)
                uq = re.match(rf"(?is)^unique(?:\s+(?:key|index))?(?:\s+{IDENT})?\s*\((.*?)\)", a)
                fk = re.match(rf"(?is)^foreign\s+key(?:\s+{IDENT})?\s*\((.*?)\)\s*references\s+({QNAME})\s*(?:\((.*?)\))?", a)
                if pk:
                    tables[t]["PRIMARY_KEYS"] = cols_list(pk.group(1))
                elif uq:
                    cl = cols_list(uq.group(1))
                    if len(cl) == 1:
                        tables[t].setdefault("_unique", set()).add(cl[0].lower())
                elif fk:
                    add_fk(t, cols_list(fk.group(1)), fk.group(2), cols_list(fk.group(3)) if fk.group(3) else [])
    # key columns may be spelled with a different case than their definition (Oracle, SQL Server): use the declared
    # spelling; a primary key naming an undeclared column is dropped
    canon = {t: {c.lower(): c for c in tables[t]["COLUMNS"]} for t in order}
    tlow = {t.lower(): t for t in order}
    for t in order:
        v = tables[t]
        pk = [canon[t].get(c.lower()) for c in v["PRIMARY_KEYS"]]
        v["PRIMARY_KEYS"] = pk if pk and all(pk) else []
        for fk in v["FOREIGN_KEYS"]:
            fk["COLUMNS"] = [canon[t].get(c.lower(), c) for c in fk["COLUMNS"]]
            tt = tlow.get(fk["FOREIGN_TABLE"].lower())
            if tt:
                fk["FOREIGN_TABLE"] = tt
                fk["REFERRED_COLUMNS"] = [canon[tt].get(c.lower(), c) for c in fk["REFERRED_COLUMNS"]]
    out = {}
    for t in order:
        v = tables[t]
        u = v.pop("_unique", set())
        for c, cv in v["COLUMNS"].items():
            if c.lower() in u:
                cv["UNIQUE"] = True
            if c in v["PRIMARY_KEYS"]:
                cv["IS_PRIMARY"] = True
                cv["NULLABLE"] = False
        if v["COLUMNS"]:
            out[t] = v
    return out


def schema_view(tables):
    """[(relation, [(attribute, type, not_null), ...], primary_key, unique_attributes), ...] as used by the other modules."""
    return [[t, [[c, str(v.get('TYPE') or ''), v.get('NULLABLE') is False] for c, v in d['COLUMNS'].items()], list(d.get('PRIMARY_KEYS') or []),
             [c for c, v in d['COLUMNS'].items() if v.get('UNIQUE') and not v.get('IS_PRIMARY')]] for t, d in tables.items()]
