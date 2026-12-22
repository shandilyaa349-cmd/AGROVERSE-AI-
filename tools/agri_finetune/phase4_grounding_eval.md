# Phase 4 grounding evaluation

## Scope

The Phase 3 V3/candidate comparison reported numeric support of 0.361 on 18
and 0.357 on 14 examples respectively. Those denominators differ, and the
literal metric can penalize correct calculations. The candidate also reached
0.714 required phrase recall and passed two of three tool cases. These results
do not justify another CPU training run for the current task.

The new structured path accepts caller-authorized sources and an explicitly
resolved record scope. Use a lot or shipment identifier in the subject when
multiple lots exist. It retrieves matching facts, validates their quotes,
retains citations for agreeing records and abstains on conflicts or ambiguity.
The caller must supply all relevant authorized records. Oversized inputs fail
closed. It can calculate a remainder or percentage share from two validated
fields with the same subject, unit and period. The caller selects which field
is the total and which is the subset.

The deterministic answer is the constrained output. An optional prompt contains
only the validated observation for rephrasing. Generated prose still requires
separate validation. The existing native literal check also recognizes grouped
numbers and percentages. No routing, provider defaults or model weights change.
The structured APIs require explicit integration by a caller and do not
automatically replace the existing ASK flow.

## Reproduce

From the repository root, using the backend environment

```powershell
$py = '.\backend\.venv\Scripts\python.exe'
& $py -m pytest backend/tests/test_native_grounding.py backend/tests/test_phase4_grounding.py -q
& $py -m tools.agri_finetune.phase4_grounding_eval
```

## Evaluation design and limitations

The two fixed synthetic holdouts contain 22 retrieval cases and 13 arithmetic
cases. Expected outcomes are authored separately from the implementation and
are scored by status, value and citations where applicable. Retrieval cases
cover missing records, conflicting periods or units, invalid quotes and
agreement. Arithmetic cases cover rounding, zero, incompatible units and
missing values. Digests are printed with results for reproducibility.
The unit tests use separate fixtures. Keep these holdouts fixed for future
comparisons and use new development cases for tuning.

The current run passed 22/22 retrieval and 13/13 arithmetic cases. The same
agent authored the implementation and fixtures. The cases have no independent
expert review. They test structured processing with supplied facts and scopes.
They do not measure natural-language extraction, multilingual answer quality,
source authenticity, arbitrary prose entailment or end-to-end model accuracy.
Literal quote matching can miss negation and relationships within a sentence.
An independent evaluator should add unseen real-world-style records, assess
claim entailment and citation accuracy, and compare paired model outputs on
the same cases before any promotion decision.
