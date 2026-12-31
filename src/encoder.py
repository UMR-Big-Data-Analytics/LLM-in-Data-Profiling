"""The Encoder: ModernBERT-large, fine-tuned to score every IND of a schema that references a declared key.

    python src/encoder.py train   --seed 206 --out models/206        # seeds of the paper: 206-210
    python src/encoder.py predict --model models/206 --schemas data/schemapile.jsonl.gz --out scores.jsonl

Needs torch and transformers (requirements-models.txt) and a GPU with 24 GB. The whole schema is read once, every attribute is
the mean of its token vectors, and a small network scores each pair. Loss: weighted cross entropy, one schema per step,
AdamW with learning rate 2e-5 and two epochs, both chosen by five-fold cross-validation on the training schemas.
"""
import argparse
import gzip
import json
import os
import random
from pathlib import Path

import numpy as np

MODEL = 'answerdotai/ModernBERT-large'
REVISION = '45bb4654a4d5aaff24dd11d4781fa46d39bf8c13'
MAX_TOKENS = 8192
LEARNING_RATE, EPOCHS = 2e-5, 2
HERE = Path(__file__).resolve().parents[1]


def read(path):
    with (gzip.open if str(path).endswith('.gz') else open)(path, 'rt', encoding='utf-8') as fh:
        return [json.loads(line) for line in fh]


def text_and_spans(schema, types=True, not_null=True):
    """The schema text of the prompts and the character span of every attribute in it."""
    lines, spans, pos = [], [], 0
    for t, cols, pk, unique in schema:
        line = f'{t}: '
        for j, (c, ty, nn) in enumerate(cols):
            line += ', ' if j else ''
            start = pos + len(line)
            line += c + (f' {ty}' if types else '') + (' NOT NULL' if not_null and nn else '')
            spans.append((start, pos + len(line)))
        line += f"; PRIMARY KEY ({', '.join(pk)})" if pk else ''
        line += ''.join(f'; UNIQUE ({u})' for u in unique)
        lines.append(line)
        pos += len(line) + 1
    return '\n'.join(lines), spans


def candidates(schema):
    """All pairs (attribute, single-attribute key) as global attribute numbers, and their names 'i.j>k.l'."""
    where = [(i, j) for i, (_, cols, _, _) in enumerate(schema) for j in range(len(cols))]
    number = {w: n for n, w in enumerate(where)}
    pairs, names = [], []
    for i, (_, cols, pk, unique) in enumerate(schema):
        cs = [c for c, _, _ in cols]
        single = list(pk) if len(pk) == 1 else []
        for k in dict.fromkeys(single + [u for u in unique if u not in single]):
            if k in cs:
                for (a, b), n in number.items():
                    if (a, b) != (i, cs.index(k)):
                        pairs.append((n, number[i, cs.index(k)]))
                        names.append(f'{a}.{b}>{i}.{cs.index(k)}')
    return pairs, names


