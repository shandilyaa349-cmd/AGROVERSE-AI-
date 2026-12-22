"""Regenerate the authored synthetic trade QA prototype using only the standard library."""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "prototype_v1"

# Each commodity has English, Hindi and Romanized Hindi names.
COMMODITIES = [
    ("rice", "चावल", "chawal"), ("wheat", "गेहूँ", "gehun"),
    ("maize", "मक्का", "makka"), ("millet", "बाजरा", "bajra"),
    ("sorghum", "ज्वार", "jowar"), ("barley", "जौ", "jau"),
    ("chickpeas", "चना", "chana"), ("lentils", "मसूर", "masoor"),
    ("mung beans", "मूंग", "moong"), ("pigeon peas", "अरहर", "arhar"),
    ("soybeans", "सोयाबीन", "soyabean"), ("sesame", "तिल", "til"),
    ("mustard seed", "सरसों", "sarson"), ("groundnuts", "मूंगफली", "moongfali"),
    ("cotton", "कपास", "kapas"), ("sugar", "चीनी", "cheeni"),
    ("tea", "चाय", "chai"), ("coffee", "कॉफी", "coffee"),
    ("turmeric", "हल्दी", "haldi"), ("ginger", "अदरक", "adrak"),
]

# Family, provenance category, then (question, answer) in English, Hindi, Hinglish.
# Text is original, deliberately generic guidance for hypothetical situations.
FAMILIES = [
    ("stock", "evidence", (
        ("Is a listed stock of {c} confirmed without a date?", "No. Request dated availability from the supplier before relying on the listing."),
        ("बिना तारीख के {c} का स्टॉक पक्का है?", "नहीं। भरोसा करने से पहले आपूर्तिकर्ता से तारीख सहित उपलब्धता माँगें।"),
        ("Bina date ke {c} ka stock confirmed hai?", "Nahin. Supplier se dated availability maangein."))),
    ("buyer", "evidence", (
        ("Does a company profile prove an active {c} order?", "A profile suggests a potential buyer. Verify a current, attributable purchase request."),
        ("क्या कंपनी की प्रोफाइल से {c} का सक्रिय ऑर्डर साबित होता है?", "प्रोफाइल संभावित खरीदार का संकेत देती है। वर्तमान खरीद अनुरोध की पुष्टि करें।"),
        ("Company profile se {c} ka active order prove hota hai?", "Profile se potential buyer ka pata chalta hai. Current purchase request verify karein."))),
    ("quote", "pricing", (
        ("What is missing from a {c} quote with only a price?", "Ask for currency, unit, quantity, grade, delivery terms and quote validity."),
        ("सिर्फ कीमत वाले {c} के कोट में क्या कमी है?", "मुद्रा, इकाई, मात्रा, ग्रेड, डिलीवरी शर्तें और कोट की वैधता पूछें।"),
        ("Sirf price wale {c} quote mein kya missing hai?", "Currency, unit, quantity, grade, delivery terms aur validity poochhein."))),
    ("unit", "pricing", (
        ("Can I compare two {c} prices quoted per kg and per tonne?", "Convert both to the same weight unit and check currency, grade and delivery terms."),
        ("प्रति किलो और प्रति टन {c} की कीमतों की तुलना कैसे करें?", "दोनों को एक ही वजन इकाई में बदलें और मुद्रा, ग्रेड तथा डिलीवरी शर्तें जाँचें।"),
        ("{c} ke per kg aur per tonne prices kaise compare karein?", "Weight unit same karein aur currency, grade aur delivery terms check karein."))),
    ("currency", "pricing", (
        ("How should I compare {c} quotes in INR and USD?", "Use a dated, verified exchange rate and align units and delivery terms. Record the rate used."),
        ("INR और USD में {c} के कोट कैसे मिलाएँ?", "तारीख सहित सत्यापित विनिमय दर लें और इकाइयाँ व डिलीवरी शर्तें समान करें। दर दर्ज करें।"),
        ("INR aur USD mein {c} quotes kaise compare karein?", "Dated verified exchange rate use karein. Units aur delivery terms same rakhein."))),
    ("minimum", "terms", (
        ("What if the {c} order is below the supplier minimum?", "Ask whether the supplier accepts a smaller lot or a trial order. Confirm any revised terms in writing."),
        ("यदि {c} का ऑर्डर न्यूनतम मात्रा से कम हो तो क्या करें?", "छोटी खेप या परीक्षण ऑर्डर की अनुमति पूछें। बदली शर्तें लिखित में लें।"),
        ("{c} order supplier minimum se kam ho to?", "Smaller lot ya trial order allowed hai ya nahin poochhein. Revised terms likhit mein lein."))),
    ("grade", "terms", (
        ("Are two {c} offers comparable if their grades differ?", "Compare the written specifications first. Request equivalent grades or note the differences explicitly."),
        ("अलग ग्रेड वाले {c} के दो प्रस्ताव कैसे मिलाएँ?", "पहले लिखित विनिर्देश देखें। समान ग्रेड माँगें या अंतर स्पष्ट लिखें।"),
        ("Alag grade ke {c} offers comparable hain?", "Pehle written specifications dekhein. Equivalent grade maangein ya differences note karein."))),
    ("delivery", "terms", (
        ("What delivery details should a {c} offer specify?", "Confirm the named place, agreed delivery rule, version if applicable, and responsibility for freight and insurance."),
        ("{c} के प्रस्ताव में डिलीवरी की कौन सी जानकारी चाहिए?", "स्थान, सहमत डिलीवरी नियम, लागू संस्करण और भाड़े व बीमा की जिम्मेदारी स्पष्ट करें।"),
        ("{c} offer mein delivery details kya honi chahiye?", "Named place, agreed delivery rule, applicable version aur freight aur insurance ki responsibility confirm karein."))),
    ("expiry", "terms", (
        ("Can an expired {c} quote still be treated as firm?", "Request a renewed quote. Price and availability may have changed after expiry."),
        ("क्या {c} का समय सीमा पार कोट अभी भी पक्का है?", "नया कोट माँगें। समय सीमा के बाद कीमत और उपलब्धता बदल सकती हैं।"),
        ("Expired {c} quote ko firm maan sakte hain?", "Renewed quote maangein. Price aur availability badal sakti hai."))),
    ("origin", "documents", (
        ("How can I check the stated origin of {c}?", "Request relevant origin documentation and check it against the shipment details with the issuing authority where possible."),
        ("{c} की बताई गई उत्पत्ति कैसे जाँचें?", "उत्पत्ति के संबंधित दस्तावेज माँगें और जहाँ संभव हो जारीकर्ता से खेप के विवरण का मिलान करें।"),
        ("{c} ka stated origin kaise check karein?", "Relevant origin documents maangein aur mumkin ho to issuer se shipment details match karein."))),
    ("classification", "documents", (
        ("Is a broad HS heading enough for a {c} shipment?", "Confirm the specific product description and destination tariff classification with a qualified customs adviser."),
        ("क्या {c} की खेप के लिए व्यापक HS शीर्षक पर्याप्त है?", "उत्पाद का सटीक विवरण और गंतव्य का टैरिफ वर्गीकरण योग्य सीमा शुल्क सलाहकार से जाँचें।"),
        ("{c} shipment ke liye broad HS heading enough hai?", "Specific product description aur destination tariff classification customs adviser se verify karein."))),
    ("packing", "documents", (
        ("What should a {c} packing list clarify?", "Check package count, net and gross weight, marks and references against the commercial documents."),
        ("{c} की पैकिंग सूची में क्या जाँचें?", "पैकेज संख्या, शुद्ध व सकल वजन और पहचान का वाणिज्यिक दस्तावेजों से मिलान करें।"),
        ("{c} packing list mein kya check karein?", "Package count, net aur gross weight aur marks ko commercial documents se match karein."))),
    ("invoice", "documents", (
        ("What if the {c} invoice and order quantities differ?", "Reconcile the quantities and units with the seller before accepting the invoice."),
        ("यदि {c} के बिल और ऑर्डर की मात्रा अलग हो तो?", "बिल स्वीकार करने से पहले विक्रेता से मात्रा और इकाइयों का मिलान करें।"),
        ("{c} invoice aur order quantity different ho to?", "Invoice accept karne se pehle seller se quantities aur units reconcile karein."))),
    ("certification", "documents", (
        ("Does a claimed {c} certificate establish compliance?", "Check the certificate scope, issuer, validity and link to the lot. Confirm destination requirements separately."),
        ("क्या {c} का प्रमाणपत्र होने का दावा अनुपालन साबित करता है?", "प्रमाणपत्र का दायरा, जारीकर्ता, वैधता और लॉट से संबंध जाँचें। गंतव्य की आवश्यकताएँ भी जाँचें।"),
        ("{c} certificate ka claim compliance prove karta hai?", "Scope, issuer, validity aur lot link check karein. Destination requirements bhi verify karein."))),
    ("restrictions", "policy", (
        ("How do I check export restrictions for {c}?", "Consult current official notices for the origin, destination and product classification. Seek qualified advice before shipment."),
        ("{c} पर निर्यात प्रतिबंध कैसे जाँचें?", "मूल देश, गंतव्य और उत्पाद वर्गीकरण के लिए वर्तमान आधिकारिक सूचनाएँ देखें। खेप से पहले योग्य सलाह लें।"),
        ("{c} export restrictions kaise check karein?", "Origin, destination aur classification ke current official notices dekhein. Shipment se pehle qualified advice lein."))),
    ("import", "policy", (
        ("Can I assume the same import rules for every {c} destination?", "Check the destination authority's current requirements for the product and origin before committing."),
        ("क्या हर गंतव्य पर {c} के आयात नियम समान मानें?", "प्रतिबद्धता से पहले उत्पाद और मूल देश के लिए गंतव्य प्राधिकरण की वर्तमान आवश्यकताएँ जाँचें।"),
        ("Har destination par {c} import rules same maan sakte hain?", "Commit karne se pehle destination authority ki current requirements check karein."))),
    ("payment", "terms", (
        ("What should be clarified about payment for a {c} order?", "Confirm currency, payment schedule, agreed method and document conditions in the contract. Seek qualified advice for unfamiliar terms."),
        ("{c} के ऑर्डर में भुगतान की क्या बातें स्पष्ट करें?", "अनुबंध में मुद्रा, भुगतान समय, तरीका और दस्तावेज की शर्तें तय करें। अपरिचित शर्तों पर योग्य सलाह लें।"),
        ("{c} order ke payment mein kya clarify karein?", "Currency, schedule, method aur document conditions contract mein confirm karein. Unfamiliar terms par advice lein."))),
    ("freshness", "evidence", (
        ("Is an old {c} price observation a current quote?", "No. State the observation date and request a fresh quote for the intended terms."),
        ("क्या {c} की पुरानी कीमत वर्तमान कोट है?", "नहीं। अवलोकन की तारीख बताएँ और अपेक्षित शर्तों पर नया कोट माँगें।"),
        ("Purana {c} price current quote hai?", "Nahin. Observation date batayein aur intended terms par fresh quote maangein."))),
    ("range", "pricing", (
        ("Why might two {c} market prices differ?", "Check dates, markets, grade, units and whether prices are reported or estimated before comparing."),
        ("{c} की दो बाजार कीमतें अलग क्यों हो सकती हैं?", "तुलना से पहले तारीख, बाजार, ग्रेड, इकाई और कीमत रिपोर्ट की गई है या अनुमानित, जाँचें।"),
        ("Do {c} market prices alag kyun ho sakte hain?", "Dates, markets, grade, units aur reported ya estimated status check karein."))),
    ("missing", "evidence", (
        ("What should I report when a {c} price is missing?", "Mark the price as unavailable. Ask for a dated quote or an authorized observation without inventing a value."),
        ("{c} की कीमत न मिले तो क्या बताएँ?", "कीमत अनुपलब्ध लिखें। कोई मूल्य गढ़े बिना तारीख सहित कोट या अधिकृत अवलोकन माँगें।"),
        ("{c} price missing ho to kya report karein?", "Unavailable mark karein. Value invent kiye bina dated quote ya authorized observation maangein."))),
    ("rfq", "evidence", (
        ("What should a {c} request for quotation include?", "Specify product, grade, quantity, destination, delivery window and requested quote validity."),
        ("{c} के कोट अनुरोध में क्या लिखें?", "उत्पाद, ग्रेड, मात्रा, गंतव्य, डिलीवरी अवधि और कोट की अपेक्षित वैधता लिखें।"),
        ("{c} RFQ mein kya include karein?", "Product, grade, quantity, destination, delivery window aur quote validity specify karein."))),
    ("holdout_weight", "quality", (
        ("How should a {c} weight discrepancy be handled?", "Compare net and gross weights and the agreed tolerance. Request the relevant weighing records before resolving the difference."),
        ("{c} के वजन में अंतर कैसे सुलझाएँ?", "शुद्ध व सकल वजन और सहमत सीमा देखें। अंतर सुलझाने से पहले संबंधित तौल रिकॉर्ड माँगें।"),
        ("{c} weight discrepancy kaise handle karein?", "Net aur gross weight aur agreed tolerance compare karein. Weighing records maangein."))),
    ("holdout_claim", "quality", (
        ("What evidence supports a disputed {c} quality claim?", "Preserve the agreed specification, lot references and independent inspection reports. Follow the contract's claims process."),
        ("{c} की गुणवत्ता पर विवाद में कौन से प्रमाण चाहिए?", "सहमत विनिर्देश, लॉट संदर्भ और स्वतंत्र निरीक्षण रिपोर्ट सुरक्षित रखें। अनुबंध की दावा प्रक्रिया अपनाएँ।"),
        ("{c} quality dispute mein kya evidence chahiye?", "Agreed specification, lot references aur independent inspection reports rakhein. Contract ka claims process follow karein."))),
    ("holdout_source", "provenance", (
        ("Can an unattributed {c} trade figure be cited as verified?", "No. Find the original publication, period, units and scope. Mark it unverified if the source cannot be established."),
        ("बिना स्रोत के {c} व्यापार आँकड़े को सत्यापित कह सकते हैं?", "नहीं। मूल प्रकाशन, अवधि, इकाई और दायरा खोजें। स्रोत न मिले तो असत्यापित लिखें।"),
        ("Bina source ka {c} trade figure verified keh sakte hain?", "Nahin. Original publication, period, units aur scope dhoondhein. Source na mile to unverified mark karein."))),
    ("holdout_privacy", "privacy", (
        ("How should a shared {c} sourcing note handle personal contact details?", "Remove personal phone numbers and email addresses. Use an authorized business contact channel where appropriate."),
        ("साझा {c} सोर्सिंग नोट में निजी संपर्क विवरण कैसे रखें?", "निजी फोन नंबर और ईमेल हटाएँ। उचित होने पर अधिकृत व्यावसायिक संपर्क माध्यम इस्तेमाल करें।"),
        ("Shared {c} sourcing note mein personal contacts ka kya karein?", "Personal phone aur email hata dein. Zarurat par authorized business channel use karein."))),
]

