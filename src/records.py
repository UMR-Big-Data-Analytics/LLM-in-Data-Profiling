"""Reads the records of a schema from the INSERT and COPY statements and the CSV files of its repository.
Nothing is executed: function calls and expressions become missing values, and inserts inside functions are skipped."""
import csv
import hashlib
import io
import json
import re
from collections import defaultdict

INSERT = re.compile(r'\binsert\s+(?:ignore\s+)?into\s+((?:[`"\[]?[\w$]+[`"\]]?\.)?[`"\[]?[\w$]+[`"\]]?)\s*'
                    r'(\([^()]*\))?\s*values\s*', re.I)
COPY = re.compile(r'^\s*copy\s+((?:[`"]?[\w$]+[`"]?\.)?[`"]?[\w$]+[`"]?)\s*(\([^()]*\))?\s+from\s+stdin[^;]*;\s*\n',
                  re.I | re.M)


def tname(x):
    return x.strip().split('.')[-1].strip('`"[]').lower()


def strip_comments(sql):
    sql = re.sub(r'/\*.*?\*/', ' ', sql, flags=re.S)
    return re.sub(r'(?m)^\s*--[^\n]*', ' ', sql)


EXPR = '\x00EXPR'          # a PL/pgSQL variable or column reference: the insert sits in a function body, drop the row
SUB = '\x00SUB:'           # a scalar subquery, resolved against the parsed rows later (resolve_subqueries)
LITERAL = re.compile(r'^[+-]?(\d+(\.\d*)?|\.\d+)(e[+-]?\d+)?$|^(true|false)$', re.I)
IDENT = re.compile(r'^[a-z_][\w$]*(\.[a-z_][\w$]*)*$', re.I)


def clean(v, quoted):
    v = v.strip()
    if quoted:
        v = re.sub(r'::[\w\s\[\]".]+$', '', v)                                  # '{..}'::jsonb
        v = re.sub(r'^(date|timestamp(tz)?|time|interval|e|n)\s+', '', v, flags=re.I)  # DATE '..', E'..'
        return v
    low = v.lower()
    if low in ('null', 'default', ''):
        return None
    if LITERAL.match(v):
        return v
    if low.startswith('(select') or low.startswith('( select'):
        return SUB + v
    if IDENT.match(v):
        return EXPR
    return None                                  # function call or expression (now(), uuid_generate_v4(), 1+1)


def tuples(sql, i):
    """Parse '(..),(..)' starting at sql[i]; return (list of value lists, end index). Quotes inside nested
    parentheses (subqueries, function arguments) are kept verbatim."""
    rows, n = [], len(sql)
    while i < n:
        while i < n and sql[i] in ' \t\r\n,':
            i += 1
        if i >= n or sql[i] != '(':
            break
        vals, cur, depth, q, i = [], [], 0, None, i + 1
        quoted = False
        while i < n:
            c = sql[i]
            if q:
                if c == q and i + 1 < n and sql[i + 1] == q:
                    cur.append(c if depth == 0 else c + c); i += 2; continue
                if c == '\\' and i + 1 < n and depth == 0:
                    cur.append(sql[i + 1]); i += 2; continue
                if c == q:
                    q = None
                    if depth > 0:
                        cur.append(c)
                else:
                    cur.append(c)
            elif c in "'\"":
                q = c
                if depth > 0:
                    cur.append(c)
                else:
                    quoted = True
            elif c == '(':
                depth += 1; cur.append(c)
            elif c == ')' and depth > 0:
                depth -= 1; cur.append(c)
            elif c == ')':
                vals.append(clean(''.join(cur), quoted))
                i += 1
                break
            elif c == ',' and depth == 0:
                vals.append(clean(''.join(cur), quoted))
                cur, quoted = [], False
            else:
                cur.append(c)
            i += 1
        rows.append(vals)
    return rows, i


SUBQ = re.compile(r"^\(\s*select\s+([\w\"]+)\s+from\s+([\w.\"]+)(?:\s+\w+)?\s+where\s+([\w.\"]+)\s*=\s*'([^']*)'"
                  r"(?:\s+limit\s+1)?\s*\)$", re.I | re.S)


def resolve_subqueries(trows):
    """Replace SUB values `(SELECT c FROM t WHERE k = 'v' [LIMIT 1])` by the value in the parsed rows of t; others
    become unknown (None)."""
    for rows in trows.values():
        for r in rows:
            for k, v in list(r.items()):
                if isinstance(v, str) and v.startswith(SUB):
                    m = SUBQ.match(v[len(SUB):])
                    r[k] = None
                    if m:
                        col, tab, key, val = (m.group(1).strip('"').lower(), m.group(2).split('.')[-1].strip('"').lower(),
                                              m.group(3).split('.')[-1].strip('"').lower(), m.group(4))
                        hit = next((x for x in trows.get(tab, []) if x.get(key) == val), None)
                        if hit is not None:
                            r[k] = hit.get(col)


