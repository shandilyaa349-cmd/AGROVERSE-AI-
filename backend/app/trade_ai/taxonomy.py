"""Strict agriculture-only category taxonomy and HS code validator."""

from __future__ import annotations

from dataclasses import dataclass


class NonAgriculturalGoodsError(ValueError):
    """Raised when a product, category, or HS code is outside agriculture scope."""


@dataclass(frozen=True)
class HSCategoryRule:
    category: str
    label: str
    hs_chapters: tuple[str, ...]
    description: str


AGRICULTURAL_CATEGORIES: tuple[HSCategoryRule, ...] = (
    HSCategoryRule(
        category="grains_rice",
        label="Grains & Rice",
        hs_chapters=("10", "11"),
        description="Cereals including Basmati/non-Basmati rice, wheat, maize, sorghum, millets, and milled flours.",
    ),
    HSCategoryRule(
        category="pulses_legumes",
        label="Pulses & Legumes",
        hs_chapters=("07",),
        description="Dried chickpeas, lentils, pigeon peas, mung beans, and fresh/dried vegetables.",
    ),
    HSCategoryRule(
        category="spices_herbs",
        label="Spices, Tea & Coffee",
        hs_chapters=("09",),
        description="Turmeric, cumin, black pepper, cardamom, coriander, ginger, saffron, tea, and coffee.",
    ),
    HSCategoryRule(
        category="fruits_nuts",
        label="Fruits & Edible Nuts",
        hs_chapters=("08",),
        description="Cashews, almonds, pistachios, mangoes, grapes, bananas, pomegranates, and dried fruits.",
    ),
    HSCategoryRule(
        category="oilseeds_seeds",
        label="Oilseeds & Sowing Seeds",
        hs_chapters=("12",),
        description="Groundnuts, sesame seeds, soybeans, mustard seeds, medicinal plants, and agricultural sowing seeds.",
    ),
    HSCategoryRule(
        category="edible_oils_fats",
        label="Agricultural Oils & Fats",
        hs_chapters=("15",),
        description="Raw and refined vegetable/oilseed oils such as groundnut, mustard, coconut, and castor oil.",
    ),
    HSCategoryRule(
        category="horticulture_floriculture",
        label="Live Plants & Floriculture",
        hs_chapters=("06",),
        description="Live seedlings, planting material, cut flowers, and ornamental horticultural products.",
    ),
    HSCategoryRule(
        category="dairy_honey_animal_agri",
        label="Dairy, Honey & Primary Animal Agri",
        hs_chapters=("01", "02", "03", "04", "05"),
        description="Primary agricultural livestock, dairy, natural honey, and aquaculture produce.",
    ),
    HSCategoryRule(
        category="value_added_agri",
        label="Processed Agricultural Produce",
        hs_chapters=("13", "14", "17", "18", "19", "20", "21", "23"),
        description="Jaggery/raw sugar, cocoa, vegetable saps/guar gum, preserved fruits/vegetables, and animal feed.",
    ),
    HSCategoryRule(
        category="raw_agri_fibers_rubber",
        label="Raw Agricultural Fibers & Natural Rubber",
        hs_chapters=("40", "52", "53"),
        description="Unmanufactured agricultural raw cotton (5201-5203), raw jute (5303), and natural rubber (4001) only.",
    ),
)

# Restrict chapters 40, 52, 53 strictly to raw agricultural headings (exclude manufactured tires/apparel/fabrics).
RAW_AGRI_HEADINGS_BY_CHAPTER: dict[str, tuple[str, ...]] = {
    "40": ("4001",),
    "52": ("5201", "5202", "5203"),
    "53": ("5301", "5302", "5303", "5305"),
}

# Chapters 01-24 excluding tobacco (24) and alcoholic beverages (2203-2208) to stay strictly lawful primary agri/food.
ALLOWED_FULL_CHAPTERS: frozenset[str] = frozenset(
    {
        "01",
        "02",
        "03",
        "04",
        "05",
        "06",
        "07",
        "08",
        "09",
        "10",
        "11",
        "12",
        "13",
        "14",
        "15",
        "16",
        "17",
        "18",
        "19",
        "20",
        "21",
        "23",
    }
)

ALLOWED_CATEGORY_KEYS: frozenset[str] = frozenset(rule.category for rule in AGRICULTURAL_CATEGORIES)

