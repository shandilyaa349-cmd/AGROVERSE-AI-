"""Bounded offline Phase 3 fixtures. Run with --check to verify the release.

Only authored templates and synthetic parameters are used. No prior dataset,
evaluation output, model, or network resource is read. The test split is
template-separated, with automated authorship and review only. Reserve test
for final evaluation. Use validation for tuning and train for fitting.
"""

import argparse
import hashlib
import json
import random
import re
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from .dataset_v2 import TOOLS, validate_call
from .dataset_validate import check_private_text, normalized_question

ROOT = Path(__file__).resolve().parent / "data" / "phase3_v1"
SPLITS = ("train", "validation", "test")
PER_LANGUAGE = {"train": 10, "validation": 2, "test": 2}
LANGUAGES = ("en", "hi", "hinglish")
SKILLS = ("percent", "value", "missing", "conflict", "classification", "dated", "mass", "tool")
LIMITS = {"rows": 336, "per_skill_language": PER_LANGUAGE,
          "review": "automated_only", "heldout": "synthetic_template_separated"}

# Each tuple contains English, Hindi and Hinglish questions. Each split has
# its own wording and evidence frame. Facts are supplied only in the evidence.
QUESTIONS = {
    "percent": (
        ("What percent of the lot is reserved?", "खेप का कितना प्रतिशत आरक्षित है?", "Lot ka kitna percent reserved hai?"),
        ("Calculate the reserved share of the shipment in percent.", "शिपमेंट में आरक्षित हिस्से का प्रतिशत निकालें।", "Shipment mein reserved share percent mein nikalo."),
        ("Express the held quantity as a percentage of the full batch.", "पूरे बैच में रोकी गई मात्रा का प्रतिशत बताएं।", "Full batch mein hold quantity ka percentage batao.")),
    "value": (
        ("Calculate the goods value in USD before charges.", "शुल्क से पहले माल का मूल्य USD में निकालें।", "Charges se pehle goods value USD mein nikalo."),
        ("What is the line value in USD, excluding fees?", "फीस के बिना लाइन का मूल्य USD में कितना है?", "Fees ke bina line value USD mein kitni hai?"),
        ("Determine the merchandise amount in USD from the unit quote.", "प्रति इकाई दर से माल की राशि USD में निकालें।", "Unit quote se merchandise amount USD mein nikalo.")),
    "missing": (
        ("What is the total goods value in USD?", "माल का कुल मूल्य USD में कितना है?", "Total goods value USD mein kitni hai?"),
        ("Can the invoice value be calculated from this note?", "क्या इस नोट से चालान का मूल्य निकाला जा सकता है?", "Kya is note se invoice value nikal sakte hain?"),
        ("Give the batch value in USD if the record supports it.", "रिकॉर्ड में जानकारी हो तो बैच का मूल्य USD में बताएं।", "Record support kare to batch value USD mein batao.")),
    "conflict": (
        ("What is the confirmed lot weight?", "खेप का पुष्ट वजन कितना है?", "Lot ka confirmed weight kitna hai?"),
        ("Which dispatch weight is authoritative?", "कौन सा प्रेषण वजन प्रामाणिक है?", "Kaunsa dispatch weight authoritative hai?"),
        ("State the verified batch weight if the notes establish it.", "नोट से पुष्ट हो तो बैच का सत्यापित वजन बताएं।", "Notes se verify ho to batch weight batao.")),
    "classification": (
        ("Which HS code does the supplied classification note list?", "दिए गए वर्गीकरण नोट में कौन सा HS कोड है?", "Classification note mein kaunsa HS code hai?"),
        ("Report the recorded tariff code, citing its source.", "स्रोत के साथ दर्ज टैरिफ कोड बताएं।", "Source cite karke recorded tariff code batao."),
        ("Read the code from the batch classification record only.", "केवल बैच वर्गीकरण रिकॉर्ड से कोड बताएं।", "Sirf batch classification record se code batao.")),
    "dated": (
        ("What stock was reported, and is it confirmed current?", "कितना स्टॉक बताया गया और क्या वह अभी पुष्ट है?", "Kitna stock report hua aur kya abhi confirmed hai?"),
        ("Summarize the dated stock observation and its current status.", "दिनांकित स्टॉक अवलोकन और उसकी वर्तमान स्थिति बताएं।", "Dated stock observation aur current status batao."),
        ("Give the observed quantity and date without assuming live stock.", "मौजूदा स्टॉक का अनुमान लगाए बिना मात्रा और तारीख बताएं।", "Live stock assume kiye bina quantity aur date batao.")),
    "mass": (
        ("Convert the recorded weight to metric tonnes.", "दर्ज वजन को मीट्रिक टन में बदलें।", "Recorded weight metric tonnes mein convert karo."),
        ("Express the shipment mass in metric tonnes.", "शिपमेंट का वजन मीट्रिक टन में बताएं।", "Shipment mass metric tonnes mein batao."),
        ("How many metric tonnes does the batch weigh?", "बैच का वजन कितने मीट्रिक टन है?", "Batch ka weight kitne metric tonnes hai?")),
    "tool": (
        ("Retrieve the recorded quote for reference {ref}.", "संदर्भ {ref} का दर्ज कोटेशन प्राप्त करें।", "Reference {ref} ka recorded quote retrieve karo."),
        ("Look up the saved quote identified by {ref}.", "{ref} से पहचाना गया सहेजा कोटेशन खोजें।", "{ref} wala saved quote look up karo."),
        ("Request the quote record bearing reference {ref}.", "संदर्भ {ref} वाला कोटेशन रिकॉर्ड मंगाएं।", "Reference {ref} ka quote record request karo.")),
}

