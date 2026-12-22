# Grounded agricultural QA and tool-call dataset v2

## Release

`tools/agri_finetune/data/grounded_v2/` contains 224 original synthetic
examples. V1 and `challenges_v1.jsonl` remain unchanged.

| Split | Grounding | Tool call | Total | Scenario families |
| --- | ---: | ---: | ---: | ---: |
| Train | 112 | 48 | 160 | 20 |
| Validation | 16 | 16 | 32 | 4 |
| Held-out test | 16 | 16 | 32 | 4 |

Each family has eight commodity variants. The release includes English,
Hindi and Hinglish questions. Localized grounding answers use the same
English synthetic evidence labels. Some grounded examples offer tools and
require a direct answer from the supplied notes. Keep the test split out of
training and tuning.

Grounding cases cover dated stock, missing prices, expiry, buyer evidence,
unit and currency conversion, minimum orders, document status, grade
differences, allocation, destination scope, attribution, unverified duties
and untrusted note instructions. Held-out families cover partial allocation,
superseded revisions, shipment status and inspection reports. Validation covers
historical comparisons, incomplete landed costs, quote comparisons and policy
notices. The validation and test tool operations are exposed in the tool
definitions during training, but their call targets are held out.

## Shared schema for training and evaluation

The contract is implemented in `tools.agri_finetune.dataset_v2`. Agent 3 can
use `to_messages(row)` to obtain the conversation and function definitions.
Pass the conversation positionally to the tokenizer.

```python
from tools.agri_finetune.data import encode_qwen_tools
from tools.agri_finetune.dataset_v2 import to_messages

payload = to_messages(row)
encoded = encode_qwen_tools(tokenizer, row, max_length=2048)
```

`tools` contains OpenAI-style function definitions with JSON Schema
parameters. `tool_call` is null for direct answers or an object with
`name` and an arguments object. The adapter places it in the assistant
message's `tool_calls` list. Evidence is included in the user prompt as
untrusted synthetic data. Do not use the target answer as prompt context.
For tool rows, `answer` is a JSON string and `expected_tool` mirrors the
call for the existing JSON evaluator. The native evaluator parses Qwen
`<tool_call>` delimiters. No tool is executed. The shared native contract
test checks that the training and evaluation messages agree.

Mask the prompt and padding during training. Measure token lengths with
the actual tokenizer and reject overlength examples rather than silently
truncating the evidence, tool definitions or target. The existing plain
question/answer training path does not consume this native contract by itself.
Use `encode_qwen_tools` for native encoding.

## Provenance and checks

Each `[S1]` or `[S2]` label identifies a synthetic note within that row.
`TOOL-SPEC` identifies the authored definitions in `dataset_v2.py`.
All values, quotes, lots and notes are fictional fixtures. No external data,
contacts or live tool responses were collected. Review is automated only.

```powershell
python -m tools.agri_finetune.generate_dataset_v2
python -m tools.agri_finetune.generate_dataset_v2 --check
python -m tools.agri_finetune.dataset_v2
python -m unittest tools.agri_finetune.test_dataset_v2
python -m unittest tools.agri_finetune.test_native_tools
```

Checks cover reproducible bytes, counts, normalized question deduplication,
family separation, citation labels, common private-data patterns, tool
schemas and native message structure. All 224 examples passed native encoding
with the local Qwen2.5 tokenizer offline. Full sequence lengths ranged from
89–1166 tokens for train, 107–1230 for validation and 101–1201 for test.
Other tokenizers can produce different lengths.

## Limitations

Eight variants share each scenario template. Family isolation reduces direct
template leakage, but commodities, tool definitions and broad concepts recur.
The test set is small and uses the same synthetic authoring process. Citation
checks verify labels and reference phrases, and cannot establish entailment.
Pattern filtering cannot detect every private detail. The dataset has no
tool-result conversations or multi-turn tool execution. Human trade and
language review, independent scenarios and model-level evaluation remain
necessary. No training or model quality improvement is claimed here.
