"""Opt-in, offline LoRA fine-tuning for agricultural trade QA."""
import argparse
import inspect
import json
import math
import os
import time
from importlib.metadata import version
from pathlib import Path

from .checkpoint import (
    directory_hash,
    file_hash,
    publish,
    read_manifest,
    register_adapter_hooks,
    write_manifest,
)
from .data import encode_example, read_examples, validate_splits

HERE = Path(__file__).resolve().parent


def warm_start_identity(path: Path) -> str:
    """Require a local safetensors LoRA adapter and fingerprint its contents."""
    config = json.loads((path / "adapter_config.json").read_text(encoding="utf-8"))
    if (not isinstance(config, dict) or config.get("peft_type") != "LORA"
            or config.get("task_type") != "CAUSAL_LM"
            or not (path / "adapter_model.safetensors").is_file()):
        raise ValueError("Warm start requires a causal LM LoRA adapter with safetensors weights.")
    return directory_hash(path)


def supervised_token_losses(model, batch, torch):
    """Project only positions that predict supervised tokens in Qwen mode."""
    shifted = batch["labels"][:, 1:]
    positions = (shifted != -100).any(dim=0).nonzero(as_tuple=True)[0]
    if positions.numel() == 0:
        raise ValueError("Batch contains no supervised tokens.")
    labels = shifted.index_select(1, positions)
    logits = model(input_ids=batch["input_ids"], attention_mask=batch["attention_mask"],
                   logits_to_keep=positions).logits
    losses = torch.nn.functional.cross_entropy(
        logits.float().reshape(-1, logits.size(-1)), labels.reshape(-1),
        ignore_index=-100, reduction="none"
    ).reshape(labels.shape)
    return losses, labels


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-model", type=Path, help="Local causal LM and tokenizer directory")
    parser.add_argument("--warm-start-adapter", type=Path,
                        help="Trusted local PEFT LoRA adapter to initialize trainable weights")
    parser.add_argument("--encoding", choices=["legacy", "qwen-tools"], default="legacy",
                        help="Training target encoding, defaults to the v1 behavior")
    parser.add_argument("--train-file", type=Path, default=HERE / "data/train.jsonl")
    parser.add_argument("--eval-file", type=Path, default=HERE / "data/eval.jsonl")
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/agri-lora"))
    parser.add_argument("--steps", type=int, default=20, choices=range(1, 1001), metavar="1..1000")
    parser.add_argument("--batch-size", type=int, default=1, choices=range(1, 9), metavar="1..8")
    parser.add_argument("--accumulation", type=int, default=4, choices=range(1, 33), metavar="1..32")
    parser.add_argument("--max-length", type=int, default=256, choices=range(8, 2049), metavar="8..2048")
    parser.add_argument("--learning-rate", type=float, default=0.0002)
    parser.add_argument("--mixed-precision", choices=["no", "fp16", "bf16"], default="no")
    parser.add_argument("--cpu", action="store_true")
    parser.add_argument("--cpu-threads", type=int, default=2, choices=range(1, 17), metavar="1..16")
    parser.add_argument("--base-dtype", choices=["float32", "bfloat16"], default="float32")
    parser.add_argument("--gradient-checkpointing", action="store_true",
                        help="Recompute activations during backward to reduce memory use")
    parser.add_argument("--checkpoint-dir", type=Path, help="Shared checkpoint parent, defaults to OUTPUT.checkpoints")
    parser.add_argument("--checkpoint-every", type=int, default=10, choices=range(1, 1001), metavar="1..1000")
    parser.add_argument("--resume-from", type=Path, help="Trusted, complete checkpoint directory")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--dry-run", action="store_true", help="Validate datasets without loading a model")
    return parser, parser.parse_args()