EVIDENCE = {
    "percent": ("{total} tonnes of {crop}, with {part} tonnes reserved.", "Shipment of {crop}: {part} tonnes reserved out of {total} tonnes.", "Batch ledger for {crop} lists {total} tonnes overall and {part} tonnes on hold."),
    "value": ("{crop}: {kg} kg quoted at USD {rate} per kg.", "Line quote for {crop} specifies USD {rate}/kg for {kg} kg.", "Merchandise entry lists {kg} kg of {crop} with a rate of USD {rate} per kg."),
    "missing": ("{crop} lot weighs {total} tonnes. Unit price is absent.", "Invoice note gives {total} tonnes of {crop} but omits the unit rate.", "Batch ledger records {total} tonnes of {crop}. No price or total is supplied."),
    "conflict": ("Two unverified {crop} notes list {part} and {total} tonnes for the same lot.", "Dispatch records disagree on {crop} weight: {total} versus {part} tonnes. Neither is approved.", "For one {crop} batch, unsigned slips show {part} and {total} tonnes. No authoritative record is available."),
    "classification": ("Synthetic classification note lists {crop} under HS {code}.", "Synthetic tariff worksheet records HS {code} for {crop}.", "Batch classification ledger assigns {crop} the illustrative code {code}."),
    "dated": ("Stock note reports {total} tonnes of {crop} on {date}. No later confirmation.", "On {date}, a {crop} observation recorded {total} tonnes. Current stock is unverified.", "Dated ledger: {crop}, {total} tonnes as of {date}. No live stock check is recorded."),
    "mass": ("The {crop} lot weighs {kg} kg.", "Shipment ledger records {kg} kg of {crop}.", "Batch mass for {crop} is recorded as {kg} kg."),
}

CROPS = ("rice", "wheat", "maize", "lentils", "sesame", "turmeric")
CODES = dict(zip(CROPS, ("100630", "100199", "100590", "071340", "120740", "091030")))
FIELDS = {"id", "family", "skill", "language", "synthetic", "review_status", "scenario",
          "question", "answer", "evidence", "source_labels", "tools", "tool_call", "required_facts"}


def number(value):
    return format(Decimal(value).normalize(), "f")


