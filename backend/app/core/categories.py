"""Strict server-side agricultural category taxonomy & HS code guardrails."""

import re
from dataclasses import dataclass
from typing import Dict, List, Optional


class NonAgriculturalCategoryError(ValueError):
    """Raised when category, keywords, or HS code are outside lawful agricultural trade."""

    code: str = "NON_AGRICULTURAL_CATEGORY_NOT_ALLOWED"


@dataclass(frozen=True)
class AgriCategory:
    slug: str
    name: str
    description: str
    hs_prefixes: tuple[str, ...]
    excluded_hs_prefixes: tuple[str, ...]
    sample_hs_codes: tuple[str, ...]
    allowed_units: tuple[str, ...]


AGRI_CATEGORIES: Dict[str, AgriCategory] = {
    "grains": AgriCategory(
        slug="grains",
        name="Grains & Cereals",
        description="Wheat, barley, maize/corn, sorghum, millets, and bulk cereal grains (excluding rice 1006).",
        hs_prefixes=("10",),
        excluded_hs_prefixes=("1006",),
        sample_hs_codes=("1001", "1003", "1005", "1007", "1008"),
        allowed_units=("kg", "mt", "quintal", "bag_50kg"),
    ),
    "rice": AgriCategory(
        slug="rice",
        name="Rice (Basmati & Non-Basmati)",
        description="Paddy, husked brown rice, semi/wholly milled Basmati & non-Basmati rice, and broken rice.",
        hs_prefixes=("1006",),
        excluded_hs_prefixes=(),
        sample_hs_codes=("100610", "100620", "100630", "100640"),
        allowed_units=("kg", "mt", "quintal", "bag_25kg", "bag_50kg"),
    ),
    "pulses": AgriCategory(
        slug="pulses",
        name="Pulses & Legumes",
        description="Dried chickpeas, mung/urad beans, lentils, pigeon peas (tur), and dried leguminous vegetables.",
        hs_prefixes=("0713",),
        excluded_hs_prefixes=(),
        sample_hs_codes=("071320", "071331", "071340", "071360"),
        allowed_units=("kg", "mt", "quintal", "bag_50kg"),
    ),
    "spices": AgriCategory(
        slug="spices",
        name="Spices & Culinary Herbs",
        description="Pepper, chillies, cardamom, nutmeg, cumin, coriander, fennel, turmeric, ginger, and fenugreek.",
        hs_prefixes=("0904", "0905", "0906", "0907", "0908", "0909", "0910"),
        excluded_hs_prefixes=(),
        sample_hs_codes=("0904", "0908", "0909", "0910"),
        allowed_units=("kg", "mt", "bag_25kg", "carton"),
    ),
    "fruits": AgriCategory(
        slug="fruits",
        name="Fresh & Dried Fruits",
        description="Bananas, mangoes, dates, figs, citrus, grapes, raisins, and pomegranates (excluding nuts 0801/0802).",
        hs_prefixes=("08",),
        excluded_hs_prefixes=("0801", "0802"),
        sample_hs_codes=("0803", "0804", "0805", "0806", "0810"),
        allowed_units=("kg", "mt", "crate", "carton"),
    ),
    "vegetables": AgriCategory(
        slug="vegetables",
        name="Fresh & Preserved Vegetables",
        description="Potatoes, tomatoes, onions, garlic, okra, and fresh/chilled/frozen vegetables (excluding dried pulses 0713).",
        hs_prefixes=("07",),
        excluded_hs_prefixes=("0713",),
        sample_hs_codes=("0701", "0702", "0703", "0709", "0710"),
        allowed_units=("kg", "mt", "crate", "bag_50kg"),
    ),
    "oilseeds": AgriCategory(
        slug="oilseeds",
        name="Oilseeds & Oleaginous Fruits",
        description="Soybeans, groundnuts/peanuts, rapeseed, sunflower, sesame, mustard, and castor seeds.",
        hs_prefixes=("1201", "1202", "1203", "1204", "1205", "1206", "1207", "1208"),
        excluded_hs_prefixes=(),
        sample_hs_codes=("1201", "1202", "1205", "1206", "1207"),
        allowed_units=("kg", "mt", "quintal", "bag_50kg"),
    ),
    "nuts": AgriCategory(
        slug="nuts",
        name="Tree Nuts & Edible Kernels",
        description="Cashews, desiccated coconut, almonds, walnuts, pistachios, and edible nut kernels.",
        hs_prefixes=("0801", "0802"),
        excluded_hs_prefixes=(),
        sample_hs_codes=("080111", "080131", "080132", "080211", "080231"),
        allowed_units=("kg", "mt", "carton", "tin"),
    ),
    "seeds": AgriCategory(
        slug="seeds",
        name="Planting Seeds & Sowing Material",
        description="Forage seeds, vegetable sowing seeds, and certified agricultural planting seeds.",
        hs_prefixes=("1209",),
        excluded_hs_prefixes=(),
        sample_hs_codes=("120921", "120991", "120999"),
        allowed_units=("kg", "packet", "bag_25kg"),
    ),
    "other_agricultural_produce": AgriCategory(
        slug="other_agricultural_produce",
        name="Other Lawful Agricultural Produce",
        description="Coffee, tea, flours/milling, botanicals, guar gum, raw cane sugar/jaggery, cocoa, and raw cotton/jute.",
        hs_prefixes=("0409", "06", "0901", "0902", "0903", "11", "1211", "1301", "1302", "1404", "15", "1701", "1801", "4001", "5201", "5303"),
        excluded_hs_prefixes=(),
        sample_hs_codes=("0901", "0902", "130232", "1701", "5201"),
        allowed_units=("kg", "mt", "bale", "carton", "drum"),
    ),
}