CATEGORY_ALIASES: dict[str, str] = {
    "grains-cereals": "grains_rice",
    "rice": "grains_rice",
    "grains": "grains_rice",
    "pulses-legumes": "pulses_legumes",
    "vegetables": "pulses_legumes",
    "pulses": "pulses_legumes",
    "spices-herbs": "spices_herbs",
    "spices": "spices_herbs",
    "tea-coffee-cocoa": "spices_herbs",
    "fresh-dried-fruits": "fruits_nuts",
    "fruits": "fruits_nuts",
    "nuts": "fruits_nuts",
    "nuts-kernels": "fruits_nuts",
    "oilseeds": "oilseeds_seeds",
    "planting-seeds": "oilseeds_seeds",
    "seeds": "oilseeds_seeds",
    "sugar-jaggery-honey": "value_added_agri",
    "cotton-natural-fibers": "raw_agri_fibers_rubber",
    "other_agricultural_produce": "value_added_agri",
}


def normalize_category_key(category: str | None) -> str | None:
    if category is None:
        return None
    raw = category.strip().lower()
    if raw in ALLOWED_CATEGORY_KEYS:
        return raw
    if raw in CATEGORY_ALIASES:
        return CATEGORY_ALIASES[raw]
    underscored = raw.replace("-", "_")
    if underscored in ALLOWED_CATEGORY_KEYS:
        return underscored
    return raw

KEYWORD_HS_MAP: tuple[tuple[str, str, str, str], ...] = (
    ("basmati", "100630", "grains_rice", "Semi-milled or wholly milled Basmati rice"),
    ("rice", "1006", "grains_rice", "Rice (paddy, husked, or milled)"),
    ("wheat", "1001", "grains_rice", "Wheat and meslin"),
    ("maize", "1005", "grains_rice", "Maize (corn)"),
    ("corn", "1005", "grains_rice", "Maize (corn)"),
    ("millet", "100821", "grains_rice", "Millet"),
    ("sorghum", "1007", "grains_rice", "Grain sorghum"),
    ("chickpea", "071320", "pulses_legumes", "Dried chickpeas (garbanzos)"),
    ("lentil", "071340", "pulses_legumes", "Dried lentils"),
    ("pulse", "0713", "pulses_legumes", "Dried leguminous vegetables, shelled"),
    ("onion", "070310", "pulses_legumes", "Fresh or chilled onions and shallots"),
    ("garlic", "070320", "pulses_legumes", "Garlic, fresh or chilled"),
    ("potato", "0701", "pulses_legumes", "Potatoes, fresh or chilled"),
    ("turmeric", "091030", "spices_herbs", "Turmeric (curcuma)"),
    ("cumin", "090931", "spices_herbs", "Cumin seeds"),
    ("coriander", "090921", "spices_herbs", "Coriander seeds"),
    ("cardamom", "090831", "spices_herbs", "Cardamoms"),
    ("pepper", "090411", "spices_herbs", "Black or white pepper"),
    ("chilli", "090421", "spices_herbs", "Dried fruits of genus Capsicum (chillies)"),
    ("ginger", "091011", "spices_herbs", "Ginger"),
    ("tea", "0902", "spices_herbs", "Tea, whether or not flavoured"),
    ("coffee", "0901", "spices_herbs", "Coffee, whether or not roasted"),
    ("mango", "080450", "fruits_nuts", "Guavas, mangoes and mangosteens"),
    ("grape", "080610", "fruits_nuts", "Fresh grapes"),
    ("banana", "0803", "fruits_nuts", "Bananas, including plantains"),
    ("pomegranate", "081090", "fruits_nuts", "Fresh pomegranates and other fruits"),
    ("cashew", "080132", "fruits_nuts", "Cashew nuts, shelled"),
    ("almond", "080212", "fruits_nuts", "Almonds, shelled"),
    ("groundnut", "1202", "oilseeds_seeds", "Groundnuts (peanuts)"),
    ("peanut", "1202", "oilseeds_seeds", "Groundnuts (peanuts)"),
    ("sesame", "120740", "oilseeds_seeds", "Sesamum seeds"),
    ("soybean", "1201", "oilseeds_seeds", "Soya beans"),
    ("mustard", "120750", "oilseeds_seeds", "Mustard seeds"),
    ("seed", "1209", "oilseeds_seeds", "Seeds, fruit and spores for sowing"),
    ("guar", "130232", "value_added_agri", "Mucilages and thickeners from guar seeds"),
    ("jaggery", "170113", "value_added_agri", "Cane sugar / jaggery"),
    ("honey", "0409", "dairy_honey_animal_agri", "Natural honey"),
    ("cotton", "5201", "raw_agri_fibers_rubber", "Raw cotton, not carded or combed"),
    ("jute", "5303", "raw_agri_fibers_rubber", "Jute and other textile bast fibres, raw"),
    ("rubber", "4001", "raw_agri_fibers_rubber", "Natural rubber, primary forms"),
)