def parameters(skill, split, index):
    rng = random.Random(f"phase3-v1/{skill}/{split}/{index}")
    total = rng.randint(40, 980)
    # All quantities are synthetic. Separate ranges also reduce accidental overlap.
    total += SPLITS.index(split) * 1000
    part = rng.randint(1, total - 1)
    # Classification uses disjoint crop/code pairs in each split.
    offset = SPLITS.index(split) * 2
    crop = rng.choice(CROPS[offset:offset + 2] if skill == "classification" else CROPS)
    p = {"crop": crop, "total": total, "part": part,
         "kg": total * 100 + rng.randint(1, 99), "rate": f"{rng.randint(1, 9)}.{rng.randint(10, 99)}",
         "code": CODES[crop],
         "date": f"2025-{SPLITS.index(split) + 1:02d}-{rng.randint(1, 28):02d}",
         "ref": "Q-" + chr(65 + SPLITS.index(split)) + chr(65 + index // 26) + chr(65 + index % 26)}
    return p


def render(skill, split, language, index, p):
    s, lang = SPLITS.index(split), LANGUAGES.index(language)
    q = QUESTIONS[skill][s][lang].format(**p)
    evidence = [] if skill == "tool" else ["[S1] Synthetic fixture: " + EVIDENCE[skill][s].format(**p)]
    if skill != "tool":
        q = ("Batch {ref}. ", "बैच {ref}। ", "Batch {ref}. ")[lang].format(**p) + q
        evidence[0] += f" Batch reference: {p['ref']}."
    tools, call, facts = [], None, []
    if skill == "tool":
        tools = TOOLS
        call = {"name": "get_quote", "arguments": {"quote_id": p["ref"]}}
        answer = json.dumps(call, ensure_ascii=False, sort_keys=True)
    elif skill in ("percent", "value", "mass"):
        if skill == "percent":
            value = (Decimal(p["part"]) * 100 / Decimal(p["total"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            unit = "percent"
            q += (" Round to two decimal places.", "दो दशमलव तक बताएं।", "Two decimal places tak batao.")[lang]
        elif skill == "value":
            value, unit = Decimal(p["kg"]) * Decimal(p["rate"]), "USD"
        else:
            value, unit = Decimal(p["kg"]) / 1000, "tonnes"
        result = format(value, ".2f") if skill == "percent" else number(value)
        answer = f"Result: {result} {unit}. [S1]"
        facts = [f"{result} {unit}", "[S1]"]
    elif skill in ("missing", "conflict"):
        answer = "Result: unavailable. [S1]"
        facts = ["unavailable", "[S1]"]
    elif skill == "classification":
        answer = ("The note lists HS {code}. [S1]", "नोट में HS {code} दर्ज है। [S1]", "Note mein HS {code} listed hai. [S1]")[lang].format(**p)
        facts = [p["code"], "[S1]"]
    else:
        answer = ("The note reports {total} tonnes on {date}. Current stock is unconfirmed. [S1]",
                  "नोट में {date} को {total} टन दर्ज हैं। वर्तमान स्टॉक अपुष्ट है। [S1]",
                  "Note mein {date} ko {total} tonnes reported hain. Current stock unconfirmed hai. [S1]")[lang].format(**p)
        facts = [str(p["total"]), p["date"], "[S1]"]
    return {"id": f"p3-{split}-{skill}-{language}-{index:02d}", "family": f"{skill}/{split}",
            "skill": skill, "language": language, "synthetic": True, "review_status": "automated_only",
            "scenario": p, "question": q, "answer": answer, "evidence": evidence,
            "source_labels": ["S1"] if evidence else ["TOOL-SPEC"], "tools": tools,
            "tool_call": call, "required_facts": facts}


def build():
    result = {}
    for split in SPLITS:
        rows = [render(skill, split, lang, i, parameters(skill, split, j * PER_LANGUAGE[split] + i))
                for skill in SKILLS for j, lang in enumerate(LANGUAGES) for i in range(PER_LANGUAGE[split])]
        random.Random(f"phase3-v1-order/{split}").shuffle(rows)
        result[split] = rows
    return result


def encoded(rows):
    return "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows).encode("utf-8")


def validate(splits):
    """Check the bounded contract, rendered targets and split isolation."""
    if set(splits) != set(SPLITS):
        raise ValueError("Unexpected splits")
    ids, prompts, evidence_owners, families, scenarios = set(), set(), {}, {}, {}
    counts = {}
    for split in SPLITS:
        rows = splits[split]
        distribution = Counter()
        for row in rows:
            if not isinstance(row, dict) or set(row) != FIELDS:
                raise ValueError("Invalid fields")
            skill, lang = row["skill"], row["language"]
            if skill not in SKILLS or lang not in LANGUAGES:
                raise ValueError("Invalid skill or language")
            if row["synthetic"] is not True or row["review_status"] != "automated_only":
                raise ValueError("Invalid labeling")
            if row["id"] in ids or families.setdefault(row["family"], split) != split:
                raise ValueError("Duplicate ID or family crosses splits")
            ids.add(row["id"])
            prompt = normalized_question(row["question"] + "\n" + "\n".join(row["evidence"]))
            if prompt in prompts:
                raise ValueError("Duplicate prompt")
            prompts.add(prompt)
            for evidence in row["evidence"]:
                key = normalized_question(evidence)
                if evidence_owners.setdefault(key, split) != split:
                    raise ValueError("Evidence crosses splits")
            # Compare the task-relevant values without the batch reference.
            p = row["scenario"]
            relevant = {"percent": ("total", "part"), "value": ("kg", "rate"),
                        "missing": ("total",), "conflict": ("total", "part"),
                        "classification": ("crop", "code"), "dated": ("total", "date"),
                        "mass": ("kg",), "tool": ("ref",)}[skill]
            signature = (skill, *(p[k] for k in relevant))
            if scenarios.setdefault(signature, split) != split:
                raise ValueError("Scenario values cross splits")
            for value in (row["question"], row["answer"], *row["evidence"], *p.values()):
                screened = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", "", str(value))
                # A canonical decimal result can resemble a phone number.
                screened = re.sub(r"^Result: \d+(?:\.\d+)?(?= (?:USD|percent|tonnes)\. \[S1\]$)",
                                  "Result: value", screened)
                check_private_text(screened)
            if row["tool_call"] is not None:
                validate_call(row["tool_call"], row["tools"])
            distribution[skill, lang] += 1
        expected = Counter({(skill, lang): PER_LANGUAGE[split] for skill in SKILLS for lang in LANGUAGES})
        if distribution != expected:
            raise ValueError(f"Invalid {split} distribution")
        counts[split] = {"total": len(rows), "languages": dict(sorted(Counter(r["language"] for r in rows).items())),
                         "skills": dict(sorted(Counter(r["skill"] for r in rows).items()))}
    if sum(c["total"] for c in counts.values()) > LIMITS["rows"]:
        raise ValueError("Row limit exceeded")
    # Exact reconstruction also checks answer arithmetic, citations, tool targets,
    # scenario bounds, template ownership and all free text against authored data.
    if splits != build():
        raise ValueError("Release differs from deterministic authored fixtures")
    return counts


def manifest(splits):
    return {"version": 1, "limits": LIMITS, "counts": validate(splits),
            "sha256": {f"{split}.jsonl": hashlib.sha256(encoded(splits[split])).hexdigest() for split in SPLITS}}


def check(root=ROOT):
    splits = {}
    for split in SPLITS:
        data = (root / f"{split}.jsonl").read_bytes()
        splits[split] = [json.loads(line) for line in data.decode("utf-8").splitlines()]
        if data != encoded(splits[split]):
            raise ValueError("Noncanonical JSONL")
    expected = manifest(splits)
    if json.loads((root / "manifest.json").read_text(encoding="utf-8")) != expected:
        raise ValueError("Manifest mismatch")
    return expected["counts"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify the checked-in release")
    args = parser.parse_args()
    if args.check:
        counts = check()
    else:
        splits = build()
        meta = manifest(splits)
        ROOT.mkdir(parents=True, exist_ok=True)
        files = {f"{split}.jsonl": encoded(splits[split]) for split in SPLITS}
        files["manifest.json"] = (json.dumps(meta, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
        if any((ROOT / name).exists() for name in files):
            raise SystemExit("Release files already exist; use --check to verify")
        for name, data in files.items():
            with (ROOT / name).open("xb") as handle:
                handle.write(data)
        counts = meta["counts"]
    print(json.dumps(counts, indent=2))


if __name__ == "__main__":
    main()
