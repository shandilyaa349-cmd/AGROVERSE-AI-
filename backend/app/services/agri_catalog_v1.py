"""Initial editorial catalog. HS suggestions require classification review."""

CATALOG = (
    ("basmati-rice", "Basmati rice", "rice", ("Pusa 1121", "Traditional basmati"), "100630", "review"),
    ("milled-rice", "Milled rice", "rice", (), "100630", "heading"),
    ("wheat", "Wheat", "grains", (), "1001", "heading"),
    ("maize", "Maize", "grains", (), "1005", "heading"),
    ("turmeric", "Turmeric", "spices", (), "091030", "heading"),
    ("cumin", "Cumin", "spices", (), "090931", "heading"),
    ("chickpea", "Chickpea", "pulses", (), "071320", "heading"),
    ("lentil", "Lentil", "pulses", (), "071340", "heading"),
    ("mango", "Mango", "fruits", (), "080450", "review"),
    ("onion", "Onion", "vegetables", (), "070310", "review"),
    ("soybean", "Soybean", "oilseeds", (), "1201", "heading"),
    ("sesame", "Sesame seed", "oilseeds", (), "120740", "heading"),
    ("cashew", "Cashew", "nuts", (), "0801", "review"),
    ("sunflower-seed", "Sunflower seed", "seeds", (), "1206", "review"),
)

CLASSIFICATION_URL = "https://www.wcoomd.org/en/topics/nomenclature/instrument-and-tools/hs-nomenclature-2022-edition.aspx"
