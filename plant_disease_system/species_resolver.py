"""
species_resolver.py - Canonical Botanical Taxonomy & Multi-Signal Species Resolution

Resolves plant species across Gemini Vision, v1 MobileNetV3 (17-class lab CNN),
and v2 MobileNetV3 multi-task probe without merging distinct species (even within the
same family like Rosaceae or Solanaceae), fabricating probabilities, or returning
contradictory common/scientific names.
"""

import re

from compatibility_engine import get_species_capabilities


# Single authoritative canonical botanical registry.
# Distinct species (e.g. Apple vs Rose, Tomato vs Potato, Lemon vs Orange) have separate IDs.
_TAXONOMY_ENTRIES = [
    {
        "species_id": "apple",
        "common_name": "Apple",
        "scientific_name": "Malus domestica",
        "genus": "Malus",
        "family": "Rosaceae",
        "category": "Fruit Tree",
        "supported_host": "Apple",
        "aliases": ("apple", "malus domestica", "malus pumila", "malus"),
    },
    {
        "species_id": "rose",
        "common_name": "Rose",
        "scientific_name": "Rosa spp.",
        "genus": "Rosa",
        "family": "Rosaceae",
        "category": "Ornamental Plant",
        "supported_host": "Rose",
        "aliases": ("rose", "rosa spp.", "rosa spp", "rosa", "ornamental rose"),
    },
    {
        "species_id": "tomato",
        "common_name": "Tomato",
        "scientific_name": "Solanum lycopersicum",
        "genus": "Solanum",
        "family": "Solanaceae",
        "category": "Vegetable Crop",
        "supported_host": "Tomato",
        "aliases": ("tomato", "solanum lycopersicum", "lycopersicon esculentum"),
    },
    {
        "species_id": "potato",
        "common_name": "Potato",
        "scientific_name": "Solanum tuberosum",
        "genus": "Solanum",
        "family": "Solanaceae",
        "category": "Vegetable Crop",
        "supported_host": "Potato",
        "aliases": ("potato", "solanum tuberosum"),
    },
    {
        "species_id": "pepper",
        "common_name": "Pepper",
        "scientific_name": "Capsicum annuum",
        "genus": "Capsicum",
        "family": "Solanaceae",
        "category": "Vegetable Crop",
        "supported_host": "Pepper",
        "aliases": ("pepper", "bell pepper", "sweet pepper", "chili pepper", "chilli", "chili", "capsicum annuum", "capsicum"),
    },
    {
        "species_id": "citrus",
        "common_name": "Citrus",
        "scientific_name": "Citrus spp.",
        "genus": "Citrus",
        "family": "Rutaceae",
        "category": "Fruit Tree",
        "supported_host": "Citrus",
        "aliases": ("citrus", "citrus spp.", "citrus spp"),
    },
    {
        "species_id": "orange",
        "common_name": "Orange",
        "scientific_name": "Citrus sinensis",
        "genus": "Citrus",
        "family": "Rutaceae",
        "category": "Fruit Tree",
        "supported_host": "Citrus",
        "aliases": ("orange", "sweet orange", "citrus sinensis"),
    },
    {
        "species_id": "lemon",
        "common_name": "Lemon",
        "scientific_name": "Citrus limon",
        "genus": "Citrus",
        "family": "Rutaceae",
        "category": "Fruit Tree",
        "supported_host": "Citrus",
        "aliases": ("lemon", "citrus limon"),
    },
    {
        "species_id": "lime",
        "common_name": "Lime",
        "scientific_name": "Citrus aurantiifolia",
        "genus": "Citrus",
        "family": "Rutaceae",
        "category": "Fruit Tree",
        "supported_host": "Citrus",
        "aliases": ("lime", "key lime", "citrus aurantiifolia"),
    },
    {
        "species_id": "mango",
        "common_name": "Mango",
        "scientific_name": "Mangifera indica",
        "genus": "Mangifera",
        "family": "Anacardiaceae",
        "category": "Fruit Tree",
        "supported_host": None,
        "aliases": ("mango", "mangifera indica", "mangifera"),
    },
    {
        "species_id": "banana",
        "common_name": "Banana",
        "scientific_name": "Musa spp.",
        "genus": "Musa",
        "family": "Musaceae",
        "category": "Fruit Tree",
        "supported_host": None,
        "aliases": ("banana", "musa spp.", "musa"),
    },
    {
        "species_id": "guava",
        "common_name": "Guava",
        "scientific_name": "Psidium guajava",
        "genus": "Psidium",
        "family": "Myrtaceae",
        "category": "Fruit Tree",
        "supported_host": None,
        "aliases": ("guava", "psidium guajava", "psidium"),
    },
    {
        "species_id": "papaya",
        "common_name": "Papaya",
        "scientific_name": "Carica papaya",
        "genus": "Carica",
        "family": "Caricaceae",
        "category": "Fruit Tree",
        "supported_host": None,
        "aliases": ("papaya", "carica papaya"),
    },
    {
        "species_id": "coconut",
        "common_name": "Coconut",
        "scientific_name": "Cocos nucifera",
        "genus": "Cocos",
        "family": "Arecaceae",
        "category": "Fruit Tree",
        "supported_host": None,
        "aliases": ("coconut", "cocos nucifera"),
    },
    {
        "species_id": "pomegranate",
        "common_name": "Pomegranate",
        "scientific_name": "Punica granatum",
        "genus": "Punica",
        "family": "Lythraceae",
        "category": "Fruit Tree",
        "supported_host": None,
        "aliases": ("pomegranate", "punica granatum"),
    },
    {
        "species_id": "brinjal",
        "common_name": "Brinjal",
        "scientific_name": "Solanum melongena",
        "genus": "Solanum",
        "family": "Solanaceae",
        "category": "Vegetable Crop",
        "supported_host": None,
        "aliases": ("brinjal", "brinjal / eggplant", "eggplant", "aubergine", "solanum melongena"),
    },
    {
        "species_id": "cabbage",
        "common_name": "Cabbage",
        "scientific_name": "Brassica oleracea",
        "genus": "Brassica",
        "family": "Brassicaceae",
        "category": "Vegetable Crop",
        "supported_host": None,
        "aliases": ("cabbage", "brassica oleracea"),
    },
    {
        "species_id": "okra",
        "common_name": "Okra",
        "scientific_name": "Abelmoschus esculentus",
        "genus": "Abelmoschus",
        "family": "Malvaceae",
        "category": "Vegetable Crop",
        "supported_host": None,
        "aliases": ("okra", "lady's finger", "bhindi", "abelmoschus esculentus"),
    },
    {
        "species_id": "cucumber",
        "common_name": "Cucumber",
        "scientific_name": "Cucumis sativus",
        "genus": "Cucumis",
        "family": "Cucurbitaceae",
        "category": "Vegetable Crop",
        "supported_host": None,
        "aliases": ("cucumber", "cucumis sativus"),
    },
    {
        "species_id": "hibiscus",
        "common_name": "Hibiscus",
        "scientific_name": "Hibiscus rosa-sinensis",
        "genus": "Hibiscus",
        "family": "Malvaceae",
        "category": "Ornamental Plant",
        "supported_host": None,
        "aliases": ("hibiscus", "hibiscus rosa-sinensis", "shoe flower"),
    },
    {
        "species_id": "jasmine",
        "common_name": "Jasmine",
        "scientific_name": "Jasminum spp.",
        "genus": "Jasminum",
        "family": "Oleaceae",
        "category": "Ornamental Plant",
        "supported_host": None,
        "aliases": ("jasmine", "jasminum spp.", "jasminum"),
    },
    {
        "species_id": "sunflower",
        "common_name": "Sunflower",
        "scientific_name": "Helianthus annuus",
        "genus": "Helianthus",
        "family": "Asteraceae",
        "category": "Ornamental Plant",
        "supported_host": None,
        "aliases": ("sunflower", "helianthus annuus"),
    },
    {
        "species_id": "marigold",
        "common_name": "Marigold",
        "scientific_name": "Tagetes spp.",
        "genus": "Tagetes",
        "family": "Asteraceae",
        "category": "Ornamental Plant",
        "supported_host": None,
        "aliases": ("marigold", "tagetes spp.", "tagetes"),
    },
    {
        "species_id": "rice",
        "common_name": "Rice",
        "scientific_name": "Oryza sativa",
        "genus": "Oryza",
        "family": "Poaceae",
        "category": "Field Crop",
        "supported_host": None,
        "aliases": ("rice", "paddy", "oryza sativa"),
    },
    {
        "species_id": "wheat",
        "common_name": "Wheat",
        "scientific_name": "Triticum aestivum",
        "genus": "Triticum",
        "family": "Poaceae",
        "category": "Field Crop",
        "supported_host": None,
        "aliases": ("wheat", "triticum aestivum"),
    },
    {
        "species_id": "maize",
        "common_name": "Maize",
        "scientific_name": "Zea mays",
        "genus": "Zea",
        "family": "Poaceae",
        "category": "Field Crop",
        "supported_host": None,
        "aliases": ("maize", "corn", "zea mays"),
    },
    {
        "species_id": "cotton",
        "common_name": "Cotton",
        "scientific_name": "Gossypium spp.",
        "genus": "Gossypium",
        "family": "Malvaceae",
        "category": "Field Crop",
        "supported_host": None,
        "aliases": ("cotton", "gossypium spp.", "gossypium"),
    },
    {
        "species_id": "sugarcane",
        "common_name": "Sugarcane",
        "scientific_name": "Saccharum officinarum",
        "genus": "Saccharum",
        "family": "Poaceae",
        "category": "Field Crop",
        "supported_host": None,
        "aliases": ("sugarcane", "saccharum officinarum"),
    },
    {
        "species_id": "tulsi",
        "common_name": "Tulsi",
        "scientific_name": "Ocimum tenuiflorum",
        "genus": "Ocimum",
        "family": "Lamiaceae",
        "category": "Medicinal Plant",
        "supported_host": None,
        "aliases": ("tulsi", "holy basil", "ocimum tenuiflorum", "ocimum sanctum"),
    },
    {
        "species_id": "neem",
        "common_name": "Neem",
        "scientific_name": "Azadirachta indica",
        "genus": "Azadirachta",
        "family": "Meliaceae",
        "category": "Medicinal Tree",
        "supported_host": None,
        "aliases": ("neem", "azadirachta indica"),
    },
    {
        "species_id": "mint",
        "common_name": "Mint",
        "scientific_name": "Mentha spp.",
        "genus": "Mentha",
        "family": "Lamiaceae",
        "category": "Medicinal Plant",
        "supported_host": None,
        "aliases": ("mint", "peppermint", "spearmint", "mentha spp.", "mentha"),
    },
    {
        "species_id": "coriander",
        "common_name": "Coriander",
        "scientific_name": "Coriandrum sativum",
        "genus": "Coriandrum",
        "family": "Apiaceae",
        "category": "Herb / Spice",
        "supported_host": None,
        "aliases": ("coriander", "cilantro", "coriandrum sativum"),
    },
    {
        "species_id": "aloe_vera",
        "common_name": "Aloe Vera",
        "scientific_name": "Aloe barbadensis",
        "genus": "Aloe",
        "family": "Asphodelaceae",
        "category": "Medicinal Plant",
        "supported_host": None,
        "aliases": ("aloe vera", "aloe", "aloe barbadensis"),
    },
    {
        "species_id": "grape",
        "common_name": "Grape",
        "scientific_name": "Vitis vinifera",
        "genus": "Vitis",
        "family": "Vitaceae",
        "category": "Fruit Crop",
        "supported_host": None,
        "aliases": ("grape", "grapevine", "vitis vinifera"),
    },
    {
        "species_id": "strawberry",
        "common_name": "Strawberry",
        "scientific_name": "Fragaria ananassa",
        "genus": "Fragaria",
        "family": "Rosaceae",
        "category": "Fruit Crop",
        "supported_host": None,
        "aliases": ("strawberry", "fragaria ananassa"),
    },
    {
        "species_id": "peach",
        "common_name": "Peach",
        "scientific_name": "Prunus persica",
        "genus": "Prunus",
        "family": "Rosaceae",
        "category": "Fruit Tree",
        "supported_host": None,
        "aliases": ("peach", "prunus persica"),
    },
    {
        "species_id": "cherry",
        "common_name": "Cherry",
        "scientific_name": "Prunus avium",
        "genus": "Prunus",
        "family": "Rosaceae",
        "category": "Fruit Tree",
        "supported_host": None,
        "aliases": ("cherry", "prunus avium"),
    },
    {
        "species_id": "soybean",
        "common_name": "Soybean",
        "scientific_name": "Glycine max",
        "genus": "Glycine",
        "family": "Fabaceae",
        "category": "Field Crop",
        "supported_host": None,
        "aliases": ("soybean", "soya", "glycine max"),
    },
    {
        "species_id": "squash",
        "common_name": "Squash",
        "scientific_name": "Cucurbita spp.",
        "genus": "Cucurbita",
        "family": "Cucurbitaceae",
        "category": "Vegetable Crop",
        "supported_host": None,
        "aliases": ("squash", "pumpkin", "cucurbita spp.", "cucurbita"),
    },
    {"species_id": "bean", "common_name": "Bean", "scientific_name": "Phaseolus vulgaris", "genus": "Phaseolus", "family": "Fabaceae", "category": "Vegetable Crop", "supported_host": None, "aliases": ("bean", "common bean", "phaseolus vulgaris")},
    {"species_id": "blueberry", "common_name": "Blueberry", "scientific_name": "Vaccinium spp.", "genus": "Vaccinium", "family": "Ericaceae", "category": "Fruit Crop", "supported_host": None, "aliases": ("blueberry", "vaccinium")},
    {"species_id": "broccoli", "common_name": "Broccoli", "scientific_name": "Brassica oleracea var. italica", "genus": "Brassica", "family": "Brassicaceae", "category": "Vegetable Crop", "supported_host": None, "aliases": ("broccoli", "brassica oleracea var. italica")},
    {"species_id": "carrot", "common_name": "Carrot", "scientific_name": "Daucus carota", "genus": "Daucus", "family": "Apiaceae", "category": "Vegetable Crop", "supported_host": None, "aliases": ("carrot", "daucus carota")},
    {"species_id": "cauliflower", "common_name": "Cauliflower", "scientific_name": "Brassica oleracea var. botrytis", "genus": "Brassica", "family": "Brassicaceae", "category": "Vegetable Crop", "supported_host": None, "aliases": ("cauliflower", "brassica oleracea var. botrytis")},
    {"species_id": "celery", "common_name": "Celery", "scientific_name": "Apium graveolens", "genus": "Apium", "family": "Apiaceae", "category": "Vegetable Crop", "supported_host": None, "aliases": ("celery", "apium graveolens")},
    {"species_id": "coffee", "common_name": "Coffee", "scientific_name": "Coffea arabica", "genus": "Coffea", "family": "Rubiaceae", "category": "Field Crop", "supported_host": None, "aliases": ("coffee", "coffea arabica")},
    {"species_id": "garlic", "common_name": "Garlic", "scientific_name": "Allium sativum", "genus": "Allium", "family": "Amaryllidaceae", "category": "Vegetable Crop", "supported_host": None, "aliases": ("garlic", "allium sativum")},
    {"species_id": "ginger", "common_name": "Ginger", "scientific_name": "Zingiber officinale", "genus": "Zingiber", "family": "Zingiberaceae", "category": "Herb / Spice", "supported_host": None, "aliases": ("ginger", "zingiber officinale")},
    {"species_id": "lettuce", "common_name": "Lettuce", "scientific_name": "Lactuca sativa", "genus": "Lactuca", "family": "Asteraceae", "category": "Vegetable Crop", "supported_host": None, "aliases": ("lettuce", "lactuca sativa")},
    {"species_id": "maple", "common_name": "Maple", "scientific_name": "Acer spp.", "genus": "Acer", "family": "Sapindaceae", "category": "Ornamental Tree", "supported_host": None, "aliases": ("maple", "acer")},
    {"species_id": "plum", "common_name": "Plum", "scientific_name": "Prunus domestica", "genus": "Prunus", "family": "Rosaceae", "category": "Fruit Tree", "supported_host": None, "aliases": ("plum", "prunus domestica")},
    {"species_id": "raspberry", "common_name": "Raspberry", "scientific_name": "Rubus idaeus", "genus": "Rubus", "family": "Rosaceae", "category": "Fruit Crop", "supported_host": None, "aliases": ("raspberry", "rubus idaeus")},
    {"species_id": "sweet_basil", "common_name": "Sweet Basil", "scientific_name": "Ocimum basilicum", "genus": "Ocimum", "family": "Lamiaceae", "category": "Medicinal Plant", "supported_host": None, "aliases": ("sweet basil", "basil", "ocimum basilicum")},
    {"species_id": "tobacco", "common_name": "Tobacco", "scientific_name": "Nicotiana tabacum", "genus": "Nicotiana", "family": "Solanaceae", "category": "Field Crop", "supported_host": None, "aliases": ("tobacco", "nicotiana tabacum")},
    {"species_id": "zucchini", "common_name": "Zucchini", "scientific_name": "Cucurbita pepo", "genus": "Cucurbita", "family": "Cucurbitaceae", "category": "Vegetable Crop", "supported_host": None, "aliases": ("zucchini", "courgette", "cucurbita pepo")},
]

