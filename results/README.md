# Recorded answers and scores

Every file in `recorded/` is a gzipped JSON Lines file with one object per schema, relation or set of candidates (`unit`). We store the parsed answers and not the raw text, because the raw text repeats names from schemas that we may not redistribute.

## Notation

* Relations and attributes are numbered from 0 in the order of the schema. `2.5>0.0` is the IND from attribute 5 of relation 2 to attribute 0 of relation 0, and `2.5+2.6>0.0+0.1` is a composite IND.
* Within one relation, only attributes are numbered: `3>7` and `3+4>7` are FDs, `0+2` is a UCC. For generated columns, FDs also name the relation: `7.3+7.4>7.6`.
* The relations of Parciak et al., *crash-50k* and MEPS are public and keep their attribute names.
* `x1`, `x2`, ... stand for proposals with a name that does not occur in the schema. A final `+` marks a composite one.
* A list of `[n, order]` pairs is a ranking with ties: `n` of the random tie orders gave this order.
* The LLM has one entry per repetition (three, unless noted otherwise), the Encoder one per training seed (five).

## `propose/` (Tables 2 and 3, Figure 3)

| Field | Meaning |
|---|---|
| `truth` | ground truth; for INDs with a flag: 1 with and 0 without a direct name match |
| `llm`, `dm`, ... | proposals of each method, best first if the method ranks |
| `llm_sizes` | number of proposals of the LLM; the other methods get as many |
| `llm_by_confidence` | the LLM's unary INDs, ordered by its confidence |
| `encoder_chosen` | INDs above the Encoder's threshold, chosen on the training schemas |
| `composite_rule` | composite INDs that complete the FK Name Rule and the Encoder |

## `guide/` (Table 4, Figure 4)

| Field | Meaning |
|---|---|
| `candidates` | number of candidates; in `ind-complete`, the INDs themselves (same order as in `ind`) |
| `pairs` | the candidates: two attributes for UCCs, `determinant>dependent` for FDs |
| `valid`, `declared` | one digit per candidate: 1 if it holds on the records, 1 if it is declared (for FDs: in the ground truth) |
| `states` | the previous checks: `h` is their number, `checked` lists the checked candidates and `implied` those whose validity follows |
| `suggestions` | up to ten candidate numbers per method, best first; -1 is a suggestion that is not a candidate |
| `orders`, `llm_rounds` | complete discovery: order of each method and suggestions of the LLM per round |
| `llm_seconds`, `llm_tokens` | time per round and `[input, output]` tokens |

`+statistics` marks methods that also receive instance statistics.

## `rank/` (Table 5)

| Field | Meaning |
|---|---|
| `candidates` | the dependencies that hold on the records |
| `declared`, `truth` | the genuine ones, as digits or as a list |
| `declared_key_target` | 1 if the IND references a declared key |
| `primary_key` | number of the candidate that is the declared primary key |
| `score`, or the name of the method | one score per candidate, higher is better |
| `cost` | one value per candidate, lower is better |
| `llm_rankings` | the LLM's first 20 candidates in four repetitions; `null` is an unreadable answer |

`+keys` marks methods that see the declared keys.

## `side/` (numbers in the text)

One object per schema or relation, with the units of `recorded/`. The values are recall from 0 to 1 unless noted otherwise. They come from the same evaluation as the tables, but the answers behind them are not included.

| File | Section | Content |
|---|---|---|
| `fk-models` | 4.1, 5.1 | other LLMs, one value per repetition, with the mean `[input, output]` tokens; `gpt_6_luna` ran on 149 SchemaPile schemas and counts unary FKs, `gpt_6_luna_more_text` adds other SQL statements of the file, `llm_without_relation_names` hides the relation names; `dm` (Gemini Decision 2) and `jev` ran on 60 schemas |
| `fk-names` | 5.1 | original and abbreviated names; the Encoder values are means over two training seeds |
| `fk-prompts` | 5.1 | prompt variants |
| `fk-no-keys` | 5.1 | proposing without declared keys; `encoder_with_proposed_keys` uses the keys proposed by the Key Classifier, `llm_with_proposed_keys` those proposed by the LLM |
| `fk-ranked-list` | 5.1 | unary FKs among the first k, with k = number of declared FKs (`declared`) or ten (`ten`) |
| `fk-pipeline` | 5.1 | our schema-only version of LLM-FK: recall, precision for unary FKs, tokens per schema |
| `ucc-order-propose`, `ucc-order-rank` | 5.2, 7.2 | original and shuffled attributes; for ranking, 1 if the declared primary key is first |
| `fd-data` | 5.3 | FDs proposed with statistics and records |
| `ind-check` | 4.2, 5.1, 5.4 | records, declared and reachable FKs, and the LLM's proposals checked on the records, per repetition |
| `ucc-check` | 5.4 | primary keys that the LLM proposes in three runs, and how many are unique |
| `ind-ranking` | 5.1, 7.1 | the LLM with one IND per request, and ML-FK and HOPF on generated records; `+keys` lists INDs that reference a declared key first |
| `single-runs.json` | 5.1, 5.4, 8 | runtimes, blinded review, opaque names, MEPS proposals, recall on 148 newer repositories with and without traces of AI coding tools (not listed per repository), recognition test of the DM (`[probability, recognised]`) |
