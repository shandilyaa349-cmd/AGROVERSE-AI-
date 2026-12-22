"""Offline evaluator tests. Set AGRI_EVAL_SMOKE=1 for the tiny local PEFT test."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from .eval_metrics import (
    read_eval,
    score_output,
    strict_json,
    summarize,
    validate_schema,
)
from .evaluate import prompt_text, select_subset

SCHEMA = {"type": "object", "properties": {"name": {"type": "string"},
          "arguments": {"type": "object", "properties": {"quantity": {"type": "integer"}},
                        "required": ["quantity"], "additionalProperties": False}},
          "required": ["name", "arguments"], "additionalProperties": False}
ROW = {"question": "Synthetic: check 40 MT", "answer": "Declared 40 MT",
       "evidence": ["Supplier declared 40 MT"], "required_facts": ["40 MT"],
       "forbidden_claims": ["verified stock"], "output_schema": SCHEMA,
       "expected_tool": {"name": "check_stock", "arguments": {"quantity": 40}}}


class EvaluationTests(unittest.TestCase):
    def test_scores_and_denominators(self):
        good = score_output('{"name":"check_stock","arguments":{"quantity":40}}', ROW)
        self.assertTrue(good["schema_pass"])
        self.assertTrue(good["tool_call_pass"])
        self.assertEqual(good["evidence_supported_fact_recall"], 0)
        bad = score_output('verified stock', ROW)
        self.assertFalse(bad["schema_pass"])
        self.assertFalse(bad["tool_call_pass"])
        self.assertFalse(bad["forbidden_phrase_absence"])
        plain = score_output("Declared 40 MT", {"answer": "Declared 40 MT"})
        self.assertEqual(plain["reference_word_f1"], 1.0)
        self.assertEqual(plain["reference_number_recall"], 1.0)
        self.assertEqual(plain["reference_number_support"], 1.0)
        self.assertEqual(score_output("99 MT", ROW)["evidence_number_support"], 0)
        self.assertEqual(summarize([{"scores": good}, {"scores": plain}])["schema_pass"]["count"], 1)

    def test_tool_envelope_and_strict_schema(self):
        output = '{"tool_calls":[{"function":{"name":"check_stock","arguments":"{\\"quantity\\":40}"}}]}'
        self.assertTrue(score_output(output, ROW)["tool_call_pass"])
        for invalid in ('{"name":"x","name":"y"}', 'NaN', '1e999'):
            with self.assertRaises(ValueError):
                strict_json(invalid)
        self.assertFalse(score_output('{"name":"check_stock","arguments":{"quantity":true}}', ROW)["schema_pass"])
        with self.assertRaises(ValueError):
            validate_schema({"type": "string", "pattern": ".*"})

    def test_evidence_and_prompt(self):
        class Tokenizer:
            chat_template = None

            def encode(self, text, add_special_tokens):
                return text

        prompt = prompt_text(Tokenizer(), ROW)
        self.assertIn("Evidence:\nSupplier declared 40 MT", prompt)
        self.assertNotIn("check_stock", prompt)
        self.assertEqual(score_output("Declared 40 MT", ROW)["evidence_supported_fact_recall"], 1)
        unsupported = dict(ROW, required_facts=["verified stock"])
        self.assertIsNone(score_output("verified stock", unsupported)["evidence_supported_fact_recall"])

    def test_record_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "eval.jsonl"
            path.write_text(json.dumps(ROW) + "\n", encoding="utf-8")
            self.assertEqual(read_eval(path)[0], ROW)
            path.write_text(json.dumps(ROW) + "\n" + json.dumps(ROW) + "\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                read_eval(path)
            path.write_text('{"question":"x","answer":"y","required_facts":"bad"}', encoding="utf-8")
            with self.assertRaises(ValueError):
                read_eval(path)

    def test_bundled_examples(self):
        self.assertTrue(read_eval(Path(__file__).parent / "data/eval.jsonl"))

    def test_reproducible_balanced_subset(self):
        rows = [{"category": "a" if i < 8 else "b"} for i in range(10)]
        selected, strategy = select_subset(rows, 4, 42)
        self.assertEqual(strategy, "category_balanced")
        self.assertEqual([r["category"] for r in selected].count("b"), 2)
        self.assertEqual(selected, select_subset(rows, 4, 42)[0])
        self.assertEqual(len({r["source_index"] for r in selected}), 4)
        self.assertEqual(select_subset([{}, {}, {}], 2, 42)[1], "random")

    @unittest.skipUnless(os.environ.get("AGRI_EVAL_SMOKE") == "1", "optional local model smoke")
    def test_tiny_local_peft(self):
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
        import torch
        from peft import LoraConfig, get_peft_model
        from tokenizers import Tokenizer
        from tokenizers.models import WordLevel
        from tokenizers.pre_tokenizers import Whitespace
        from transformers import GPT2Config, GPT2LMHeadModel, PreTrainedTokenizerFast

        torch.manual_seed(42)
        with tempfile.TemporaryDirectory(prefix="agri-eval-smoke-") as directory:
            root = Path(directory)
            base, adapter, data, report = root / "base", root / "adapter", root / "eval.jsonl", root / "report.json"
            vocab = {"[UNK]": 0, "[EOS]": 1, "[PAD]": 2, "rice": 3, "trade": 4}
            backend = Tokenizer(WordLevel(vocab, unk_token="[UNK]"))
            backend.pre_tokenizer = Whitespace()
            tokenizer = PreTrainedTokenizerFast(tokenizer_object=backend, unk_token="[UNK]", eos_token="[EOS]", pad_token="[PAD]")
            tokenizer.save_pretrained(base)
            model = GPT2LMHeadModel(GPT2Config(vocab_size=len(vocab), n_positions=128, n_embd=16,
                                              n_layer=1, n_head=2, eos_token_id=1, pad_token_id=2))
            model.save_pretrained(base, safe_serialization=True)
            model = get_peft_model(model, LoraConfig(r=2, lora_alpha=4, target_modules=["c_attn"], task_type="CAUSAL_LM"))
            model.save_pretrained(adapter, safe_serialization=True)
            data.write_text(json.dumps({"question": "rice trade?", "answer": "rice"}) + "\n", encoding="utf-8")
            env = dict(os.environ, OMP_NUM_THREADS="1", MKL_NUM_THREADS="1")
            command = [sys.executable, "-m", "tools.agri_finetune.evaluate", "--base-model", str(base),
                       "--adapter", str(adapter), "--eval-file", str(data), "--device", "cpu",
                       "--base-dtype", "bfloat16", "--cpu-threads", "2",
                       "--max-new-tokens", "4", "--output", str(report)]
            completed = subprocess.run(command, env=env, capture_output=True, text=True)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertIn("Evaluated 1/1 examples", completed.stderr)
            result = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual(result["examples"], 1)
            self.assertEqual(result["base_dtype"], "bfloat16")
            self.assertEqual(result["cpu_threads"], 2)
            for name in ("baseline", "adapter"):
                item = result["results"][name][0]
                self.assertLessEqual(item["generated_tokens"], 4)
                self.assertGreater(item["latency_seconds"], 0)
            self.assertEqual(result["results"]["baseline"][0]["input_tokens"],
                             result["results"]["adapter"][0]["input_tokens"])
            comparison = root / "comparison.json"
            command[-1] = str(comparison)
            command.extend(["--baseline-adapter", str(adapter)])
            completed = subprocess.run(command, env=env, capture_output=True, text=True)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            result = json.loads(comparison.read_text(encoding="utf-8"))
            self.assertEqual(result["baseline_adapter"], str(adapter.resolve()))
            self.assertEqual(result["results"]["baseline"][0]["text"], result["results"]["adapter"][0]["text"])


if __name__ == "__main__":
    unittest.main()