# Support aliases from trade_ai taxonomy or hyphenated slugs cleanly
CATEGORY_ALIASES: Dict[str, str] = {
    "grains_rice": "rice",
    "grains-cereals": "grains",
    "pulses_legumes": "pulses",
    "pulses-legumes": "pulses",
    "spices_herbs": "spices",
    "spices-herbs": "spices",
    "fruits_nuts": "fruits",
    "fresh-dried-fruits": "fruits",
    "nuts-kernels": "nuts",
    "oilseeds_seeds": "oilseeds",
    "planting-seeds": "seeds",
    "edible_oils_fats": "other_agricultural_produce",
    "horticulture_floriculture": "other_agricultural_produce",
    "dairy_honey_animal_agri": "other_agricultural_produce",
    "value_added_agri": "other_agricultural_produce",
    "raw_agri_fibers_rubber": "other_agricultural_produce",
    "tea-coffee-cocoa": "other_agricultural_produce",
    "sugar-jaggery-honey": "other_agricultural_produce",
    "cotton-natural-fibers": "other_agricultural_produce",
}

DISALLOWED_NON_AGRI_KEYWORDS = (
    "smartphone",
    "laptop",
    "electronics",
    "semiconductor",
    "cryptocurrency",
    "bitcoin",
    "firearm",
    "ammunition",
    "weapon",
    "explosive",
    "automobile",
    "car parts",
    "machinery",
    "cnc",
    "steel pipe",
    "cement",
    "plastic resin",
    "petrochemical",
    "crude oil",
    "pharmaceutical",
    "cosmetic",
    "perfume",
    "furniture",
    "sofa",
    "clothing",
    "t-shirt",
    "sneakers",
    "tobacco",
    "cigarette",
    "vape",
    "alcohol",
    "liquor",
)


def list_categories() -> List[AgriCategory]:
    return list(AGRI_CATEGORIES.values())


def normalize_category_slug(category_slug: str, hs_code: Optional[str] = None) -> str:
    raw = (category_slug or "").strip().lower()
    if raw in AGRI_CATEGORIES:
        return raw
    if raw == "grains_rice" and hs_code and not re.sub(r"[^0-9]", "", hs_code).startswith("1006"):
        return "grains"
    if raw == "fruits_nuts" and hs_code and re.sub(r"[^0-9]", "", hs_code).startswith(("0801", "0802")):
        return "nuts"
    if raw == "oilseeds_seeds" and hs_code and re.sub(r"[^0-9]", "", hs_code).startswith("1209"):
        return "seeds"
    if raw in CATEGORY_ALIASES:
        return CATEGORY_ALIASES[raw]
    return raw


def validate_agricultural_category(
    category_slug: str,
    title: str = "",
    description: Optional[str] = None,
    hs_code: Optional[str] = None,
) -> AgriCategory:
    slug = normalize_category_slug(category_slug, hs_code=hs_code)
    if slug not in AGRI_CATEGORIES:
        allowed = ", ".join(AGRI_CATEGORIES.keys())
        raise NonAgriculturalCategoryError(
            f"Unsupported or non-agricultural category '{category_slug}'. Allowed categories: {allowed}"
        )

    combined_text = f"{title} {description or ''}".lower()
    for blocked in DISALLOWED_NON_AGRI_KEYWORDS:
        if re.search(rf"\b{re.escape(blocked)}\b", combined_text):
            raise NonAgriculturalCategoryError(
                f"Non-agricultural goods ('{blocked}') are prohibited on AGROVERSE AI."
            )

    cat = AGRI_CATEGORIES[slug]

    if hs_code:
        digits = re.sub(r"[^0-9]", "", hs_code)
        if len(digits) < 4 or len(digits) > 10:
            raise NonAgriculturalCategoryError("HS code must contain 4 to 10 numeric digits.")
        if any(digits.startswith(ex) for ex in cat.excluded_hs_prefixes):
            raise NonAgriculturalCategoryError(
                f"HS code '{digits}' belongs to a different agricultural category than '{slug}'."
            )
        if not any(digits.startswith(pref) for pref in cat.hs_prefixes):
            raise NonAgriculturalCategoryError(
                f"HS code '{digits}' is not permitted under agricultural category '{slug}'."
            )

        # Catch clear title/code contradictions without guessing codes for every crop.
        known_title_prefixes = {
            "rice": "1006",
            "basmati": "1006",
            "wheat": "1001",
            "turmeric": "091030",
        }
        for commodity, prefix in known_title_prefixes.items():
            if re.search(rf"\b{commodity}\b", title.lower()) and not digits.startswith(prefix):
                raise NonAgriculturalCategoryError(
                    f"Product title mentions '{commodity}', but HS code '{digits}' does not match its expected prefix '{prefix}'."
                )

    return cat
