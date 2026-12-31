# Genuineness Scoring for Dependency Discovery

Code, data and recorded model answers for the paper *Genuineness Scoring for Dependency Discovery: How can Language Models Support your Data Profiling?* (Seeger and Papenbrock, Philipps-Universität Marburg).

We compare large language models (LLM), a decision model (DM) and simpler methods in three tasks: **proposing** dependencies from a schema, **guiding** a discovery to the next candidates, and **ranking** discovered dependencies. Each task covers inclusion dependencies (INDs), unique column combinations (UCCs) and functional dependencies (FDs).

## Reproduce the tables and figures

Python 3.10 or newer is enough. No API key, GPU or download is needed.

```bash
python reproduce.py              # all parts, about two minutes
python reproduce.py table3       # one part
pip install matplotlib && python plots.py
```

`reproduce.py` scores the recorded answers again, prints how many values match the paper and writes them to `results/reproduced/`.

| Paper | Command | Time | Input in `results/recorded/` |
|---|---|---|---|
| Table 2, proposing | `python reproduce.py table2` | 2 s | `propose/` |
| Table 3, proposal budgets | `python reproduce.py table3` | 1 s | `propose/ind-*` |
| Figure 3, FKs without a direct name match | `python reproduce.py figure3` | 1 s | `propose/ind-*` |
| Table 4, guiding | `python reproduce.py table4` | 2 s | `guide/` |
| Figure 4, complete IND discovery | `python reproduce.py figure4` | 1 min | `guide/ind-complete` |
| Table 5, ranking | `python reproduce.py table5` | 10 s | `rank/` |
| Figure 5, summary | uses the values of Tables 2, 4 and 5 | | |
| Numbers only in the text | `python reproduce.py side` | 1 min | `results/side/` and `recorded/` |

All 250 values match. Six of them are marked `ok (rounding)`: the paper rounded an already rounded number, so its last digit is 0.1 higher than direct rounding gives (for example 21.6 instead of 21.5 for the LLM with statistics on MEPS).

### Side experiments

`python reproduce.py side` recomputes the numbers that the paper gives only in the text, such as other LLMs, abbreviated names, prompt variants, missing key declarations, shuffled attributes, the check of the proposals on the records and the costs. It is not part of the default run. `results/reproduced/side.csv` lists each statement with its section, the recomputed value and the value in the paper. The inputs in `results/side/` are scores and counts per schema or relation, described in [results/README.md](results/README.md). Runtimes, the blinded review and other single measurements are in `results/side/single-runs.json` as we measured them.

## Run the methods again

```bash
pip install -r requirements.txt
python experiments/propose.py --class ind --method rule --sample test3    # FK Name Rule, no key needed
python experiments/propose.py --class ind --method llm --sample test3 --limit 5
python experiments/guide.py   --class ind --method llm --checks 40 --limit 5
python experiments/rank.py    --class fd --limit 1
```

The LLM is Claude Haiku 5.5 (`claude-haiku-5-5`) with default settings. Set `ANTHROPIC_API_KEY`; the scripts show a cost estimate and ask before they call the API. Each script prints the new value next to the recorded one for the same schemas. New answers differ slightly from the recorded ones. `experiments/guide.py` and `experiments/rank.py` need the GitHub instances (see below), except for the FDs of the designed schemas.

[PROMPTS.md](PROMPTS.md) shows every prompt behind the tables and figures, including the questions for the DM (Gemini Decision 2).

The Encoder is trained with `python src/encoder.py train --seed 206 --out models/206` (seeds 206 to 210) on `data/encoder-training.jsonl.gz`. We used one NVIDIA A10 with 24 GB, Python 3.10, PyTorch 2.14 and Transformers 5.17. Scores from `python src/encoder.py predict` can be evaluated with `experiments/propose.py --method encoder --scores FILE`.

## Data

| Data | Content | Here |
|---|---|---|
| `data/schemapile.jsonl.gz` | 202 SchemaPile schemas (150 of the main sample, all 52 of test 3) with source and licence | schema text |
| `data/github_schemas.csv` | 264 schemas from GitHub repositories created after the LLM's training data ends | list with commit and checksum |
| `data/joined_relations.json` | how the 18 joined relations are built from the GitHub instances | description |
| `data/designed/` | three schemas that we designed (Institute, Shipping, Insurance), with keys, FKs, FDs and generated records; all persons and addresses are fictional | complete |
| `data/encoder-training.jsonl.gz` | 6,857 SchemaPile schemas for training the Encoder | schema text and labels |

### GitHub schemas

Most of these repositories have no licence, so we may not redistribute their files. We provide the repository, commit, file and SHA-256 checksum of each schema, and a script that downloads and checks them:

```bash
python data/rebuild.py                       # schemas, and the records of the 120 instances
python src/joined.py                         # the 18 joined relations
python experiments/guide.py --class ind      # checks every candidate on the rebuilt records
```

On 4 December 2026, 231 of the 264 schemas (88 %) could be rebuilt identically; the others have been deleted or changed, and more may follow. **For the schemas that can no longer be rebuilt, we give researchers who want to check our results access to our copies on request.** Please write to the authors; the files go to `data/restricted/`, where all scripts find them. All tables and figures can be recomputed without them, because the recorded answers cover every schema.

| Sample | Schemas | Identical |
|---|---|---|
| Main sample (newer part) | 30 | 27 |
| Test 1 | 60 | 50 |
| Test 2 | 60 | 50 |
| GitHub instances | 120 | 112 |
| Generated columns | 32 | 26 |

Some schemas belong to several samples.

### Recorded answers

`results/recorded/` holds one JSON object per schema or relation. Dependencies are written with positions instead of names: `2.5>0.0` is the IND from attribute 5 of relation 2 to attribute 0 of relation 0, `2.5+2.6>0.0+0.1` is a composite one, and inside one relation `3>7` is an FD. Relations and attributes are numbered from 0 in the order of the schema. `x1`, `x2`, ... stand for proposals that name an attribute the schema does not contain. Methods with ties store several orders with their frequency.

## Not included

* The trained Encoder weights (five models of 1.6 GB each). Their scores are recorded, and the training script is included.
* Implementations of the other baselines: Key Classifier, FD Classifier, ML-FK, Auto-Relate, RFI'+ and µ+. Their rankings or scores are recorded.
* The prompts, answers and scripts of the side experiments. We provide their scores per schema or relation. Some numbers in the text are not covered, among them the pretest and the exclusion of known schemas (Section 4.2), the time of a complete IND discovery on the GitHub instances (Section 5.4), and the cost of the DM (Section 8).
* The relations of Parciak et al., *crash-50k* and MEPS. [THIRD_PARTY.md](THIRD_PARTY.md) says where to get them.

## Structure

```
reproduce.py   recomputes tables, figures, intervals and numbers in the text
plots.py       draws Figures 3 and 4
PROMPTS.md     all prompts with examples
data/          schemas, sample lists, designed schemas, rebuild.py
src/           prompts, name-based rules, Encoder, discovery simulation, SQL parser
experiments/   run proposing, guiding and ranking again
results/       recorded answers and scores; side/ holds the side experiments
```

## Licence

Code: MIT ([LICENSE](LICENSE)). Recorded answers, designed schemas, sample lists and prompts: CC BY 4.0 ([LICENSE-DATA](LICENSE-DATA)). Third-party schemas keep their own licences ([THIRD_PARTY.md](THIRD_PARTY.md)). To cite this work, see [CITATION.cff](CITATION.cff).
