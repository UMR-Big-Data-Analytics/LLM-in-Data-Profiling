"""Draws Figures 3 and 4 from the values that reproduce.py writes to results/reproduced (needs matplotlib)."""
import csv
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402

OUT = Path(__file__).resolve().parent / 'results' / 'reproduced'


def rows(name):
    with open(OUT / name, encoding='utf-8', newline='') as fh:
        return list(csv.DictReader(fh))


def figure3():
    val = {(r['row'], r['method or measure']): float(r['recomputed']) for r in rows('figure3.csv')}
    samples = ['main', 'test1', 'test2', 'test3']
    fig, axes = plt.subplots(1, 2, figsize=(6, 2.3), sharey=True)
    for ax, cue in zip(axes, ('without', 'with')):
        for m, style in (('LLM', 'o'), ('Encoder', 's')):
            ax.plot(samples, [val[s, f'{m}, {cue} a direct name match'] for s in samples], style, label=m)
        ax.set_title(f'{cue.capitalize()} a direct name match', fontsize=9)
    axes[0].set_ylabel('Recall (%)')
    axes[0].legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT / 'figure3.pdf')


def figure4():
    data = rows('figure4-curves.csv')
    fig, axes = plt.subplots(1, 2, figsize=(6, 2.5), sharex=True)
    for ax, col in zip(axes, ('valid INDs known (%)', 'reachable FKs known (%)')):
        for m in dict.fromkeys(r['method'] for r in data):
            ax.plot([int(r['checks']) for r in data if r['method'] == m], [float(r[col]) for r in data if r['method'] == m], label=m)
        ax.set_xlabel('INDs checked')
        ax.set_ylabel(col)
    axes[1].legend(fontsize=6)
    fig.tight_layout()
    fig.savefig(OUT / 'figure4.pdf')


figure3()
figure4()
print(f'figure3.pdf and figure4.pdf written to {OUT}')
