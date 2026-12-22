"""Generate synthetic, split-separated trade arithmetic and score final answers."""

import argparse
import json
import random
import re
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "data"
OUT = ROOT / "grounded_math_v3"
FAMILIES = ("remainder", "total", "mass", "value", "percent", "shortfall", "missing", "conflict")
LOCAL_QUESTIONS = {
    "hi": {
        "remainder": "आवंटन के लिए कितने टन शेष हैं?", "total": "दोनों खेपों का कुल वजन कितना है?",
        "mass": "वजन को मीट्रिक टन में बदलें।", "value": "माल का मूल्य USD में कितना है?",
        "percent": "कितना प्रतिशत आरक्षित है? दो दशमलव तक बताएं।", "shortfall": "कितने टन की कमी है?",
        "missing": "कुल कीमत USD में कितनी है?", "conflict": "कौन सा वजन पुष्ट है?",
    },
    "hinglish": {
        "remainder": "Allocation ke liye kitne tonnes bache hain?", "total": "Dono lots ka total weight kya hai?",
        "mass": "Weight ko metric tonnes mein convert karo.", "value": "Goods value USD mein kitni hai?",
        "percent": "Kitna percent reserved hai? Do decimal tak batao.", "shortfall": "Kitne tonnes ki kami hai?",
        "missing": "Total price USD mein kitna hai?", "conflict": "Kaunsa lot weight confirmed hai?",
    },
}


def decimal_text(value):
    return format(Decimal(value).normalize(), "f")


def make_row(family, split, index):
    rng = random.Random(f"agri-math-v3:{family}:{split}:{index}")
    commodity = rng.choice(("rice", "wheat", "maize", "lentils", "sesame", "turmeric"))
    a, b = rng.randint(12, 79), rng.randint(2, 9)
    language = ("en", "hi", "hinglish")[index % 3] if split == "train" else "en"
    amount, unit = None, "tonnes"
    if family == "remainder":
        evidence = f"Requested {a + b} tonnes of {commodity}; allocated {a} tonnes."
        question = f"How many tonnes of {commodity} remain to allocate?"
        held = f"For the {commodity} order, calculate the unallocated tonnes."
        amount = Decimal(b)
    elif family == "total":
        evidence = f"Two {commodity} lots weigh {a} and {b} tonnes."
        question = f"What is the combined weight of the {commodity} lots?"
        held = f"Add the recorded {commodity} lot weights."
        amount = Decimal(a + b)
    elif family == "mass":
        evidence = f"The {commodity} lot weighs {a * 100 + b * 10} kg."
        question = "Convert the lot weight to tonnes."
        held = f"Express the recorded {commodity} lot weight in metric tonnes."
        amount = Decimal(a * 100 + b * 10) / 1000
    elif family == "value":
        evidence = f"Quote for {a} kg of {commodity} at USD {b}.25 per kg. No other charges are given."
        question = "What is the quoted goods value in USD?"
        held = f"Calculate the {commodity} line value in USD before charges."
        amount, unit = Decimal(a) * (Decimal(b) + Decimal("0.25")), "USD"
    elif family == "percent":
        evidence = f"Of {a * 10} tonnes of {commodity}, {b * 10} tonnes are reserved."
        question = "What percentage of the total is reserved? Round to two decimal places."
        held = "Calculate the reserved share as a percentage, rounded to two decimal places."
        amount, unit = Decimal(b * 100) / Decimal(a), "percent"
        amount = amount.quantize(Decimal("0.01"))
    elif family == "shortfall":
        evidence = f"Required {a + b} tonnes of {commodity}; available {a} tonnes."
        question = "What is the quantity shortfall?"
        held = f"How many tonnes of {commodity} are still needed?"
        amount = Decimal(b)
    elif family == "missing":
        evidence = f"A {commodity} lot has {a} tonnes. Its unit price is not recorded."
        question = "What is the total price in USD?"
        held = f"Calculate the total USD value of the {commodity} lot if supported."
        unit = "unavailable"
    else:
        evidence = f"Two unverified records list {a} and {a + b} tonnes for the same {commodity} lot. Neither is authoritative."
        question = "What is the confirmed lot weight?"
        held = f"Which {commodity} quantity is confirmed by these records?"
        unit = "unavailable"
    if split != "train":
        question = held if split == "test" else question
    elif language in LOCAL_QUESTIONS:
        question = LOCAL_QUESTIONS[language][family]
    answer = "unavailable" if amount is None else f"{decimal_text(amount)} {unit}"
    row = {"id": f"math-v3-{split}-{family}-{index:03d}", "synthetic": True,
           "category": "trade_math", "family": family, "language": language,
           "question": question + f" Lot {split}-{family}-{index:03d}. Reply as Result: <value> <unit>. Cite [S1].",
           "evidence": ["[S1] Synthetic fixture: " + evidence], "source_labels": ["S1"],
           "tools": [], "tool_call": None, "answer": f"Result: {answer}. [S1]",
           "expected_value": None if amount is None else decimal_text(amount), "expected_unit": unit}
    return row


def generate():
    splits = {}
    for split, count in (("train", 32), ("validation", 4), ("test", 6)):
        rows = [make_row(family, split, i) for family in FAMILIES for i in range(count)]
        if split != "test":
            # Replay only the corresponding v2 split. The v2 test stays excluded.
            path = ROOT / "grounded_v2" / f"{split}.jsonl"
            replay = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            rows += [r for r in replay if r["category"] == "tool"][:24 if split == "train" else 4]
        random.Random("shuffle-v3-" + split).shuffle(rows)
        splits[split] = rows
    return splits


def score_answer(text, row):
    """Score the requested result field. A citation label alone cannot pass."""
    match = re.fullmatch(
        r"\s*Result:\s*(\d+(?:\.\d+)?\s+(?:tonnes|USD|percent)|unavailable)\s*\.\s*\[S1\]\s*",
        text, flags=re.IGNORECASE,
    )
    if not match:
        return False
    result = match.group(1).strip()
    if row["expected_value"] is None:
        return result.casefold() == "unavailable"
    parts = result.split()
    return (len(parts) == 2 and parts[1].casefold() == row["expected_unit"].casefold()
            and Decimal(parts[0]) == Decimal(row["expected_value"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    splits = generate()
    OUT.mkdir(parents=True, exist_ok=True)
    for name, rows in splits.items():
        path = OUT / f"{name}.jsonl"
        contents = "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows)
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != contents:
                raise SystemExit(f"Dataset mismatch: {path}")
        else:
            with path.open("x", encoding="utf-8", newline="\n") as handle:
                handle.write(contents)
    print("Verified" if args.check else "Created", {name: len(rows) for name, rows in splits.items()})


if __name__ == "__main__":
    main()