def parse_rows(text):
    """table -> list of (columns or None, values)."""
    sql = strip_comments(text)
    out = defaultdict(list)
    for m in INSERT.finditer(sql):
        cols = [c.strip().strip('`"[]').lower() for c in m.group(2)[1:-1].split(',')] if m.group(2) else None
        rows, _ = tuples(sql, m.end())
        for r in rows:
            if EXPR not in r:                    # inserts inside function bodies are not data
                out[tname(m.group(1))].append((cols, r))
    for m in COPY.finditer(text):
        cols = [c.strip().strip('`"').lower() for c in m.group(2)[1:-1].split(',')] if m.group(2) else None
        end = text.find('\n\\.', m.end())
        for line in text[m.end():end if end > 0 else len(text)].split('\n'):
            if line.strip():
                vals = [None if v == '\\N' else v for v in line.split('\t')]
                out[tname(m.group(1))].append((cols, vals))
    return out


CSV_ROWS = 200_000


def csv_table(name):
    """Table name a data file most likely holds: its stem without numeric/seed prefixes or suffixes."""
    stem = re.sub(r'\.(csv|tsv)$', '', name.split('__')[-1], flags=re.I).lower()
    stem = re.sub(r'^(\d+[_-])+', '', stem)
    return re.sub(r'^(seed|seeds|data|sample|dump)[_-]|[_-](seed|seeds|data|sample)$', '', stem)


def align(rows, columns):
    """Map (cols, values) to dicts over the schema's column order; drop rows that do not fit."""
    out, bad = [], 0
    lc = [c.lower() for c in columns]
    for cols, vals in rows:
        names = cols or lc
        if len(names) != len(vals):
            bad += 1
            continue
        d = dict(zip(names, vals))
        if not set(d) <= set(lc):
            bad += 1
            continue
        out.append(d)
    return out, bad


def file_key(path):
    """Name under which a repository file is recorded: the path with '/' as '__', at most 150 characters."""
    x = re.sub(r'[<>:"|?*\x00-\x1f]', '_', path.replace('/', '__').replace(chr(92), '__')[-150:])
    return x.rstrip('. ') + ('_' if x != x.rstrip('. ') else '')


def repository_rows(archive):
    """relation -> list of (attributes or None, values). SQL files with CREATE TABLE are read first, then other SQL, CSV and TSV files."""
    schema_files, sql_files, tables = [], [], []
    for m in archive.infolist():
        name = m.filename.lower()
        if m.is_dir() or not name.endswith(('.sql', '.csv', '.tsv')):
            continue
        key = file_key(m.filename.split('/', 1)[-1])
        if name.endswith('.sql') and b'create table' in archive.read(m).lower():
            if m.file_size <= 2_000_000:
                schema_files.append((key, m))
        elif m.file_size <= 50_000_000:
            (sql_files if name.endswith('.sql') else tables).append((key, m))
    order = lambda files: sorted(files, key=lambda z: z[0].lower())
    out = defaultdict(list)
    for _, m in order(schema_files) + order(sql_files):
        for t, rows in parse_rows(archive.read(m).decode('utf-8', errors='replace')).items():
            out[t].extend(rows)
    for key, m in [z for e in ('.csv', '.tsv') for z in order(tables) if z[0].lower().endswith(e)]:
        lines = csv.reader(io.StringIO(archive.read(m).decode('utf-8', errors='replace'), newline=''), delimiter='\t' if key.lower().endswith('.tsv') else ',')
        try:
            header = [h.strip().strip('"').lower() for h in next(lines, None) or []]
            for i, row in enumerate(lines if header else []):
                if i >= CSV_ROWS:
                    break
                out[csv_table(key)].append((header, [None if v in ('', 'NULL', '\\N') else v for v in row]))
        except csv.Error:
            continue
    return out


def schema_records(schema, raw):
    """{relation number: [[value, ...], ...]} for the relations with records; missing values are empty strings."""
    bare = [t.strip().strip('"').lower().split('.')[-1] for t, *_ in schema]
    found = {}
    for b, (_, cols, pk, _) in zip(bare, schema):
        rows, _ = align(raw.get(b, []), [c for c, _, _ in cols])
        if rows and len(pk) == 1:                        # an omitted auto-increment key is numbered in the order of insertion
            k = pk[0].lower()
            if all(k not in r for r in rows) and re.search(r'int|serial|number', {c.lower(): str(t).lower() for c, t, _ in cols}.get(k, '')):
                for i, r in enumerate(rows, 1):
                    r[k] = str(i)
        found[b] = rows
    resolve_subqueries(found)
    text = lambda v: '' if v is None else str(v)
    return {i: [[text(r.get(c.lower())) for c, _, _ in cols] for r in found[b]] for i, (b, (_, cols, _, _)) in enumerate(zip(bare, schema)) if found[b]}


def records_digest(records):
    return hashlib.sha256(json.dumps(sorted(records.items()), ensure_ascii=False).encode('utf-8', 'surrogatepass')).hexdigest()
