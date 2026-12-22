"""Download the pinned public model into a new local directory on explicit invocation."""

import argparse
import hashlib
import shutil
from pathlib import Path

from huggingface_hub import hf_hub_download

MODEL = "sentence-transformers/paraphrase-multilingual-mpnet-base-v2"
REVISION = "4328cf26390c98c5e3c738b4460a05b95f4911f5"
WEIGHTS_SHA256 = "b5722100700c48b74c9c199c5f39ff9493c94d1497f719e791d4bc3861d7714a"
FILES = (
    "1_Pooling/config.json", "config.json", "config_sentence_transformers.json", "model.safetensors",
    "modules.json", "sentence_bert_config.json", "sentencepiece.bpe.model", "special_tokens_map.json",
    "tokenizer.json", "tokenizer_config.json",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--cache-dir", required=True, type=Path)
    args = parser.parse_args()
    if args.destination.exists():
        parser.error("destination must not already exist")
    args.destination.mkdir(parents=True)
    for name in FILES:
        source = hf_hub_download(MODEL, name, revision=REVISION, cache_dir=str(args.cache_dir), token=False)
        target = args.destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        if name == "model.safetensors":
            with target.open("rb") as handle:
                if hashlib.file_digest(handle, "sha256").hexdigest() != WEIGHTS_SHA256:
                    raise ValueError("Downloaded model weights do not match the pinned SHA-256")
    print(f"Prepared {MODEL} at revision {REVISION}")


if __name__ == "__main__":
    main()
