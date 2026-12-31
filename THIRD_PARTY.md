# Third-party data, models and code

| Source | Used for | License | How to get it |
|---|---|---|---|
| [SchemaPile](https://zenodo.org/records/12682521) (Döhmen et al., SIGMOD 2024), permissively licensed subset | main sample, test 3, Encoder training | CC BY 4.0; every schema keeps the license of its repository | included; each record names its URL and license. We removed values and comments. |
| Schemas from newer GitHub repositories | main sample, tests 1 and 2, instances, generated columns | mostly none | `python data/rebuild.py` |
| Annotated relations of [Parciak et al.](https://zenodo.org/records/8098909) | proposing FDs | CC BY 4.0 | download from Zenodo; recorded answers use their attribute names |
| [MEPS HC-251](https://meps.ahrq.gov/) (AHRQ) | guiding FDs | public use file with data use terms | download from AHRQ |
| [Chicago traffic crashes](https://data.cityofchicago.org/) | guiding FDs (*crash-50k*) | terms of the city's data portal | download from the portal |
| [ModernBERT-large](https://huggingface.co/answerdotai/ModernBERT-large), revision `45bb4654` | Encoder | Apache-2.0 | downloaded by `src/encoder.py` |
| [all-mpnet-base-v2](https://huggingface.co/sentence-transformers/all-mpnet-base-v2) | Key Classifier, FD Classifier | Apache-2.0 | Hugging Face |
| [AFD measures](https://github.com/UHasselt-DSI-Data-Systems-Lab/paper-afd-comparative-study) (Parciak et al.) | RFI'+, µ+ | MIT | their repository |
| [HyFD, HyUCC](https://github.com/HPI-Information-Systems/metanome-algorithms) | discovering FDs and UCCs | Apache-2.0 | their repository |
| Auto-Relate | ranking FDs | no license file | the authors' repository |

If you are the author of a listed schema and want it removed, please open an issue.
