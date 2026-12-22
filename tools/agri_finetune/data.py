"""Validate and encode local question/answer examples without loading a model."""
import json
from pathlib import Path


def read_examples(path: Path, encoding: str = "legacy") -> list[dict]:
    if encoding not in ("legacy", "qwen-tools"):
        raise ValueError("Unknown training encoding.")
    rows = []
    seen = set()
    with path.open(encoding="utf-8") as source:
        for line_number, line in enumerate(source, 1):
            if not line.strip():
                continue
            if len(line) > (100000 if encoding == "qwen-tools" else 30000) or len(rows) >= 10000:
                raise ValueError("Dataset exceeds the local size limit.")
            try:
                row = json.loads(line)
                question = row["question"]
                answer = row.get("answer") if encoding == "qwen-tools" else row["answer"]
                if encoding == "qwen-tools":
                    from .native_tools import native_metadata
                    _, call, _, _ = native_metadata(row)
                    evidence = row.get("evidence", [])
                    if not isinstance(evidence, list) or not all(isinstance(item, str) for item in evidence):
                        raise ValueError("Evidence must be a list of strings.")
                    if answer is None and call is not None:
                        answer = ""
            except (ValueError, TypeError, KeyError) as exc:
                raise ValueError(f"Invalid example at line {line_number}.") from exc
            if not isinstance(question, str) or not isinstance(answer, str):
                raise TypeError(f"Expected text fields at line {line_number}.")
            question, answer = question.strip(), answer.strip()
            key = " ".join(question.casefold().split())
            if (not key or (not answer and not (encoding == "qwen-tools" and call))
                    or len(question) > 12000 or len(answer) > 12000 or key in seen):
                raise ValueError(f"Empty, oversized or duplicate example at line {line_number}.")
            seen.add(key)
            example = {"question": question, "answer": answer}
            if encoding == "qwen-tools":
                example = dict(row, question=question, answer=answer)
            rows.append(example)
    if not rows:
        raise ValueError("Dataset is empty.")
    return rows


def validate_splits(train: list[dict[str, str]], evaluation: list[dict[str, str]]) -> None:
    if len(train) < 2 or not evaluation:
        raise ValueError("At least two training examples and one evaluation example are required.")
    train_keys = {" ".join(row["question"].casefold().split()) for row in train}
    eval_keys = {" ".join(row["question"].casefold().split()) for row in evaluation}
    if train_keys & eval_keys:
        raise ValueError("Training and evaluation questions must be distinct.")


def encode_example(tokenizer, row: dict, max_length: int, encoding: str = "legacy") -> dict[str, list[int]]:
    if max_length < 8 or tokenizer.eos_token_id is None:
        raise ValueError("A sequence length of at least 8 and an EOS token are required.")
    if encoding == "qwen-tools":
        return encode_qwen_tools(tokenizer, row, max_length)
    if encoding != "legacy":
        raise ValueError("Unknown training encoding.")
    if getattr(tokenizer, "chat_template", None):
        prompt = tokenizer.apply_chat_template(
            [{"role": "user", "content": row["question"]}], tokenize=True, add_generation_prompt=True
        )
    else:
        prompt = tokenizer.encode("Question: " + row["question"] + "\nAnswer:", add_special_tokens=True)
    answer = tokenizer.encode(" " + row["answer"], add_special_tokens=False)
    # Keep at least one prompt token so the first answer token has context.
    if not prompt or not answer:
        raise ValueError("An example produced an empty prompt or answer.")
    answer = answer[:max_length - 2] + [tokenizer.eos_token_id]
    prompt = prompt[-(max_length - len(answer)):]
    ids = prompt + answer
    return {"input_ids": ids, "labels": [-100] * len(prompt) + answer, "attention_mask": [1] * len(ids)}


def encode_qwen_tools(tokenizer, row: dict, max_length: int) -> dict[str, list[int]]:
    """Use the local Qwen template for both the prompt and assistant target."""
    if not getattr(tokenizer, "chat_template", None):
        raise ValueError("Qwen tool encoding requires a tokenizer chat template.")
    from .eval_metrics import same_json
    from .native_tools import (
        native_assistant_message,
        native_messages,
        native_metadata,
        native_prompt,
        parse_native_call,
    )

    tools, call, _, _ = native_metadata(row)
    messages = native_messages(row)
    assistant = native_assistant_message(row)
    prompt = native_prompt(tokenizer, row)
    full = tokenizer.apply_chat_template(messages + [assistant], tools=tools or None, tokenize=True,
                                         add_generation_prompt=False, enable_thinking=False)
    if not prompt or full[:len(prompt)] != prompt or len(full) <= len(prompt):
        raise ValueError("Chat template does not provide a matching assistant generation prefix.")
    if call is not None:
        target_text = tokenizer.decode(full[len(prompt):], skip_special_tokens=False)
        valid, rendered_call = parse_native_call(target_text)
        if not valid or rendered_call is None or not same_json(rendered_call, call):
            raise ValueError("Chat template does not render native Qwen tool calls.")
    if len(full) > max_length:
        raise ValueError("Qwen example exceeds max length. Increase --max-length to preserve tools and target.")
    return {"input_ids": full, "labels": [-100] * len(prompt) + full[len(prompt):],
            "attention_mask": [1] * len(full)}