def build():
    splits = {"train": [], "validation": [], "test": []}
    for family_index, (family, source, translations) in enumerate(FAMILIES):
        split = "train" if family_index < 18 else "validation" if family_index < 21 else "test"
        for commodity_index, names in enumerate(COMMODITIES):
            language_index = (commodity_index + family_index) % 3
            question, answer = translations[language_index]
            splits[split].append({
                "id": f"agri-v1-{family}-{commodity_index:02d}",
                "question": question.format(c=names[language_index]),
                "answer": answer.format(c=names[language_index]),
                "language": ("en", "hi", "hinglish")[language_index],
                "family": family, "commodity": names[0],
                "source_id": f"authored-v1-{source}",
                "synthetic": True, "review_status": "automated_only",
            })
    return splits

def main():
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from dataset_validate import SOURCES, check_private_text

    splits = build()
    # Fail closed before writing any files if an authored field contains private data.
    for rows in splits.values():
        for row in rows:
            for value in row.values():
                if isinstance(value, str):
                    check_private_text(value)
    ROOT.mkdir(parents=True, exist_ok=True)
    for split, rows in splits.items():
        (ROOT / f"{split}.jsonl").write_text(
            "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows),
            encoding="utf-8", newline="\n")
    (ROOT / "sources.json").write_text(
        json.dumps(SOURCES, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8", newline="\n")
    files = [f"{split}.jsonl" for split in splits] + ["sources.json"]
    manifest = {"version": 1, "sha256": {
        name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in files}}
    (ROOT / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")

if __name__ == "__main__":
    main()
