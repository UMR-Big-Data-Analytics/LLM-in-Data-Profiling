"""Download the GitHub schemas that we may not redistribute and check them against the schemas used in the paper.

    python data/rebuild.py                 # all samples, about 20 minutes; can be interrupted and resumed
    python data/rebuild.py --sample test1  # main, test1, test2, instances or generated
    python data/rebuild.py --limit 5       # a quick test

Every repository is read at the commit in github_schemas.csv. The script parses the SQL file and compares a SHA-256 hash of
the parsed schema. Only schemas with the same hash are written to data/rebuilt/<sample>.jsonl; the archives are not unpacked.
For the 120 GitHub instances, the records are read as well and compared in the same way.
"""
import argparse
import csv
import hashlib
import io
import json
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'src'))
from records import file_key, records_digest, repository_rows, schema_records  # noqa: E402
from sql_schema import parse_sql, schema_view  # noqa: E402


def digest(tables):
    return hashlib.sha256(json.dumps(tables, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def archive(repository, commit):
    req = urllib.request.Request(f'https://codeload.github.com/{repository}/zip/{commit}', headers={'User-Agent': 'schema-rebuild'})
    return zipfile.ZipFile(io.BytesIO(urllib.request.urlopen(req, timeout=180).read()))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--sample')
    ap.add_argument('--limit', type=int, help='number of repositories')
    a = ap.parse_args()
    with open(HERE / 'github_schemas.csv', encoding='utf-8', newline='') as fh:
        rows = [r for r in csv.DictReader(fh) if a.sample in (None, r['sample'])]
    out = HERE / 'rebuilt'
    out.mkdir(exist_ok=True)
    done = {json.loads(line)['unit'] for p in out.glob('*.jsonl') for line in open(p, encoding='utf-8')}
    repos = {}
    for r in rows:
        if r['unit'] not in done:
            repos.setdefault((r['repository'], r['commit']), []).append(r)
    count = {'identical': len([r for r in rows if r['unit'] in done])}
    for (repo, commit), units in list(repos.items())[:a.limit]:
        found, records = {}, {}
        if commit:
            try:
                with archive(repo, commit) as z:
                    raw = None
                    names = {file_key(m.filename.split('/', 1)[-1]): m for m in z.infolist() if m.filename.lower().endswith('.sql')}
                    for r in units:
                        if r['file'] in names:
                            found[r['unit']] = parse_sql(z.read(names[r['file']]).decode('utf-8', errors='replace'))
                            if r['records_sha256'] and digest(found[r['unit']]) == r['schema_sha256']:
                                raw = raw or repository_rows(z)
                                records[r['unit']] = schema_records(schema_view(found[r['unit']]), raw)
            except urllib.error.HTTPError as e:
                print(f'{repo}: not available (HTTP {e.code})')
            time.sleep(.5)
        for r in units:
            t = found.get(r['unit'])
            state = 'not available' if t is None else 'identical' if digest(t) == r['schema_sha256'] else 'changed'
            if r['unit'] in records and records_digest(records[r['unit']]) != r['records_sha256']:
                state = 'records changed'
            count[state] = count.get(state, 0) + 1
            if state == 'identical':
                with open(out / f"{r['sample']}.jsonl", 'a', encoding='utf-8') as fh:
                    fks = [[t_, f['COLUMNS'], f['FOREIGN_TABLE'], f['REFERRED_COLUMNS']] for t_, d in t.items() for f in d['FOREIGN_KEYS']]
                    fh.write(json.dumps({'unit': r['unit'], 'name': f"{repo.lower()}::{r['file']}", 'schema': schema_view(t), 'foreign_keys': fks,
                                         **({'records': records[r['unit']]} if r['unit'] in records else {})}, ensure_ascii=False) + '\n')
            print(r['unit'], state, flush=True)
    print(count)


if __name__ == '__main__':
    main()
