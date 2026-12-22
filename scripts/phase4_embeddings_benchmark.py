"""Offline synthetic retrieval benchmark. Never connects to a database or provider API."""

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

DOCUMENTS = [
    "Synthetic: a rice importer requests 20 tonnes of basmati rice.",
    "Synthetic: coffee beans must be roasted after delivery.",
    "Synthetic: the wheat shipment arrives at the port in June.",
    "Synthetic: refrigerated containers carry fresh mangoes.",
    "Synthetic: the invoice payment is due in thirty days.",
    "Synthetic: the maize supplier offers organic grain.",
    "Synthetic: the inspection certificate covers pesticide residues.",
    "Synthetic: cocoa beans are stored in a dry warehouse.",
]
QUERIES = [
    ("Who needs basmati rice?", 0),
    ("¿Cuándo llega el trigo al puerto?", 2),
    ("Quel produit voyage en conteneur réfrigéré ?", 3),
    ("Wann ist die Rechnung fällig?", 4),
    ("Wer verkauft biologischen Mais?", 5),
    ("Which certificate covers pesticide residues?", 6),
    ("¿Dónde se almacenan los granos de cacao?", 7),
    ("What happens to the coffee beans after delivery?", 1),
]


def main():
    from app.trade_ai.ask.native_embeddings import LocalSentenceEmbeddings, model_directory_digest

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model_dir", type=Path)
    parser.add_argument("--digest-only", action="store_true")
    parser.add_argument("--sha256", help="Trusted directory digest for inference")
    args = parser.parse_args()
    if args.digest_only:
        print(model_directory_digest(args.model_dir))
        return
    if not args.sha256:
        parser.error("--sha256 is required for inference")
    start = time.perf_counter()
    model = LocalSentenceEmbeddings(model_path=args.model_dir, artifact_sha256=args.sha256)
    load_seconds = time.perf_counter() - start
    start = time.perf_counter()
    docs = model.embed_texts(DOCUMENTS)
    document_seconds = time.perf_counter() - start
    ranks = []
    start = time.perf_counter()
    for query, relevant in QUERIES:
        vector = model.embed_texts([query])[0]
        scores = [sum(a * b for a, b in zip(vector, doc, strict=True)) for doc in docs]
        order = sorted(range(len(scores)), key=lambda i: (-scores[i], i))
        ranks.append(order.index(relevant) + 1)
    query_seconds = time.perf_counter() - start
    print(json.dumps({"dataset": "synthetic-phase4-v1", "fingerprint": model.fingerprint,
                      "queries": len(ranks), "recall_at_1": sum(r == 1 for r in ranks) / len(ranks),
                      "recall_at_3": sum(r <= 3 for r in ranks) / len(ranks),
                      "mrr": sum(1 / r for r in ranks) / len(ranks), "ranks": ranks,
                      "load_seconds": load_seconds, "document_seconds": document_seconds,
                      "query_seconds_total": query_seconds}, indent=2))


if __name__ == "__main__":
    main()
