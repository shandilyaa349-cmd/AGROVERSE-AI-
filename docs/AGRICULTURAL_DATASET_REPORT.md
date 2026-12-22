# Agricultural trade QA prototype

## Release scope

The `tools/agri_finetune/data/prototype_v1/` release contains 500 synthetic
question and answer examples for local experimentation. It contains no live
market observations, company contacts or verified company requirements. The
existing `data/train.jsonl` and `data/eval.jsonl` remain unchanged.

| Split | Examples | English | Hindi | Hinglish |
| --- | ---: | ---: | ---: | ---: |
| Train | 360 | 120 | 120 | 120 |
| Validation | 60 | 20 | 20 | 20 |
| Held-out test | 80 | 27 | 27 | 26 |

The generator combines 25 authored trade question families with 20 commodity
names. Each combination has one language. Hindi uses Devanagari and Hinglish
uses Romanized Hindi mixed with English. Topics include quotations, evidence,
shipping documents, payment terms, policy checks and privacy. The examples
avoid biological procedures and specific regulatory determinations.

## Provenance and review

Each row carries a stable ID, family, commodity, language, source ID, synthetic
flag and review status. `sources.json` maps source IDs to sections of the
authored generator. These are synthetic guidance categories, with no external
evidence or claim of source verification. `manifest.json` records SHA-256
hashes for the splits and source registry. No third-party text was imported.

The review status is `automated_only`. Automated checks cover structure,
labels, source IDs, hashes, language coverage, normalized question duplicates,
family separation and common private-data patterns. The generator rejects
matching private text before writing. Pattern screening can miss names,
addresses and unfamiliar identifiers. Native-speaker and agricultural trade
expert review remain outstanding.

## Split limitations

Families are assigned wholly to one split. Validation covers price variation,
missing prices and quotation requests. The test set covers weight discrepancies,
quality disputes, source attribution and privacy. Keep test data out of training
and tuning. Commodity names and general trade concepts recur across splits.
The examples share templates and answers within families, so 500 rows do not
represent 500 independent scenarios. Exact normalized question checks cannot
detect all semantic or translated duplicates. This is a prototype for pipeline
checks and narrow evaluation. It cannot establish real-world trade accuracy.

## Reproduce and check

Run from the repository root with Python 3.10 or newer. Regeneration overwrites
only the versioned prototype release files.

```powershell
python tools/agri_finetune/data/generate_prototype.py
python -m tools.agri_finetune.dataset_validate
python -m unittest tools.agri_finetune.test_dataset_validate tools.agri_finetune.test_data
python -m tools.agri_finetune.train --dry-run --train-file tools/agri_finetune/data/prototype_v1/train.jsonl --eval-file tools/agri_finetune/data/prototype_v1/validation.jsonl
```

The training dry run uses validation only. The held-out test file is reserved
for final evaluation. No model training, external services or deployment are
required for these checks. Before production use, expand with licensed,
independently authored cases, review translations and privacy manually, and
evaluate factual grounding on a separate representative test set.