CANONICAL_TAXONOMY = {e["species_id"]: e for e in _TAXONOMY_ENTRIES}

_ALIAS_INDEX = sorted(
    [
        (alias.lower(), entry)
        for entry in _TAXONOMY_ENTRIES
        for alias in dict.fromkeys((*entry["aliases"], entry["scientific_name"]))
    ],
    key=lambda kv: len(kv[0]),
    reverse=True,
)

_UNKNOWN_LABELS = {
    "", "unknown", "unknown plant", "uncertain", "uncertain plant",
    "unidentified", "unrecognized", "unconfirmed", "n/a", "none",
    "no plant detected", "multiple plants", "conflicting plant views",
    "plant not confirmed",
}
_SPLITTER_RE = re.compile(r"\s*(?:/|\||;|,|\bor\b|\band\b|\bvs\.?)\s*", re.IGNORECASE)
_QUALIFIER_WORDS = {"related", "family", "crop", "species", "specimen", "hybrid", "variety", "cultivar", "group", "type", "spp"}
_PROSE_OR_SYMPTOM_WORDS = {
    "leaf", "leaves", "foliage", "blade", "lamina", "margin", "margins", "vein", "veins",
    "venation", "serrated", "lobed", "elliptical", "oval", "surface", "spot", "spots",
    "lesion", "lesions", "blight", "mildew", "rust", "rot", "scab", "curl", "mosaic",
    "chlorosis", "chlorotic", "necrosis", "necrotic", "yellow", "yellowed", "yellowing",
    "brown", "browning", "black", "white", "green", "dark", "pale", "fungal", "bacterial",
    "viral", "nutrient", "deficiency", "stress", "damage", "injury", "pest", "insect",
    "infected", "diseased", "healthy", "symptom", "symptoms", "appears", "appear",
    "looks", "look", "seems", "seem", "shows", "show", "showing", "having", "with",
    "without", "across", "along", "around", "between", "under", "possibly", "probably",
    "likely", "maybe", "perhaps", "unclear", "unable", "cannot", "could", "would",
    "should", "might", "because", "due", "this", "that", "these", "those", "the", "a", "an",
    "is", "are", "was", "were", "be", "being", "been", "not", "for", "from", "into",
    "specimen", "image", "photo", "background", "focus", "blur", "blurry", "obscured",
    "unconfirmed", "unknown", "uncertain",
}