class Encoder:
    def __init__(self, path, revision=None):
        import torch
        from transformers import AutoModel, AutoTokenizer
        kw = {'revision': revision} if revision else {}
        self.tok = AutoTokenizer.from_pretrained(path, **kw)
        self.enc = AutoModel.from_pretrained(path, attn_implementation='sdpa', **kw).to('cuda')
        h = self.enc.config.hidden_size
        self.head = torch.nn.Sequential(torch.nn.Linear(4 * h, 256), torch.nn.ReLU(), torch.nn.Linear(256, 1)).to('cuda')

    def parameters(self):
        return list(self.enc.parameters()) + list(self.head.parameters())

    def train(self, on):
        self.enc.train(on)
        self.head.train(on)

    def tokenize(self, schema):
        """Token ids and the token numbers of every attribute. NOT NULL and then types are left out if the text is too long."""
        for types, not_null in ((True, True), (True, False), (False, False)):
            text, spans = text_and_spans(schema, types, not_null)
            enc = self.tok(text, return_offsets_mapping=True)
            if len(enc['input_ids']) <= MAX_TOKENS:
                break
        pool, j = [[] for _ in spans], 0
        for i, (a, b) in enumerate(enc['offset_mapping'][:MAX_TOKENS]):
            if b <= a:
                continue
            while j < len(spans) and spans[j][1] <= a:
                j += 1
            k = j
            while k < len(spans) and spans[k][0] < b:
                if a < spans[k][1]:
                    pool[k].append(i)
                k += 1
        return enc['input_ids'][:MAX_TOKENS], pool

    def logits(self, ids, pool, pairs):
        import torch
        x = torch.tensor([ids], device='cuda')
        with torch.autocast('cuda', dtype=torch.bfloat16):
            h = self.enc(input_ids=x, attention_mask=torch.ones_like(x)).last_hidden_state[0]
        P = torch.zeros(len(pool), len(ids), device='cuda')
        for g, idx in enumerate(pool):
            if idx:
                P[g, idx] = 1. / len(idx)
        E = P @ h.float()
        p = torch.tensor(np.asarray(pairs, dtype=np.int64).reshape(-1, 2), device='cuda')
        s, t = E[p[:, 0]], E[p[:, 1]]
        return self.head(torch.cat([s, t, s * t, (s - t).abs()], dim=-1)).squeeze(-1)

    def save(self, out):
        import torch
        self.enc.save_pretrained(Path(out) / 'encoder')
        self.tok.save_pretrained(Path(out) / 'encoder')
        torch.save(self.head.state_dict(), Path(out) / 'head.pt')

    @classmethod
    def load(cls, path):
        import torch
        m = cls(Path(path) / 'encoder')
        m.head.load_state_dict(torch.load(Path(path) / 'head.pt', map_location='cuda'))
        m.train(False)
        return m


def train(seed, out):
    import torch
    from transformers import get_linear_schedule_with_warmup
    os.environ.setdefault('CUBLAS_WORKSPACE_CONFIG', ':4096:8')
    for f in (random.seed, np.random.seed, torch.manual_seed, torch.cuda.manual_seed_all):
        f(seed)
    torch.use_deterministic_algorithms(True, warn_only=True)
    data = read(HERE / 'data' / 'encoder-training.jsonl.gz')
    m = Encoder(MODEL, REVISION)
    m.enc.gradient_checkpointing_enable()      # needed for schemas of up to 8,192 tokens on 24 GB
    m.train(True)
    y = np.concatenate([[r[2] for r in d['rows']] for d in data])
    w_pos, w_neg = len(y) / (2 * y.sum()), len(y) / (2 * (len(y) - y.sum()))
    steps = len(data) * EPOCHS
    opt = torch.optim.AdamW(m.parameters(), lr=LEARNING_RATE, weight_decay=.01)
    schedule = get_linear_schedule_with_warmup(opt, int(.1 * steps), steps)
    loss_of = torch.nn.BCEWithLogitsLoss(reduction='none')
    rng, step = np.random.default_rng(seed), 0
    for _ in range(EPOCHS):
        for i in rng.permutation(np.arange(len(data))):
            ids, pool = m.tokenize(data[i]['schema'])
            rows = np.asarray(data[i]['rows'], dtype=np.int64)
            lab = torch.tensor(rows[:, 2], dtype=torch.float32, device='cuda')
            w = torch.where(lab > .5, torch.tensor(w_pos, device='cuda'), torch.tensor(w_neg, device='cuda'))
            loss = (loss_of(m.logits(ids, pool, rows[:, :2]), lab) * w).mean()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(m.parameters(), 1.)
            opt.step()
            schedule.step()
            opt.zero_grad(set_to_none=True)
            step += 1
            if step % 500 == 0:
                print(f'step {step} of {steps}, loss {loss.item():.4f}', flush=True)
    m.save(out)


def predict(model, schemas, out):
    import torch
    m = Encoder.load(model)
    with open(out, 'w', encoding='utf-8') as fh, torch.no_grad():
        for u in read(schemas):
            pairs, names = candidates(u['schema'])
            p = torch.sigmoid(m.logits(*m.tokenize(u['schema']), pairs)).float().cpu().tolist() if pairs else []
            fh.write(json.dumps({'unit': u['unit'], 'scores': dict(zip(names, p))}) + '\n')


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('what', choices=('train', 'predict'))
    ap.add_argument('--seed', type=int, default=206)
    ap.add_argument('--model')
    ap.add_argument('--schemas', default=HERE / 'data' / 'schemapile.jsonl.gz')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    train(a.seed, a.out) if a.what == 'train' else predict(a.model, a.schemas, a.out)
