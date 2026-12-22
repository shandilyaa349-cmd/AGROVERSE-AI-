"""Checkpoint tests. Set AGRI_CHECKPOINT_SMOKE=1 for the offline model test."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from .checkpoint import (
    abort_publication,
    begin_publication,
    finish_publication,
    read_manifest,
    write_manifest,
)


class PublicationTests(unittest.TestCase):
    def test_no_overwrite_and_integrity(self):
        with tempfile.TemporaryDirectory() as temporary:
            destination = Path(temporary) / "step-000001"
            staging = begin_publication(destination)
            (staging / "weights").write_bytes(b"synthetic")
            write_manifest(staging, {"step": 1})
            finish_publication(staging, destination)
            self.assertEqual(read_manifest(destination), {"step": 1})
            with self.assertRaises(FileExistsError):
                begin_publication(destination)
            (destination / "weights").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                read_manifest(destination)

    def test_abort_releases_reservation(self):
        with tempfile.TemporaryDirectory() as temporary:
            destination = Path(temporary) / "checkpoint"
            staging = begin_publication(destination)
            with self.assertRaises(FileExistsError):
                begin_publication(destination)
            abort_publication(staging, destination)
            self.assertFalse(destination.exists())
            staging = begin_publication(destination)
            abort_publication(staging, destination)


@unittest.skipUnless(os.environ.get("AGRI_CHECKPOINT_SMOKE") == "1", "optional offline model test")
class ResumeSmokeTests(unittest.TestCase):
    def test_resume_matches_uninterrupted(self):
        import torch
        from safetensors.torch import load_file
        from tokenizers import Tokenizer
        from tokenizers.models import WordLevel
        from tokenizers.pre_tokenizers import Whitespace
        from transformers import GPT2Config, GPT2LMHeadModel, PreTrainedTokenizerFast

        torch.set_num_threads(1)
        torch.manual_seed(42)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            base = root / "base"
            vocab = {"[UNK]": 0, "[EOS]": 1, "[PAD]": 2, "rice": 3, "trade": 4}
            backend = Tokenizer(WordLevel(vocab, unk_token="[UNK]"))
            backend.pre_tokenizer = Whitespace()
            tokenizer = PreTrainedTokenizerFast(tokenizer_object=backend, unk_token="[UNK]",
                                                eos_token="[EOS]", pad_token="[PAD]")
            tokenizer.save_pretrained(base)
            model = GPT2LMHeadModel(GPT2Config(vocab_size=len(vocab), n_positions=64, n_embd=16,
                                              n_layer=1, n_head=2, eos_token_id=1, pad_token_id=2))
            model.save_pretrained(base, safe_serialization=True)
            for filename, count in (("train.jsonl", 5), ("eval.jsonl", 2)):
                (root / filename).write_text("".join(
                    json.dumps({"question": f"{filename} {i} rice", "answer": "rice trade"}) + "\n"
                    for i in range(count)
                ), encoding="utf-8")

            def run(output, steps, *extra):
                command = [sys.executable, "-m", "tools.agri_finetune.train", "--base-model", str(base),
                           "--train-file", str(root / "train.jsonl"), "--eval-file", str(root / "eval.jsonl"),
                           "--output-dir", str(root / output), "--cpu", "--cpu-threads", "1",
                           "--steps", str(steps), "--accumulation", "2", "--max-length", "32",
                           "--gradient-checkpointing",
                           "--base-dtype", os.environ.get("AGRI_TEST_BASE_DTYPE", "float32"),
                           "--checkpoint-every", "1", *map(str, extra)]
                result = subprocess.run(command, capture_output=True, text=True, env=dict(
                    os.environ, HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1"
                ))
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

            run("continuous", 4)
            run("interrupted", 2)
            checkpoint = root / "interrupted.checkpoints" / "step-000002"
            state = read_manifest(checkpoint)
            self.assertEqual((state["epoch"], state["next_batch"]), (0, 4))
            run("resumed", 4, "--resume-from", checkpoint)
            # Clone mmap-backed tensors so Windows can remove the temporary files.
            expected = {key: value.clone() for key, value in
                        load_file(str(root / "continuous" / "adapter_model.safetensors")).items()}
            actual = {key: value.clone() for key, value in
                      load_file(str(root / "resumed" / "adapter_model.safetensors")).items()}
            self.assertEqual(expected.keys(), actual.keys())
            for key in expected:
                torch.testing.assert_close(expected[key], actual[key], rtol=0, atol=0)


if __name__ == "__main__":
    unittest.main()