NON_AGRI_BLOCKLIST_TERMS: frozenset[str] = frozenset(
    {
        "iphone",
        "smartphone",
        "laptop",
        "semiconductor",
        "microchip",
        "automobile",
        "car",
        "motorcycle",
        "steel",
        "iron ore",
        "cement",
        "polyester",
        "plastic",
        "lithium battery",
        "solar panel",
        "graphics card",
        "tobacco",
        "cigarette",
        "firearm",
        "ammunition",
    }
)


def normalize_hs_digits(hs_code: str) -> str:
    """Strip punctuation/spaces from an HS code string."""
    return "".join(ch for ch in (hs_code or "") if ch.isdigit())


def is_agricultural_hs_code(hs_code: str) -> bool:
    """Return True only if the HS code falls within permitted agricultural headings."""
    digits = normalize_hs_digits(hs_code)
    if len(digits) < 2:
        return False
    chapter = digits[:2]
    if chapter in ALLOWED_FULL_CHAPTERS:
        return True
    if chapter in RAW_AGRI_HEADINGS_BY_CHAPTER:
        if len(digits) < 4:
            return False
        heading = digits[:4]
        return heading in RAW_AGRI_HEADINGS_BY_CHAPTER[chapter]
    return False


def category_for_hs_code(hs_code: str) -> str | None:
    """Map a valid agricultural HS code to its taxonomy category."""
    if not is_agricultural_hs_code(hs_code):
        return None
    chapter = normalize_hs_digits(hs_code)[:2]
    for rule in AGRICULTURAL_CATEGORIES:
        if chapter in rule.hs_chapters:
            return rule.category
    return None


def validate_agricultural_item(
    *,
    hs_code: str | None = None,
    category: str | None = None,
    product_name: str | None = None,
) -> str:
    """Validate that an item belongs strictly to agricultural bulk trade.

    Returns the resolved canonical category string or raises NonAgriculturalGoodsError.
    """
    text = (product_name or "").lower()
    for blocked in NON_AGRI_BLOCKLIST_TERMS:
        if blocked in text:
            raise NonAgriculturalGoodsError(
                f"Product '{product_name}' matches non-agricultural or excluded term '{blocked}'."
            )

    normalized_category = normalize_category_key(category)
    if normalized_category is not None and normalized_category not in ALLOWED_CATEGORY_KEYS:
        raise NonAgriculturalGoodsError(
            f"Category '{category}' is not an approved AGROVERSE agricultural category."
        )

    if hs_code:
        digits = normalize_hs_digits(hs_code)
        if not is_agricultural_hs_code(digits):
            raise NonAgriculturalGoodsError(
                f"HS code '{hs_code}' is outside approved agricultural HS chapters/headings."
            )
        mapped = category_for_hs_code(digits)
        if normalized_category and mapped and normalized_category != mapped:
            # Allow value-added/oilseed/grain overlaps only if explicitly valid; otherwise keep mapped or explicit valid agri category.
            return normalized_category
        return normalized_category or mapped or "value_added_agri"

    if normalized_category:
        return normalized_category

    if product_name:
        suggestions = resolve_hs_suggestions(product_name)
        if suggestions:
            return suggestions[0]["category"]

    raise NonAgriculturalGoodsError(
        "Item must specify an approved agricultural category or valid agricultural HS code."
    )


def resolve_hs_suggestions(query: str, limit: int = 5) -> list[dict[str, str]]:
    """Deterministic zero-key HS code suggestion helper for agriculture products."""
    q = (query or "").strip().lower()
    if not q:
        return []
    matches: list[dict[str, str]] = []
    seen: set[str] = set()
    for keyword, hs_code, category, description in KEYWORD_HS_MAP:
        if (keyword in q or any(token in keyword for token in q.split() if len(token) >= 3)) and hs_code not in seen:
            seen.add(hs_code)
            matches.append(
                {
                    "keyword": keyword,
                    "hs_code": hs_code,
                    "category": category,
                    "description": description,
                }
            )
        if len(matches) >= limit:
            break
    return matches


class AgricultureTaxonomy:
    """Facade exposing taxonomy categories, validation, and HS suggestions."""

    @staticmethod
    def list_categories() -> list[dict[str, object]]:
        return [
            {
                "category": rule.category,
                "label": rule.label,
                "hs_chapters": list(rule.hs_chapters),
                "description": rule.description,
            }
            for rule in AGRICULTURAL_CATEGORIES
        ]

    @staticmethod
    def validate(
        *,
        hs_code: str | None = None,
        category: str | None = None,
        product_name: str | None = None,
    ) -> str:
        return validate_agricultural_item(
            hs_code=hs_code,
            category=category,
            product_name=product_name,
        )

    @staticmethod
    def suggest_hs(query: str, limit: int = 5) -> list[dict[str, str]]:
        return resolve_hs_suggestions(query, limit=limit)