def is_plausible_species_label(text: str) -> bool:
    """Rejects descriptive prose/symptom clauses while permitting concise botanical or common plant names."""
    if not text:
        return False
    raw = str(text).strip()
    if raw.lower() in _UNKNOWN_LABELS:
        return False
    if lookup_canonical_entry(raw) is not None:
        return True
    if any(ch in raw for ch in (".", "?", "!", ":", "=")) or re.search(r"\d", raw):
        return False
    words = re.findall(r"[a-z]+", raw.lower())
    if not words or len(words) > 4:
        return False
    if any(w in _PROSE_OR_SYMPTOM_WORDS for w in words):
        return False
    return True


def extract_catalogued_species(text: str) -> list:
    """Extracts verified canonical taxonomy profiles mentioned in free-form descriptive text."""
    if not text:
        return []
    clean = re.sub(r"[^a-z0-9.\s-]+", " ", str(text).lower())
    clean = re.sub(r"\s+", " ", clean).strip()
    if not clean:
        return []
    found = []
    seen_ids = set()
    for alias, entry in _ALIAS_INDEX:
        if entry["species_id"] in seen_ids:
            continue
        if re.search(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", clean):
            seen_ids.add(entry["species_id"])
            found.append(_to_public_profile(entry))
    return found


def _to_public_profile(entry: dict) -> dict:
    """Returns canonical public taxonomy dictionary for an entry."""
    return {
        "species_id": entry["species_id"],
        "common_name": entry["common_name"],
        "scientific_name": entry["scientific_name"],
        "genus": entry["genus"],
        "family": entry["family"],
        "category": entry["category"],
    }


def lookup_canonical_entry(text: str):
    """Matches a single plant name or Latin binomial against the canonical registry using whole-word boundaries."""
    if not text:
        return None
    clean = re.sub(r"\([^)]*\)", " ", str(text)).strip().lower()
    clean = re.sub(r"\s+", " ", clean)
    if clean in _UNKNOWN_LABELS:
        return None
    for alias, entry in _ALIAS_INDEX:
        if clean == alias:
            return entry
    # Whole-word phrase search only on a single-species chunk (no candidate separators)
    if not _SPLITTER_RE.search(clean):
        for alias, entry in _ALIAS_INDEX:
            if re.search(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", clean):
                return entry
    return None


def parse_candidate_species(raw_name: str, scientific_name: str = None) -> tuple:
    """
    Parses Vision/model species text for multiple competing botanical candidates.
    Distinguishes multi-candidate outputs like 'Apple or Rose' or 'Apple / Rose' from
    uncertainty qualifiers like 'Tomato or related solanaceous crop'.

    Returns:
        (candidates: list[dict], is_ambiguous_multi: bool)
    """
    candidates = []
    seen_ids = set()

    for source_txt in (raw_name, scientific_name):
        if not source_txt:
            continue
        raw_str = str(source_txt).strip()
        if raw_str.lower() in _UNKNOWN_LABELS:
            continue
        parts = [p.strip() for p in _SPLITTER_RE.split(raw_str) if p and p.strip()]
        if not parts:
            parts = [raw_str]
        meaningful_parts = [
            p for p in parts
            if p.lower() not in _UNKNOWN_LABELS
            and not any(q in p.lower().split() for q in _QUALIFIER_WORDS if len(p.split()) >= 2)
            and is_plausible_species_label(p)
        ]
        for part in parts:
            entry = lookup_canonical_entry(part)
            if entry and entry["species_id"] not in seen_ids:
                seen_ids.add(entry["species_id"])
                candidates.append(_to_public_profile(entry))

        # Catch two uncatalogued competing concise names separated by '/' or 'or' (never prose clauses)
        if len(candidates) == 0 and len(meaningful_parts) >= 2:
            raw_cands = [
                {
                    "species_id": re.sub(r"[^a-z0-9]+", "_", p.lower()).strip("_"),
                    "common_name": p,
                    "scientific_name": "Unconfirmed",
                    "genus": "Unconfirmed",
                    "family": "Unconfirmed",
                    "category": "Plant Specimen",
                }
                for p in meaningful_parts
            ]
            return raw_cands, True

    # Allow generic genus "Citrus" paired with a specific same-genus species (e.g. "Citrus" + "Citrus sinensis")
    if len(candidates) == 2 and any(c["species_id"] == "citrus" for c in candidates) and all(c.get("genus") == "Citrus" for c in candidates):
        candidates = [c for c in candidates if c["species_id"] != "citrus"]

    return candidates, len(candidates) > 1


def validate_canonical_identity(
    common_name: str,
    scientific_name: str = None,
    genus: str = None,
    family: str = None,
    category: str = None,
) -> tuple:
    """
    Enforces strict botanical consistency between common_name, scientific_name, genus, and family.
    Rejects merged strings (e.g. 'Apple / Rose') and cross-species mismatches (e.g. 'Rose' + 'Malus domestica').

    Returns:
        (is_valid: bool, profile_or_error_reason: dict | str)
    """
    cands, is_multi = parse_candidate_species(common_name)
    if is_multi:
        names = ", ".join(c["common_name"] for c in cands)
        return False, f"Ambiguous multi-species label ({names}); species must not be merged."

    c_str = str(common_name or "").strip()
    if len(cands) == 1 and "/" in c_str:
        c_str = cands[0]["common_name"]
    if c_str.lower() in _UNKNOWN_LABELS or "/" in c_str or "(unconfirmed)" in c_str.lower():
        return False, "Plant species name is unconfirmed or merged."

    entry = lookup_canonical_entry(c_str)
    sci_str = str(scientific_name or "").strip()
    sci_meaningful = sci_str and sci_str.lower() not in _UNKNOWN_LABELS

    if entry is not None:
        if sci_meaningful:
            sci_entry = lookup_canonical_entry(sci_str)
            if sci_entry is not None and sci_entry["species_id"] != entry["species_id"]:
                # Allow genus-level common name (e.g. "Citrus" / "Citrus spp.") refined by a same-genus species ("Citrus sinensis")
                if entry["scientific_name"].endswith("spp.") and sci_entry["genus"].lower() == entry["genus"].lower():
                    entry = sci_entry
                else:
                    return (
                        False,
                        f"Taxonomic conflict: '{entry['common_name']}' ({entry['scientific_name']}) conflicts with scientific name '{sci_str}'.",
                    )
            sci_genus = sci_str.split()[0].lower() if sci_str.split() else ""
            if sci_genus and re.match(r"^[a-z]+$", sci_genus) and sci_genus != entry["genus"].lower():
                return (
                    False,
                    f"Genus conflict: '{entry['common_name']}' belongs to genus {entry['genus']}, not '{sci_str.split()[0]}'.",
                )

        if genus and str(genus).strip().lower() not in _UNKNOWN_LABELS:
            if str(genus).strip().lower() != entry["genus"].lower():
                return False, f"Genus conflict: expected {entry['genus']}, got {genus}."

        if family and str(family).strip().lower() not in _UNKNOWN_LABELS:
            fam_clean = str(family).strip().lower()
            if fam_clean.endswith("aceae") and fam_clean != entry["family"].lower():
                return False, f"Family conflict: expected {entry['family']}, got {family}."

        return True, _to_public_profile(entry)

    # Non-catalogued single species (e.g. rare ornamental returned cleanly by Vision)
    if sci_meaningful:
        sci_entry = lookup_canonical_entry(sci_str)
        if sci_entry is not None:
            return (
                False,
                f"Common name '{c_str}' conflicts with known scientific name '{sci_str}' ({sci_entry['common_name']}).",
            )
    inferred_genus = sci_str.split()[0] if (sci_meaningful and sci_str.split()) else (genus or "Unconfirmed")
    return True, {
        "species_id": re.sub(r"[^a-z0-9]+", "_", c_str.lower()).strip("_") or "uncatalogued",
        "common_name": c_str,
        "scientific_name": sci_str if sci_meaningful else "Unconfirmed",
        "genus": inferred_genus,
        "family": str(family).strip() if (family and str(family).strip().lower() not in _UNKNOWN_LABELS) else "Unconfirmed",
        "category": str(category).strip() if (category and str(category).strip().lower() not in _UNKNOWN_LABELS) else "Plant Specimen",
    }


def _candidate_entry_from_signal(source: str, name: str, confidence=None, uncertainty: str = None) -> dict:
    """Formats a single model prediction candidate with its own consistent taxonomy."""
    entry = lookup_canonical_entry(name)
    if entry is None and not is_plausible_species_label(name):
        return None
    prof = _to_public_profile(entry) if entry else {
        "species_id": re.sub(r"[^a-z0-9]+", "_", str(name or "").lower()).strip("_") or "unknown",
        "common_name": str(name or "Unknown").strip(),
        "scientific_name": "Unconfirmed",
        "genus": "Unconfirmed",
        "family": "Unconfirmed",
        "category": "Plant Specimen",
    }
    return {
        "source": source,
        **prof,
        "confidence": round(float(confidence), 4) if confidence is not None else None,
        "uncertainty": uncertainty,
    }


def _build_alternatives(cnn_host, cnn_conf, vision, v2_sp, v2_conf, extra_vision_cands=None) -> list:
    """Collects distinct candidate predictions for manual verification display without merging them."""
    alts = []
    seen = set()

    def _add(item):
        if not item:
            return
        key = (item.get("source"), item.get("species_id"), item.get("common_name"))
        if key not in seen and item.get("common_name") not in (None, "", "Background", "Unknown", "Unknown Plant", "N/A"):
            seen.add(key)
            alts.append(item)

    if extra_vision_cands:
        for cand in extra_vision_cands:
            if not is_plausible_species_label(cand.get("common_name")):
                continue
            _add({
                "source": "Gemini Vision",
                **cand,
                "confidence": None,
                "uncertainty": (vision or {}).get("identification_uncertainty"),
            })
    elif vision is not None:
        v_raw = vision.get("plant_common_name")
        if str(v_raw or "").strip().lower() not in _UNKNOWN_LABELS:
            _add(_candidate_entry_from_signal(
                "Gemini Vision", v_raw, None, vision.get("identification_uncertainty")
            ))

    if cnn_host and cnn_host not in ("Background", "Uncertain", "No Plant"):
        _add(_candidate_entry_from_signal("MobileNetV3 CNN", cnn_host, cnn_conf))

    if v2_sp and v2_sp not in ("Background",):
        _add(_candidate_entry_from_signal("FloraScan-v2 CNN", v2_sp, v2_conf))

    return alts


def _make_resolution_result(
    status: str,
    resolved_profile,
    cnn_block: dict,
    v2_block,
    gemini_block,
    agreement: bool,
    reason: str,
    disease_analysis_allowed: bool,
    alternative_predictions: list = None,
    requires_manual_verification: bool = None,
    fusion_details: dict = None,
) -> dict:
    """Constructs the unified species resolution contract preserving backward compatibility and canonical taxonomy."""
    if status in ("uncertain", "invalid_image"):
        resolved_profile = None
        disease_analysis_allowed = False
    if status == "verified":
        assert resolved_profile is not None and isinstance(resolved_profile, dict), (
            "Invariant violation: identification_status='verified' requires non-null resolved_species."
        )

    manual_req = (
        bool(requires_manual_verification)
        if requires_manual_verification is not None
        else (status in ("uncertain", "invalid_image"))
    )
    resolved_name = resolved_profile["common_name"] if resolved_profile else None
    sp_status_map = {
        "verified": "CONFIRMED",
        "unsupported": "CONFIRMED" if (not manual_req and gemini_block is not None and agreement) else "PROBABLE",
        "probable": "PROBABLE",
        "uncertain": "UNCERTAIN",
        "invalid_image": "INVALID",
    }
    species_status = sp_status_map.get(status, "UNCERTAIN")

    fd = fusion_details or {}
    caps = get_species_capabilities(resolved_name) if resolved_name else None
    return {
        "status": status,
        "identification_status": status,
        "species_status": species_status,
        "resolved_species": resolved_name,
        "resolved_species_profile": resolved_profile,
        "canonical_species": resolved_profile,
        "capabilities": caps,
        "alternative_predictions": list(alternative_predictions or []),
        "species_candidates": fd.get("species_candidates") or list(alternative_predictions or []),
        "model_evidence": fd.get("model_evidence") or {
            "mobilenetv3_v1": cnn_block,
            "florascan_v2": v2_block,
            "visual_ai": gemini_block,
        },
        "compatibility": fd.get("compatibility"),
        "fused_confidence": fd.get("fused_confidence"),
        "requires_manual_verification": manual_req,
        "taxonomy_verified": resolved_profile is not None,
        "cnn_prediction": cnn_block,
        "v2_prediction": v2_block,
        "gemini_prediction": gemini_block,
        "agreement": agreement,
        "reason": reason,
        "disease_analysis_allowed": disease_analysis_allowed,
    }


def _resolve_single_canonical_entry(name: str):
    e = lookup_canonical_entry(name)
    if e is not None:
        return e
    cands, is_multi = parse_candidate_species(name)
    if not is_multi and len(cands) == 1:
        return lookup_canonical_entry(cands[0]["common_name"]) or cands[0]
    return None


def _alt_probe_in_dist(v2_probe: dict) -> bool:
    if not (v2_probe and v2_probe.get("is_alt_backbone")):
        return False
    if v2_probe.get("is_ood"):
        return False
    if v2_probe.get("species") in (None, "Background"):
        return False
    cos = float(v2_probe.get("cosine_similarity") or 0.0)
    thr = float(v2_probe.get("ood_threshold") or 0.0)
    return cos >= thr


def _alt_species_canonical_set(v2_probe: dict, key: str) -> set:
    out = set()
    for raw in (v2_probe or {}).get(key) or []:
        e = _resolve_single_canonical_entry(str(raw))
        out.add(e["common_name"] if e else str(raw).strip())
    return out


def _alt_has_disease_labels(name: str, v2_probe: dict) -> bool:
    if not (v2_probe and v2_probe.get("is_alt_backbone")):
        return False
    if not v2_probe.get("disease_species"):
        return bool(v2_probe.get("has_trained_diseases", False))
    e = _resolve_single_canonical_entry(name)
    canon = e["common_name"] if e else str(name or "").strip()
    return canon in _alt_species_canonical_set(v2_probe, "disease_species")


def _alt_is_trained_species(name: str, v2_probe: dict) -> bool:
    if not (v2_probe and v2_probe.get("is_alt_backbone")):
        return False
    if not v2_probe.get("trained_species"):
        return False
    e = _resolve_single_canonical_entry(name)
    canon = e["common_name"] if e else str(name or "").strip()
    return canon in _alt_species_canonical_set(v2_probe, "trained_species")


def _compute_multimodel_fusion(
    top_hosts: list,
    host_probs: dict,
    v2_probe: dict,
    vision: dict,
    matched_host: str,
    morphology: dict = None,
    lesion_metrics: dict = None,
) -> dict:
    """
    Combines Top-K v2 multi-task species/disease predictions, controlled v1 CNN host probs,
    qualitative Gemini visual evidence, and botanical species-disease compatibility without
    blindly averaging incompatible scales or letting uncorroborated v1 Rose bias dominate field leaves.
    """
    from compatibility_engine import compute_species_disease_compatibility, build_species_disease_catalog

    cnn_host = top_hosts[0]["host"] if top_hosts else "Background"
    cnn_conf = float(top_hosts[0]["confidence"]) if top_hosts else 0.0

    v2_sp_list = list((v2_probe or {}).get("top_species") or [])
    if not v2_sp_list and v2_probe and v2_probe.get("species"):
        v2_sp_list = [{"species": v2_probe["species"], "confidence": v2_probe.get("species_confidence", 0.0)}]
    v2_probs_map = {}
    for item in v2_sp_list:
        raw_sp = item.get("species")
        if raw_sp in (None, "Background"):
            continue
        e_v2 = _resolve_single_canonical_entry(str(raw_sp))
        norm_sp = e_v2["common_name"] if e_v2 else str(raw_sp).strip()
        v2_probs_map[norm_sp] = max(v2_probs_map.get(norm_sp, 0.0), float(item["confidence"]))

    v2_dis_list = list((v2_probe or {}).get("top_diseases") or [])
    if not v2_dis_list and v2_probe and v2_probe.get("disease_raw"):
        v2_dis_list = [{"raw_label": v2_probe["disease_raw"], "confidence": v2_probe.get("disease_confidence", 0.0), "source": "FloraScan-v2 CNN"}]

    v2_cos = float((v2_probe or {}).get("cosine_similarity") or 0.0)
    v2_thr = float((v2_probe or {}).get("ood_threshold") or 0.458)
    v2_in_dist = bool(v2_probe and v2_cos >= v2_thr)
    is_alt = bool(v2_probe and v2_probe.get("is_alt_backbone"))
    alt_in_dist = _alt_probe_in_dist(v2_probe)

    vis_cands = []
    if vision is not None:
        v_primary = str(vision.get("plant_common_name") or "").strip()
        if v_primary.lower() not in _UNKNOWN_LABELS and not vision.get("is_multi_candidate_conflict"):
            e = lookup_canonical_entry(v_primary)
            if e or is_plausible_species_label(v_primary):
                cname = e["common_name"] if e else v_primary
                vis_cands.append((cname, vision.get("identification_uncertainty", "moderate"), False))
        for sc in (vision.get("suspected_candidates") or []):
            sc_name = sc.get("common_name")
            if sc_name and is_plausible_species_label(sc_name) and not any(x[0] == sc_name for x in vis_cands):
                vis_cands.append((sc_name, "high", True))
    vis_primary_name = vis_cands[0][0] if vis_cands else None

    # Identify studio-only v1 Rose shortcut: v1 predicts Rose on real-world image, while neither v2 Top-3 nor Vision sees Rose
    v2_top3_names = {s for s, _ in sorted(v2_probs_map.items(), key=lambda kv: -kv[1])[:3]}
    v1_rose_uncorroborated = bool(
        v2_probe is not None
        and cnn_host == "Rose"
        and "Rose" not in v2_top3_names
        and vis_primary_name != "Rose"
    )

    candidate_names = []
    for s in ([matched_host] + [x[0] for x in vis_cands] + list(v2_probs_map.keys())[:4] + [h["host"] for h in (top_hosts or [])[:2]]):
        if not s or s in ("Background", "Uncertain", "No Plant", "Uncertain Plant"):
            continue
        e = _resolve_single_canonical_entry(s)
        canon = e["common_name"] if e else s
        if canon not in candidate_names:
            candidate_names.append(canon)

    dis_catalog = build_species_disease_catalog()
    disease_ev = list(v2_dis_list)
    if vision is not None:
        for cond in (vision.get("possible_conditions") or [])[:3]:
            disease_ev.append({"raw_label": cond, "confidence": None, "source": "Visual AI"})

    scored = []
    for sp in candidate_names:
        v1_p = float((host_probs or {}).get(sp, 0.0))
        v2_p = float(v2_probs_map.get(sp, 0.0))
        vis_match = next((x for x in vis_cands if x[0] == sp), None)

        if is_alt and alt_in_dist:
            w_v2 = 0.78 * v2_p
            if sp in v2_top3_names and v2_p >= 0.12:
                w_v2 += 0.08
            if sp == "Rose" and v1_rose_uncorroborated:
                w_v1 = 0.03 * v1_p
            else:
                w_v1 = 0.07 * v1_p
        else:
            w_v2 = (0.48 * v2_p) if v2_in_dist else (0.28 * v2_p)
            if sp in v2_top3_names and v2_p >= 0.12:
                w_v2 += 0.06

            if sp == "Rose" and v1_rose_uncorroborated:
                w_v1 = 0.10 * v1_p
            else:
                w_v1 = 0.36 * v1_p

        if vis_match:
            unc_lvl, is_susp = vis_match[1], vis_match[2]
            w_vis = 0.20 if is_susp else (0.40 if unc_lvl == "low" else (0.34 if unc_lvl == "moderate" else 0.20))
        else:
            w_vis = 0.0

        comp = compute_species_disease_compatibility(
            sp,
            disease_ev,
            visual_symptoms=(vision or {}).get("visual_symptoms"),
            morphology=morphology,
            lesion_metrics=lesion_metrics,
            catalog=dis_catalog,
        )
        # Compatibility provides bounded supporting evidence ONLY if at least one vision/CNN model proposed species
        has_base = (v2_p >= 0.08) or (v1_p >= 0.15) or bool(vis_match)
        w_comp = (0.16 * comp["compatibility_score"]) if (has_base and len(comp["compatible_diseases"]) > 0) else 0.0

        total_score = round(min(0.99, w_v2 + w_v1 + w_vis + w_comp), 4)
        e = lookup_canonical_entry(sp)
        prof = _to_public_profile(e) if e else {
            "species_id": sp.lower().replace(" ", "_"),
            "common_name": sp,
            "scientific_name": "Unconfirmed",
            "genus": "Unconfirmed",
            "family": "Unconfirmed",
            "category": "Plant Specimen",
        }
        sources = []
        if v1_p >= 0.15:
            sources.append({"source": "MobileNetV3 CNN (v1)", "probability": round(v1_p, 4), "discounted": bool(sp == "Rose" and v1_rose_uncorroborated)})
        if v2_p >= 0.05:
            sources.append({"source": "FloraScan-v2 CNN", "probability": round(v2_p, 4), "in_distribution": v2_in_dist})
        if vis_match:
            sources.append({"source": "Visual AI", "uncertainty": vis_match[1], "suspected_only": vis_match[2]})

        scored.append({
            **prof,
            "fused_score": total_score,
            "v1_prob": round(v1_p, 4),
            "v2_prob": round(v2_p, 4),
            "vision_supported": bool(vis_match),
            "compatibility": comp,
            "sources": sources,
        })

    scored.sort(key=lambda item: item["fused_score"], reverse=True)
    return {
        "species_candidates": scored[:5],
        "v1_rose_uncorroborated": v1_rose_uncorroborated,
        "v2_top_species": v2_sp_list[:5],
        "v2_top_diseases": v2_dis_list[:5],
        "v2_in_dist": v2_in_dist,
    }


def resolve_species(
    quality_valid: bool,
    leaf_detected: bool,
    top_hosts: list,
    host_probs: dict,
    vision: dict = None,
    matched_host: str = None,
    v2_probe: dict = None,
    is_ood: bool = False,
    user_override: bool = False,
    user_host: str = None,
    morphology: dict = None,
    lesion_metrics: dict = None,
) -> dict:
    """
    Resolves species across available signals using calibrated Top-K CNN features,
    visual observation evidence, and species-disease compatibility.
    Statuses: verified (CONFIRMED) | probable (PROBABLE) | uncertain (UNCERTAIN) | unsupported | invalid_image (INVALID)
    """
    cnn_host = top_hosts[0]["host"] if top_hosts else "Background"
    cnn_conf = round(float(top_hosts[0]["confidence"]), 4) if top_hosts else 0.0
    matched_marginal = round(float((host_probs or {}).get(matched_host, 0.0)), 4) if matched_host else None

    cnn_block = {
        "species": cnn_host,
        "confidence": cnn_conf,
        "matched_host_confidence": matched_marginal,
    }
    v2_sp = v2_probe.get("species") if v2_probe else None
    v2_conf = round(float(v2_probe.get("species_confidence", 0.0)), 4) if v2_probe else None
    v2_cos = round(float(v2_probe.get("cosine_similarity", 0.0)), 4) if v2_probe else None
    v2_thr = float(v2_probe.get("ood_threshold", 0.458)) if v2_probe else 0.458
    v2_reliable = bool(v2_probe and v2_sp not in (None, "Background") and (v2_cos or 0.0) >= v2_thr)

    v2_block = (
        {
            "species": v2_sp,
            "confidence": v2_conf,
            "cosine_similarity": v2_cos,
            "top_species": (v2_probe or {}).get("top_species", []),
            "top_diseases": (v2_probe or {}).get("top_diseases", []),
        }
        if v2_probe
        else None
    )
    gemini_block = (
        {
            "species": vision.get("plant_common_name"),
            "scientific_name": vision.get("plant_scientific_name"),
            "family": vision.get("plant_family") or vision.get("plant_category"),
            "uncertainty": vision.get("identification_uncertainty"),
            "suspected_candidates": vision.get("suspected_candidates", []),
            "confidence": None,
        }
        if vision is not None
        else None
    )

    fusion = _compute_multimodel_fusion(
        top_hosts=top_hosts,
        host_probs=host_probs,
        v2_probe=v2_probe,
        vision=vision,
        matched_host=matched_host,
        morphology=morphology,
        lesion_metrics=lesion_metrics,
    )
    fusion_meta = {
        "species_candidates": fusion["species_candidates"],
        "model_evidence": {
            "mobilenetv3_v1": {**cnn_block, "rose_shortcut_discounted": fusion["v1_rose_uncorroborated"]},
            "florascan_v2": {**(v2_block or {}), "in_distribution": fusion["v2_in_dist"]},
            "visual_ai": gemini_block,
        },
        "compatibility": fusion["species_candidates"][0]["compatibility"] if fusion["species_candidates"] else None,
        "fused_confidence": fusion["species_candidates"][0]["fused_score"] if fusion["species_candidates"] else None,
    }

    if not quality_valid:
        return _make_resolution_result(
            "invalid_image", None, cnn_block, v2_block, gemini_block,
            False, "Image quality is insufficient for reliable plant species identification.",
            False, [], requires_manual_verification=True,
        )

    if is_ood or (vision is not None and (vision.get("plant_detected") == "no" or vision.get("image_content_type") == "non_plant")):
        return _make_resolution_result(
            "invalid_image", None, cnn_block, v2_block, gemini_block,
            False, "No identifiable plant leaf or plant structure detected in uploaded image.",
            False, [], requires_manual_verification=False,
        )

    if user_override and user_host:
        ok, prof_or_err = validate_canonical_identity(user_host)
        if ok:
            return _make_resolution_result(
                "verified", prof_or_err, cnn_block, v2_block, gemini_block,
                True, f"User confirmed host plant species as {prof_or_err['common_name']}.",
                True, [], requires_manual_verification=False,
            )

    if vision is not None:
        v_name = str(vision.get("plant_common_name") or "").strip()
        v_sci = str(vision.get("plant_scientific_name") or "").strip()
        v_cands, is_multi = parse_candidate_species(v_name, v_sci)

        if is_multi:
            alts = _build_alternatives(cnn_host, cnn_conf, vision, v2_sp, v2_conf, extra_vision_cands=v_cands)
            cand_names = " vs ".join(c["common_name"] for c in v_cands)
            return _make_resolution_result(
                "uncertain", None, cnn_block, v2_block, gemini_block,
                False,
                f"Multiple competing species candidates returned ({cand_names}); manual verification required instead of merging.",
                False, alts, requires_manual_verification=True, fusion_details=fusion_meta,
            )

        v_unknown = (
            vision.get("plant_detected") != "yes"
            or vision.get("image_content_type") in ("multiple_plants", "uncertain")
            or vision.get("identification_uncertainty") == "high"
            or v_name.lower() in _UNKNOWN_LABELS
        )
        if v_unknown:
            # When Gemini names a valid single species-only crop (e.g. Neem, Hibiscus, Guava)
            # with high uncertainty (detached hand-held leaf), preserve it as 'unsupported' unless
            # multi-domain v1.2 CNN strongly contradicts on another species (v1 6-crop guesses are ignored).
            if (
                vision.get("plant_detected") == "yes"
                and vision.get("image_content_type") not in ("multiple_plants", "uncertain")
                and v_name.lower() not in _UNKNOWN_LABELS
            ):
                v_check_u = v_cands[0]["common_name"] if len(v_cands) == 1 else v_name
                tax_u, prof_u = validate_canonical_identity(
                    common_name=v_check_u,
                    scientific_name=v_sci,
                    genus=vision.get("plant_genus"),
                    family=vision.get("plant_family"),
                    category=vision.get("plant_category"),
                )
                if tax_u and isinstance(prof_u, dict):
                    u_caps = get_species_capabilities(prof_u["common_name"])
                    v2_c_entry = _resolve_single_canonical_entry(v2_sp) if v2_sp else None
                    v2_c_name = v2_c_entry["common_name"] if v2_c_entry else v2_sp
                    v2_strong_conflict = bool(
                        v2_reliable
                        and v2_c_name != prof_u["common_name"]
                        and (v2_conf or 0.0) >= 0.65
                    )
                    if not u_caps.get("disease_identification") and not v2_strong_conflict:
                        return _make_resolution_result(
                            "unsupported", prof_u, cnn_block, v2_block, gemini_block,
                            bool(v2_reliable and v2_c_name == prof_u["common_name"]),
                            f"Visual inspection indicated {prof_u['common_name']} (high uncertainty, detached leaf); species supports botanical identification only.",
                            False, _build_alternatives(cnn_host, cnn_conf, vision, v2_sp, v2_conf),
                            requires_manual_verification=True, fusion_details=fusion_meta,
                        )
            cands_fused = fusion["species_candidates"]
            if (
                vision.get("plant_detected") == "yes"
                and vision.get("image_content_type") not in ("multiple_plants", "uncertain")
                and not vision.get("is_multi_candidate_conflict")
                and len(cands_fused) >= 1
            ):
                top1 = cands_fused[0]
                top2_score = cands_fused[1]["fused_score"] if len(cands_fused) > 1 else 0.0
                margin = round(top1["fused_score"] - top2_score, 4)
                comp_ok = (top1["compatibility"]["compatibility_score"] >= 0.55) if top1.get("compatibility") else False
                entry_f = lookup_canonical_entry(top1["common_name"])
                f_caps = get_species_capabilities(entry_f["common_name"] if entry_f else top1["common_name"])
                sp_only_rescue = (
                    not f_caps.get("disease_identification")
                    and v2_reliable
                    and top1["v2_prob"] >= 0.36
                    and margin >= 0.12
                )
                if sp_only_rescue or (
                    top1["fused_score"] >= 0.44
                    and margin >= 0.08
                    and (top1["v2_prob"] >= 0.12 or (top1["vision_supported"] and comp_ok))
                    and comp_ok
                ):
                    ok_f, f_prof = validate_canonical_identity(top1["common_name"])
                    if ok_f:
                        entry_f = lookup_canonical_entry(f_prof["common_name"])
                        sup_host = entry_f.get("supported_host") if entry_f else None
                        f_caps = get_species_capabilities(f_prof["common_name"])
                        dis_ok = bool(sup_host or f_caps.get("disease_identification"))
                        return _make_resolution_result(
                            "probable" if dis_ok else "unsupported",
                            f_prof, cnn_block, v2_block, gemini_block,
                            False,
                            (
                                f"Multi-model evidence favors {f_prof['common_name']} "
                                f"(fused={top1['fused_score']:.2f}, v2={top1['v2_prob']*100:.1f}%, compat={top1['compatibility']['compatibility_score']:.2f}) "
                                f"despite visual uncertainty."
                            ),
                            bool(dis_ok and vision.get("image_content_type") == "leaf"),
                            _build_alternatives(cnn_host, cnn_conf, vision, v2_sp, v2_conf),
                            requires_manual_verification=True,
                            fusion_details=fusion_meta,
                        )
            alts = _build_alternatives(cnn_host, cnn_conf, vision, v2_sp, v2_conf)
            return _make_resolution_result(
                "uncertain", None, cnn_block, v2_block, gemini_block,
                False, "Both visual inspection and offline models lack sufficient certainty to confirm plant species.",
                False, alts, requires_manual_verification=True, fusion_details=fusion_meta,
            )

        # Canonical consistency check on single Vision candidate (reject e.g. 'Rose' + 'Malus domestica')
        v_check_name = v_cands[0]["common_name"] if len(v_cands) == 1 else v_name
        tax_ok, v_prof_or_err = validate_canonical_identity(
            common_name=v_check_name,
            scientific_name=v_sci,
            genus=vision.get("plant_genus"),
            family=vision.get("plant_family"),
            category=vision.get("plant_category"),
        )
        if not tax_ok:
            alts = _build_alternatives(cnn_host, cnn_conf, vision, v2_sp, v2_conf)
            return _make_resolution_result(
                "uncertain", None, cnn_block, v2_block, gemini_block,
                False, v_prof_or_err,
                False, alts, requires_manual_verification=True, fusion_details=fusion_meta,
            )
        vision_profile = v_prof_or_err

        # Preserve specific Citrus species (e.g. Lemon/Orange) unless only generic Citrus was given;
        # matched_host maps supported hosts to the 6 disease classifier buckets without collapsing distinct identities.
        if not matched_host:
            v_caps = get_species_capabilities(vision_profile["common_name"])
            if not v_caps.get("disease_identification"):
                alts = _build_alternatives(cnn_host, cnn_conf, vision, v2_sp, v2_conf)
                return _make_resolution_result(
                    "unsupported", vision_profile, cnn_block, v2_block, gemini_block,
                    cnn_host in ("Background", vision_profile["common_name"]),
                    f"{vision_profile['common_name']} is outside the trained disease-classification species catalog.",
                    False, alts, requires_manual_verification=False,
                )

            if not vision.get("suitable_for_disease_diagnosis"):
                st_nonleaf = "verified" if vision.get("identification_uncertainty") == "low" else "probable"
                return _make_resolution_result(
                    st_nonleaf, vision_profile, cnn_block, v2_block, gemini_block,
                    bool(v2_reliable and (_resolve_single_canonical_entry(v2_sp) or {}).get("common_name") == vision_profile["common_name"]),
                    "Plant species identified from non-leaf organ; close-up leaf photo required for disease analysis.",
                    False, _build_alternatives(cnn_host, cnn_conf, vision, v2_sp, v2_conf),
                    requires_manual_verification=False,
                )

            v2_canon_entry = _resolve_single_canonical_entry(v2_sp) if v2_sp else None
            v2_canon = v2_canon_entry["common_name"] if v2_canon_entry else v2_sp
            if v2_reliable and v2_canon == vision_profile["common_name"] and (v2_conf or 0.0) >= 0.30:
                st_v11 = "verified" if (v2_conf or 0.0) >= 0.65 else "probable"
                return _make_resolution_result(
                    st_v11, vision_profile, cnn_block, v2_block, gemini_block,
                    True,
                    f"Gemini Vision and FloraScan EfficientNet-B0 v1.2 agree on {vision_profile['common_name']}.",
                    True, [], requires_manual_verification=False, fusion_details=fusion_meta,
                )

            if (
                v2_reliable
                and v2_canon != vision_profile["common_name"]
                and (v2_conf or 0.0) >= 0.65
                and vision.get("identification_uncertainty") != "low"
            ):
                alts = _build_alternatives(cnn_host, cnn_conf, vision, v2_sp, v2_conf)
                return _make_resolution_result(
                    "uncertain", None, cnn_block, v2_block, gemini_block,
                    False,
                    f"Unresolved species disagreement: Gemini Vision suggested {vision_profile['common_name']}, whereas EfficientNet-B0 predicted {v2_sp} ({(v2_conf or 0)*100:.1f}%).",
                    False, alts, requires_manual_verification=True, fusion_details=fusion_meta,
                )

            return _make_resolution_result(
                "probable", vision_profile, cnn_block, v2_block, gemini_block,
                bool(v2_canon == vision_profile["common_name"]),
                f"Identified {vision_profile['common_name']} via visual analysis; disease routing enabled on the 37-species EfficientNet-B0 disease head.",
                True, _build_alternatives(cnn_host, cnn_conf, vision, v2_sp, v2_conf),
                requires_manual_verification=False, fusion_details=fusion_meta,
            )

        host_entry = lookup_canonical_entry(matched_host)
        target_profile = (
            vision_profile
            if vision_profile["species_id"] in ("orange", "lemon", "lime", "citrus") and matched_host == "Citrus"
            else (_to_public_profile(host_entry) if host_entry else vision_profile)
        )

        # Non-leaf views (tree, flower, fruit) -> species known, disease classification disallowed
        if not vision.get("suitable_for_disease_diagnosis"):
            status = "verified" if vision.get("identification_uncertainty") == "low" else "probable"
            return _make_resolution_result(
                status, target_profile, cnn_block, v2_block, gemini_block,
                cnn_host == matched_host,
                "Plant species identified from non-leaf organ; close-up leaf photo required for disease analysis.",
                False, _build_alternatives(cnn_host, cnn_conf, vision, v2_sp, v2_conf),
                requires_manual_verification=False,
            )

        # CASE A: Vision & v1 CNN agree on exact supported species
        if cnn_host == matched_host:
            return _make_resolution_result(
                "verified", target_profile, cnn_block, v2_block, gemini_block,
                True, f"Gemini Vision and MobileNetV3 CNN agree on {target_profile['common_name']}.",
                True, [], requires_manual_verification=False,
            )

        # CASE B: Vision disagrees with v1 CNN (never treat shared botanical family as agreement!)
        if matched_marginal is not None and matched_marginal >= 0.35:
            return _make_resolution_result(
                "probable", target_profile, cnn_block, v2_block, gemini_block,
                False,
                f"Minor split between {cnn_host} and {matched_host} ({matched_marginal*100:.1f}% marginal support); resolved to Vision host {target_profile['common_name']}.",
                True, _build_alternatives(cnn_host, cnn_conf, vision, v2_sp, v2_conf),
                requires_manual_verification=False,
            )

        if v2_reliable and v2_sp == matched_host and (v2_conf or 0.0) >= 0.30:
            return _make_resolution_result(
                "probable", target_profile, cnn_block, v2_block, gemini_block,
                False,
                (
                    f"Resolved to {target_profile['common_name']}: Gemini Vision and multi-domain FloraScan-v2 CNN "
                    f"({(v2_conf or 0)*100:.1f}%, cos={v2_cos:.2f}) corroborate {target_profile['common_name']} against studio-biased v1 guess ({cnn_host})."
                ),
                True, _build_alternatives(cnn_host, cnn_conf, vision, v2_sp, v2_conf),
                requires_manual_verification=False,
                fusion_details=fusion_meta,
            )

        # Top-K v2 + Species-Disease Compatibility fusion when v2 is active and v1 Rose shortcut is uncorroborated
        if v2_probe is not None and fusion["species_candidates"]:
            t_cand = next((c for c in fusion["species_candidates"] if c["common_name"] == target_profile["common_name"]), None)
            if t_cand and fusion["species_candidates"][0]["common_name"] == target_profile["common_name"]:
                second_sc = fusion["species_candidates"][1]["fused_score"] if len(fusion["species_candidates"]) > 1 else 0.0
                f_margin = t_cand["fused_score"] - second_sc
                comp_s = t_cand["compatibility"]["compatibility_score"] if t_cand.get("compatibility") else 0.0
                if t_cand["fused_score"] >= 0.48 and f_margin >= 0.08 and (t_cand["v2_prob"] >= 0.12 or (fusion["v1_rose_uncorroborated"] and comp_s >= 0.60)):
                    return _make_resolution_result(
                        "probable", target_profile, cnn_block, v2_block, gemini_block,
                        False,
                        (
                            f"Resolved to {target_profile['common_name']} via multi-model fusion "
                            f"(Visual AI + Top-K FloraScan-v2 {t_cand['v2_prob']*100:.1f}% + symptom compatibility {comp_s:.2f}) "
                            f"overriding uncorroborated v1 guess ({cnn_host} {cnn_conf*100:.1f}%)."
                        ),
                        True, _build_alternatives(cnn_host, cnn_conf, vision, v2_sp, v2_conf),
                        requires_manual_verification=True,
                        fusion_details=fusion_meta,
                    )

        alts = _build_alternatives(cnn_host, cnn_conf, vision, v2_sp, v2_conf)
        return _make_resolution_result(
            "uncertain", None, cnn_block, v2_block, gemini_block,
            False,
            f"Unresolved species disagreement: Gemini Vision identified {vision_profile['common_name']}, whereas offline CNN predicted {cnn_host} ({cnn_conf*100:.1f}% vs {(matched_marginal or 0)*100:.1f}%).",
            False, alts, requires_manual_verification=True, fusion_details=fusion_meta,
        )

    # CASE C: Vision unavailable — offline validation only
    v2_top_list = (v2_probe or {}).get("top_species") or []
    v2_margin = (
        float(v2_top_list[0].get("confidence") or 0.0) - float(v2_top_list[1].get("confidence") or 0.0)
        if len(v2_top_list) >= 2
        else float(v2_conf or 0.0)
    )
    sp_caps_off = get_species_capabilities(v2_sp) if (v2_sp and v2_sp != "Background") else {}
    v2_has_dis = bool(sp_caps_off.get("disease_identification"))
    v2_margin_ok = (v2_margin >= 0.14) if (v2_sp == "Cherry" or not v2_has_dis) else (v2_margin >= 0.06 or (v2_conf or 0.0) >= 0.55)
    v2_sp_only_ok = bool(
        not v2_has_dis
        and (((v2_conf or 0.0) >= 0.40 and v2_margin >= 0.14) or ((v2_conf or 0.0) >= 0.34 and v2_margin >= 0.20))
    )
    v2_strong_unseen = bool(
        v2_reliable
        and v2_probe
        and not v2_probe.get("is_v1_disease_host")
        and v2_margin_ok
        and (v2_sp_only_ok or (v2_conf or 0.0) >= 0.55 or ((v2_conf or 0.0) >= 0.42 and cnn_conf < 0.85))
    )
    if v2_strong_unseen:
        ok, prof = validate_canonical_identity(v2_sp)
        if ok:
            if v2_has_dis:
                st_off = "verified" if ((v2_conf or 0.0) >= 0.72 and v2_margin >= 0.14) else "probable"
                return _make_resolution_result(
                    st_off, prof, cnn_block, v2_block, None,
                    True,
                    f"FloraScan EfficientNet-B0 v1.2 identified {prof['common_name']} ({(v2_conf or 0)*100:.1f}%, cos={v2_cos:.2f}) with trained disease support.",
                    True, _build_alternatives(cnn_host, cnn_conf, None, v2_sp, v2_conf),
                    requires_manual_verification=False, fusion_details=fusion_meta,
                )
            return _make_resolution_result(
                "unsupported", prof, cnn_block, v2_block, None,
                False,
                f"FloraScan identified {prof['common_name']} ({(v2_conf or 0)*100:.1f}%), which supports species identification only without trained disease labels.",
                False, _build_alternatives(cnn_host, cnn_conf, None, v2_sp, v2_conf),
                requires_manual_verification=False, fusion_details=fusion_meta,
            )

    if v2_reliable and (v2_probe or {}).get("is_v1_disease_host") and (v2_conf or 0.0) >= 0.55 and v2_sp != cnn_host and v2_margin >= 0.10:
        ok, prof = validate_canonical_identity(v2_sp)
        if ok:
            return _make_resolution_result(
                "probable", prof, cnn_block, v2_block, None,
                False,
                f"Multi-domain EfficientNet-B0 v1.2 identified {prof['common_name']} ({(v2_conf or 0)*100:.1f}%, cos={v2_cos:.2f}), resolving studio-biased v1 guess ({cnn_host}).",
                True, _build_alternatives(cnn_host, cnn_conf, None, v2_sp, v2_conf),
                requires_manual_verification=False, fusion_details=fusion_meta,
            )

    if cnn_host != "Background" and cnn_conf >= 0.75:
        if v2_reliable and v2_sp != cnn_host and ((v2_conf or 0.0) >= 0.45 or (v2_probe or {}).get("is_alt_backbone")):
            return _make_resolution_result(
                "uncertain", None, cnn_block, v2_block, None,
                False,
                f"Offline models disagree ({cnn_host} {cnn_conf*100:.1f}% vs v2 {v2_sp} {(v2_conf or 0)*100:.1f}%) and Gemini Vision is unavailable.",
                False, _build_alternatives(cnn_host, cnn_conf, None, v2_sp, v2_conf),
                requires_manual_verification=True, fusion_details=fusion_meta,
            )
        ok, prof = validate_canonical_identity(cnn_host)
        if ok:
            return _make_resolution_result(
                "probable", prof, cnn_block, v2_block, None,
                bool(not v2_reliable or v2_sp == cnn_host),
                f"Offline CNN host probability ({cnn_conf*100:.1f}%) meets validated >=75% acceptance criterion.",
                True, [], requires_manual_verification=False, fusion_details=fusion_meta,
            )

    if v2_reliable and (v2_conf or 0.0) >= 0.48 and v2_probe.get("is_v1_disease_host"):
        ok, prof = validate_canonical_identity(v2_sp)
        if ok:
            return _make_resolution_result(
                "probable", prof, cnn_block, v2_block, None,
                bool(v2_sp == cnn_host),
                f"Multi-domain FloraScan-v2 identified {prof['common_name']} ({(v2_conf or 0)*100:.1f}%, cos={v2_cos:.2f}) with offline validation.",
                True, _build_alternatives(cnn_host, cnn_conf, None, v2_sp, v2_conf),
                requires_manual_verification=True, fusion_details=fusion_meta,
            )

    return _make_resolution_result(
        "uncertain", None, cnn_block, v2_block, None,
        False, "Offline species confidence below validated threshold with Vision unavailable.",
        False, _build_alternatives(cnn_host, cnn_conf, None, v2_sp, v2_conf),
        requires_manual_verification=True, fusion_details=fusion_meta,
    )


def log_florascan_trace(
    img_dims: str,
    quality_valid: bool,
    leaf_detected: bool,
    seg_status: str,
    ckpt_id: str,
    top_predictions: list,
    sr: dict,
    disease_pred: str = None,
    report_type: str = "Partial report",
) -> None:
    """Emits structured Phase 8 [FLORASCAN] pipeline logs without exposing keys or raw image data."""
    cnn = sr.get("cnn_prediction") or {}
    gem = sr.get("gemini_prediction") or {}
    top5_str = [f"{p.get('class_key')}:{p.get('confidence_percent')}%" for p in (top_predictions or [])[:5]]
    lines = [
        f"[FLORASCAN] Image dims: {img_dims} | Preprocessing: RGB 224x224 ImageNet(mean=[0.485,0.456,0.406], std=[0.229,0.224,0.225])",
        f"[FLORASCAN] Image validation: {'PASSED' if quality_valid else 'FAILED'}",
        f"[FLORASCAN] Leaf detection: {'PASSED' if leaf_detected else 'NOT_DETECTED'} | Segmentation: {seg_status}",
        f"[FLORASCAN] CNN checkpoint: VERIFIED ({ckpt_id})",
        f"[FLORASCAN] CNN top prediction: {cnn.get('species')} | confidence: {cnn.get('confidence')} | top5={top5_str}",
        f"[FLORASCAN] Gemini prediction: {gem.get('species') if gem else 'UNAVAILABLE'} (uncertainty={gem.get('uncertainty') if gem else 'n/a'})",
        f"[FLORASCAN] Model agreement: {str(bool(sr.get('agreement'))).upper()}",
        f"[FLORASCAN] Species resolution: {str(sr.get('status', 'uncertain')).upper()} (resolved={sr.get('resolved_species')})",
        f"[FLORASCAN] Disease diagnosis: {'ALLOWED (' + str(disease_pred) + ')' if sr.get('disease_analysis_allowed') and disease_pred else 'WITHHELD'}",
        f"[FLORASCAN] {report_type}: GENERATED",
    ]
    print("\n".join(lines), flush=True)