def main():
    parser, args = arguments()
    if not 0 < args.learning_rate <= 0.01:
        parser.error("Learning rate must be in (0, 0.01].")
    if not 0 <= args.seed < 2**32:
        parser.error("Seed must be in [0, 2**32).")
    if args.cpu and args.mixed_precision == "fp16":
        parser.error("Use no or bf16 precision for CPU training.")
    try:
        train = read_examples(args.train_file, encoding=args.encoding)
        evaluation = read_examples(args.eval_file, encoding=args.encoding)
        validate_splits(train, evaluation)
    except (OSError, TypeError, ValueError) as exc:
        parser.error(str(exc))
    if args.dry_run:
        print(json.dumps({"training_examples": len(train), "evaluation_examples": len(evaluation), "validated": True}))
        return
    if not args.base_model or not args.base_model.is_dir() or not (args.base_model / "config.json").is_file():
        parser.error("Provide an existing local --base-model directory containing config.json.")
    if args.output_dir.exists():
        parser.error("Output directory already exists. Choose a new directory.")
    checkpoint_dir = args.checkpoint_dir or args.output_dir.with_name(args.output_dir.name + ".checkpoints")
    output_path, checkpoint_path, base_path = (
        p.resolve() for p in (args.output_dir, checkpoint_dir, args.base_model)
    )
    for left, right in ((output_path, checkpoint_path), (output_path, base_path), (checkpoint_path, base_path)):
        if left == right or left in right.parents or right in left.parents:
            parser.error("Model, output and checkpoint directories must be separate.")
    warm_hash = None
    if args.warm_start_adapter:
        warm_path = args.warm_start_adapter.resolve()
        if any(warm_path == p or warm_path in p.parents or p in warm_path.parents
               for p in (output_path, checkpoint_path)):
            parser.error("Warm-start adapter must be separate from output and checkpoint directories.")
        try:
            warm_hash = warm_start_identity(warm_path)
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            parser.error(f"Invalid local warm-start adapter: {exc}")

    # Set before importing Hugging Face libraries. Model files must already exist.
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["OMP_NUM_THREADS"] = str(args.cpu_threads)
    os.environ["MKL_NUM_THREADS"] = str(args.cpu_threads)
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    try:
        import torch
        from accelerate import Accelerator
        from accelerate.utils import DistributedType, set_seed
        from peft import LoraConfig, PeftModel, get_peft_model
        from torch.utils.data import DataLoader
        from transformers import AutoModelForCausalLM, AutoTokenizer
    except ImportError as exc:
        raise SystemExit("Install the optional fine-tuning requirements in a separate environment.") from exc

    torch.set_num_threads(args.cpu_threads)
    torch.set_num_interop_threads(1)
    accelerator = Accelerator(cpu=args.cpu, mixed_precision=args.mixed_precision,
                              gradient_accumulation_steps=args.accumulation)
    if accelerator.distributed_type not in (DistributedType.NO, DistributedType.MULTI_CPU, DistributedType.MULTI_GPU):
        parser.error("Only single-process and standard data-parallel training are supported.")
    if accelerator.device.type == "cpu" and args.mixed_precision == "fp16":
        parser.error("Use no or bf16 precision for CPU training.")
    set_seed(args.seed)
    base = str(args.base_model.resolve())
    tokenizer = AutoTokenizer.from_pretrained(base, local_files_only=True, trust_remote_code=False)
    if tokenizer.eos_token_id is None:
        parser.error("The tokenizer must define an EOS token.")
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token
    model = AutoModelForCausalLM.from_pretrained(
        base, local_files_only=True, trust_remote_code=False, use_safetensors=True,
        dtype=getattr(torch, args.base_dtype), low_cpu_mem_usage=True
    )
    model.config.use_cache = False
    if args.warm_start_adapter:
        model = PeftModel.from_pretrained(model, str(args.warm_start_adapter.resolve()),
                                          is_trainable=True, local_files_only=True)
    else:
        model = get_peft_model(model, LoraConfig(
            r=8, lora_alpha=16, lora_dropout=0.05, target_modules="all-linear", task_type="CAUSAL_LM"
        ))
    if args.encoding == "qwen-tools" and "logits_to_keep" not in inspect.signature(model.get_base_model().forward).parameters:
        parser.error("Qwen tool encoding requires a model supporting logits_to_keep.")
    if args.gradient_checkpointing:
        model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
        model.enable_input_require_grads()
    def collate(rows):
        width = max(len(row["input_ids"]) for row in rows)
        pads = {"input_ids": tokenizer.pad_token_id, "attention_mask": 0, "labels": -100}
        return {key: torch.tensor([row[key] + [pad] * (width - len(row[key])) for row in rows], dtype=torch.long)
                for key, pad in pads.items()}

    try:
        train_data = [encode_example(tokenizer, row, args.max_length, args.encoding) for row in train]
        eval_data = [encode_example(tokenizer, row, args.max_length, args.encoding) for row in evaluation]
    except (ValueError, TypeError, KeyError) as exc:
        parser.error(f"Cannot encode dataset: {exc}")
    # A fixed index list per epoch makes the next batch reproducible independently
    # of model dropout and of DataLoader's iterator seed.
    indices = list(range(len(train_data)))
    train_loader = DataLoader(train_data, batch_size=args.batch_size, sampler=indices, collate_fn=collate,
                              generator=torch.Generator().manual_seed(args.seed))
    eval_loader = DataLoader(eval_data, batch_size=args.batch_size, collate_fn=collate,
                             generator=torch.Generator().manual_seed(args.seed))
    optimizer = torch.optim.AdamW((p for p in model.parameters() if p.requires_grad), lr=args.learning_rate)
    model, optimizer, train_loader, eval_loader = accelerator.prepare(model, optimizer, train_loader, eval_loader)
    if len(train_loader) == 0:
        parser.error("The prepared training loader is empty.")
    register_adapter_hooks(accelerator)
    identity = {
        "base_sha256": directory_hash(base_path),
        "training_sha256": file_hash(args.train_file),
        "evaluation_sha256": file_hash(args.eval_file),
        "seed": args.seed, "batch_size": args.batch_size, "accumulation": args.accumulation,
        "max_length": args.max_length, "learning_rate": args.learning_rate,
        "mixed_precision": args.mixed_precision, "processes": accelerator.num_processes,
        "device_type": accelerator.device.type, "cpu_threads": args.cpu_threads,
        "base_dtype": args.base_dtype, "gradient_checkpointing": args.gradient_checkpointing,
        "versions": {name: version(name) for name in ("torch", "accelerate", "transformers", "peft")},
        "recipe": "agri-lora-v1",
    }
    # Preserve the exact v1 identity when neither new option is used.
    if args.encoding != "legacy":
        identity["encoding"] = args.encoding
    if warm_hash is not None:
        identity["warm_start_sha256"] = warm_hash
    resume_state = None
    if args.resume_from:
        resume_state = read_manifest(args.resume_from)
        if resume_state.get("identity") != identity:
            parser.error("Checkpoint does not match the model, data, environment or training settings.")
        if not (0 <= resume_state["step"] <= args.steps and
                resume_state["epoch"] >= 0 and 0 <= resume_state["next_batch"] < len(train_loader)):
            parser.error("Checkpoint position is invalid for this run.")

    def evaluate():
        model.eval()
        totals = torch.zeros(2, device=accelerator.device, dtype=torch.float64)
        with torch.no_grad():
            for batch in eval_loader:
                if args.encoding == "qwen-tools":
                    losses, labels = supervised_token_losses(model, batch, torch)
                else:
                    logits = model(input_ids=batch["input_ids"], attention_mask=batch["attention_mask"]).logits
                    labels = batch["labels"][:, 1:].contiguous()
                    losses = torch.nn.functional.cross_entropy(
                        logits[:, :-1].float().reshape(-1, logits.size(-1)), labels.reshape(-1),
                        ignore_index=-100, reduction="none"
                    ).reshape(labels.shape)
                per_example = torch.stack((losses.sum(dim=1), (labels != -100).sum(dim=1)), dim=1)
                totals += accelerator.gather_for_metrics(per_example).to(torch.float64).sum(dim=0)
        if totals[1].item() == 0:
            raise ValueError("Evaluation contains no answer tokens.")
        loss = (totals[0] / totals[1]).item()
        if not math.isfinite(loss):
            raise ValueError("Evaluation loss is not finite; no adapter will be exported.")
        return {"answer_token_loss": loss, "perplexity": math.exp(loss) if loss < 80 else None,
                "answer_tokens": int(totals[1].item())}

    started = time.monotonic()
    if accelerator.is_main_process:
        print(f"Training on {accelerator.device}; {len(train)} examples, {len(evaluation)} validation examples", flush=True)
    if resume_state is not None:
        # Accelerate checkpoints contain pickle-based optimizer and RNG state.
        # Load only checkpoints created and controlled by the operator.
        accelerator.load_state(str(args.resume_from))
        step = resume_state["step"]
        epoch = resume_state["epoch"]
        next_batch = resume_state["next_batch"]
        before = resume_state["before"]
    else:
        if accelerator.is_main_process:
            print("Evaluating initial model", flush=True)
        before = evaluate()
        if accelerator.is_main_process:
            print(f"Base validation loss: {before['answer_token_loss']:.4f}", flush=True)
        step, epoch, next_batch = 0, 0, 0

    def save_checkpoint():
        destination = checkpoint_dir / f"step-{step:06d}"
        state = {"identity": identity, "step": step, "epoch": epoch,
                 "next_batch": next_batch, "before": before}
        publish(accelerator, destination, lambda path: accelerator.save_state(str(path)),
                lambda path: write_manifest(path, state))
        if accelerator.is_main_process:
            print(f"Checkpoint saved: {destination}", flush=True)

    model.train()
    last_saved_step = step if resume_state is not None else -1
    while step < args.steps:
        generator = torch.Generator().manual_seed((args.seed + epoch) % (2**63))
        indices[:] = torch.randperm(len(train_data), generator=generator).tolist()
        for batch_index, batch in enumerate(train_loader):
            if batch_index < next_batch:
                continue
            with accelerator.accumulate(model):
                if args.encoding == "qwen-tools":
                    losses, labels = supervised_token_losses(model, batch, torch)
                    loss = losses.sum() / (labels != -100).sum()
                else:
                    loss = model(**batch).loss
                finite = accelerator.gather(torch.isfinite(loss).to(torch.int32).reshape(1)).all().item()
                if not finite:
                    raise ValueError("Training loss is not finite; no adapter will be exported.")
                accelerator.backward(loss)
                optimizer.step()
                optimizer.zero_grad()
            # Position points to the next local batch, including at epoch boundaries.
            if batch_index + 1 == len(train_loader):
                epoch += 1
                next_batch = 0
            else:
                next_batch = batch_index + 1
            if accelerator.sync_gradients and not accelerator.optimizer_step_was_skipped:
                step += 1
                if accelerator.is_main_process and step % 5 == 0:
                    print(f"Optimizer step {step}/{args.steps}; loss {loss.detach().float().item():.4f}", flush=True)
                if step % args.checkpoint_every == 0 or step == args.steps:
                    save_checkpoint()
                    last_saved_step = step
            if step >= args.steps:
                break
        # The next iterator uses the next epoch's permutation.
    if last_saved_step != step:
        save_checkpoint()
    if accelerator.is_main_process:
        print("Evaluating trained adapter", flush=True)
    after = evaluate()
    report = {
        "training_examples": len(train), "evaluation_examples": len(evaluation),
        "training_sha256": identity["training_sha256"],
        "evaluation_sha256": identity["evaluation_sha256"],
        "base_sha256": identity["base_sha256"], "warm_start_sha256": warm_hash,
        "encoding": args.encoding,
        "optimizer_steps": step, "seed": args.seed, "max_length": args.max_length,
        "learning_rate": args.learning_rate, "mixed_precision": args.mixed_precision,
        "base_dtype": args.base_dtype, "gradient_checkpointing": args.gradient_checkpointing,
        "processes": accelerator.num_processes, "before": before, "after": after,
        "elapsed_seconds": round(time.monotonic() - started, 2),
        "limitations": "Held-out token loss is not a factual accuracy or safety evaluation.",
    }

    def export(path):
        if accelerator.is_main_process:
            accelerator.unwrap_model(model).save_pretrained(path, safe_serialization=True, save_embedding_layers=False)
            tokenizer.save_pretrained(path)
            (path / "evaluation.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    publish(accelerator, args.output_dir, export)
    if accelerator.is_main_process:
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
