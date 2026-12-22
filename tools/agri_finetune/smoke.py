"""Run a tiny random local model through the training pipeline without downloads."""
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def main():
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    import torch
    from tokenizers import Tokenizer
    from tokenizers.models import WordLevel
    from tokenizers.pre_tokenizers import Whitespace
    from transformers import GPT2Config, GPT2LMHeadModel, PreTrainedTokenizerFast

    torch.manual_seed(42)

    with tempfile.TemporaryDirectory(prefix="agri-smoke-") as directory:
        root = Path(directory)
        model_dir, output = root / "base", root / "adapter"
        vocab = {"[UNK]": 0, "[EOS]": 1, "[PAD]": 2, "[BOS]": 3, "rice": 4, "trade": 5}
        backend = Tokenizer(WordLevel(vocab, unk_token="[UNK]"))
        backend.pre_tokenizer = Whitespace()
        tokenizer = PreTrainedTokenizerFast(tokenizer_object=backend, unk_token="[UNK]",
                                            eos_token="[EOS]", pad_token="[PAD]", bos_token="[BOS]")
        tokenizer.save_pretrained(model_dir)
        model = GPT2LMHeadModel(GPT2Config(vocab_size=len(vocab), n_positions=128, n_embd=32,
                                          n_layer=2, n_head=2, eos_token_id=1, pad_token_id=2))
        model.save_pretrained(model_dir, safe_serialization=True)
        env = dict(os.environ, OMP_NUM_THREADS="1", MKL_NUM_THREADS="1")
        subprocess.run([
            sys.executable, "-m", "tools.agri_finetune.train", "--base-model", str(model_dir),
            "--output-dir", str(output), "--cpu", "--steps", "2", "--accumulation", "1",
            "--max-length", "64",
        ], check=True, env=env)
        report = json.loads((output / "evaluation.json").read_text(encoding="utf-8"))
        assert (output / "adapter_model.safetensors").is_file()
        assert report["optimizer_steps"] == 2
        assert math.isfinite(report["before"]["answer_token_loss"])
        assert math.isfinite(report["after"]["answer_token_loss"])
        print("PASS: offline CPU LoRA smoke test")


if __name__ == "__main__":
    main()
