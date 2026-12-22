"""
compatibility_engine.py - Scientifically Grounded Species-Disease Compatibility & Differential Validation

Validates botanical plausibility between candidate plant species, predicted foliar diseases,
and observable OpenCV/visual lesion morphology without forcing species identity from disease alone
or assuming every disease is strictly single-host.
"""

from recommendations import DISEASE_DB

# Verified multi-host pathogen relationships (common disease normalized keywords -> compatible hosts)
MULTI_HOST_PATHOLOGY = {
    "early blight": {"hosts": {"Tomato", "Potato"}, "pathogen": "Alternaria solani", "category": "Fungal", "patterns": {"concentric_rings", "circular_necrotic"}},
    "late blight": {"hosts": {"Tomato", "Potato"}, "pathogen": "Phytophthora infestans", "category": "Oomycete", "patterns": {"diffuse_rot", "circular_necrotic"}},
    "bacterial spot": {"hosts": {"Tomato", "Pepper", "Cherry", "Peach"}, "pathogen": "Xanthomonas spp.", "category": "Bacterial", "patterns": {"angular_vein_restricted", "circular_necrotic"}},
    "bacterial leaf spot": {"hosts": {"Tomato", "Pepper"}, "pathogen": "Xanthomonas spp.", "category": "Bacterial", "patterns": {"angular_vein_restricted", "circular_necrotic"}},
    "septoria leaf spot": {"hosts": {"Tomato"}, "pathogen": "Septoria lycopersici", "category": "Fungal", "patterns": {"circular_necrotic"}},
    "leaf mold": {"hosts": {"Tomato"}, "pathogen": "Passalora fulva", "category": "Fungal", "patterns": {"diffuse_rot", "circular_necrotic"}},
    "yellow leaf curl": {"hosts": {"Tomato"}, "pathogen": "Begomovirus (TYLCV)", "category": "Viral", "patterns": set()},
    "mosaic virus": {"hosts": {"Tomato", "Pepper", "Cucumber", "Tobacco", "Bean", "Squash", "Zucchini", "Apple"}, "pathogen": "Tobamovirus / Potyvirus", "category": "Viral", "patterns": set()},
    "black spot": {"hosts": {"Rose"}, "pathogen": "Diplocarpon rosae", "category": "Fungal", "patterns": {"feathery_fringed"}},
    "apple scab": {"hosts": {"Apple"}, "pathogen": "Venturia inaequalis", "category": "Fungal", "patterns": {"circular_necrotic", "diffuse_rot"}},
    "black rot": {"hosts": {"Apple", "Grape", "Cabbage"}, "pathogen": "Botryosphaeria obtusa / Guignardia bidwellii", "category": "Fungal", "patterns": {"circular_necrotic"}},
    "cedar apple rust": {"hosts": {"Apple"}, "pathogen": "Gymnosporangium juniperi-virginianae", "category": "Fungal", "patterns": {"circular_necrotic"}},
    "citrus greening": {"hosts": {"Citrus", "Orange", "Lemon", "Lime"}, "pathogen": "Candidatus Liberibacter asiaticus", "category": "Bacterial", "patterns": set()},
    "powdery mildew": {"hosts": {"Rose", "Apple", "Cucumber", "Squash", "Zucchini", "Grape", "Tomato", "Mango"}, "pathogen": "Erysiphales", "category": "Fungal", "patterns": set()},
    "downy mildew": {"hosts": {"Cucumber", "Grape", "Sweet Basil", "Broccoli", "Lettuce"}, "pathogen": "Peronosporaceae", "category": "Oomycete", "patterns": {"angular_vein_restricted"}},
    "cercospora": {"hosts": {"Brinjal / Eggplant", "Celery", "Pepper", "Bean", "Soybean"}, "pathogen": "Cercospora spp.", "category": "Fungal", "patterns": {"circular_necrotic"}},
    "alternaria": {"hosts": {"Cabbage", "Cauliflower", "Broccoli", "Tomato", "Potato", "Carrot"}, "pathogen": "Alternaria spp.", "category": "Fungal", "patterns": {"concentric_rings", "circular_necrotic"}},
    "anthracnose": {"hosts": {"Mango", "Bean", "Celery", "Strawberry", "Pepper", "Cucumber"}, "pathogen": "Colletotrichum spp.", "category": "Fungal", "patterns": {"circular_necrotic", "diffuse_rot"}},
    "bacterial canker": {"hosts": {"Mango", "Tomato", "Citrus"}, "pathogen": "Xanthomonas / Clavibacter spp.", "category": "Bacterial", "patterns": {"angular_vein_restricted", "circular_necrotic"}},
    "dieback": {"hosts": {"Mango", "Guava", "Citrus"}, "pathogen": "Lasiodiplodia / Colletotrichum spp.", "category": "Fungal", "patterns": {"diffuse_rot"}},
    "sooty mould": {"hosts": {"Mango", "Citrus", "Hibiscus", "Guava"}, "pathogen": "Capnodium / Meliola spp.", "category": "Fungal (Superficial)", "patterns": {"diffuse_rot"}},
    "leaf blight": {"hosts": {"Maize", "Rice", "Tomato", "Potato", "Garlic", "Onion"}, "pathogen": "Exserohilum / Alternaria / Magnaporthe", "category": "Fungal", "patterns": {"diffuse_rot", "concentric_rings"}},
    "leaf spot": {"hosts": {"Tomato", "Potato", "Pepper", "Apple", "Rose", "Cherry", "Strawberry", "Mango", "Neem", "Banana", "Bean", "Beet", "Brinjal / Eggplant", "Ginger", "Grape"}, "pathogen": "Cercospora / Alternaria / Septoria", "category": "Fungal", "patterns": {"circular_necrotic", "angular_vein_restricted"}},
    "rust": {"hosts": {"Apple", "Bean", "Blueberry", "Coffee", "Garlic", "Maize", "Soybean", "Rose"}, "pathogen": "Pucciniales / Hemileia", "category": "Fungal", "patterns": {"circular_necrotic"}},
    "sheath blight": {"hosts": {"Rice", "Ginger", "Maize"}, "pathogen": "Rhizoctonia solani", "category": "Fungal", "patterns": {"diffuse_rot"}},
    "healthy": {"hosts": None, "pathogen": None, "category": "Healthy", "patterns": {"none"}},
}


_CAPABILITY_CACHE = None


def _active_mapping_path() -> str:
    import json, os
    base_dir = os.path.dirname(os.path.abspath(__file__))
    cfg_path = os.path.join(base_dir, "leafvision_config.json")
    try:
        with open(cfg_path, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        arch = cfg.get("default_backbone", "efficientnet_b0")
        b_cfg = (cfg.get("available_backbones") or {}).get(arch, {})
        rel = b_cfg.get("class_mapping_path") or cfg.get("class_mapping_path") or "leafvision_class_mapping.json"
        cand = rel if os.path.isabs(rel) else os.path.join(base_dir, rel)
        if os.path.isfile(cand):
            return cand
    except Exception:
        pass
    return os.path.join(base_dir, "leafvision_class_mapping.json")


def build_capability_registry(species_names: list = None, disease_names: list = None, scientific_names: dict = None, pest_classes=None) -> dict:
    """
    Single unified capability registry built dynamically from the verified checkpoint class
    mapping and diseases.json. Maintains independent support flags without letting legacy
    6-crop v1 limits suppress trained v1.1 species or diseases.
    """
    import json, os
    global _CAPABILITY_CACHE
    if _CAPABILITY_CACHE is not None and species_names is None and disease_names is None and pest_classes is None:
        return _CAPABILITY_CACHE

    base_dir = os.path.dirname(os.path.abspath(__file__))
    map_path = _active_mapping_path()
    if pest_classes is None:
        pest_classes = set()
        candidates = [map_path] + [
            os.path.join(base_dir, name)
            for name in ("leafvision_class_mapping_v13.json", "leafvision_class_mapping.json")
        ]
        for cand in candidates:
            if not os.path.isfile(cand):
                continue
            try:
                with open(cand, "r", encoding="utf-8") as f:
                    mp = json.load(f)
            except Exception:
                continue
            if disease_names is not None and list(mp.get("disease_names") or []) != list(disease_names):
                continue
            if species_names is not None and list(mp.get("species_names") or []) != list(species_names):
                continue
            if species_names is None and disease_names is None and scientific_names is None:
                species_names = mp.get("species_names", [])
                disease_names = mp.get("disease_names", [])
                scientific_names = mp.get("scientific_names", {})
            pest_classes = set(mp.get("pest_classes", []))
            break
    else:
        pest_classes = set(pest_classes)

    v1_prescription_hosts = {"Apple", "Citrus", "Pepper", "Potato", "Rose", "Tomato"}
    dis_by_sp = {}
    pest_by_sp = {}
    for dn in disease_names or []:
        if " | " not in dn:
            continue
        sp, d_label = [x.strip() for x in dn.split(" | ", 1)]
        if sp == "Background":
            continue
        if dn in pest_classes or any(k in d_label.lower() for k in ("gall midge", "cutting weevil", "pest")):
            pest_by_sp.setdefault(sp, []).append(d_label)
        else:
            dis_by_sp.setdefault(sp, []).append(d_label)

    rx_hosts = set()
    for k, info in (DISEASE_DB or {}).items():
        if "___" in k:
            rx_hosts.add(info.get("host_species") or info.get("crop") or k.split("___", 1)[0])

    reg = {}
    for sp in species_names or []:
        if sp == "Background":
            continue
        dis_list = sorted(dis_by_sp.get(sp, []))
        pest_list = sorted(pest_by_sp.get(sp, []))
        has_dis = len(dis_list) > 0
        has_pest = len(pest_list) > 0
        has_healthy = any("healthy" in d.lower() for d in dis_list)
        has_rx = sp in rx_hosts
        reg[sp] = {
            "species": sp,
            "scientific_name": (scientific_names or {}).get(sp, "Unconfirmed"),
            "species_identification": True,
            "disease_identification": has_dis,
            "pest_identification": has_pest,
            "condition_classification": bool(has_dis and has_healthy),
            "healthy_classification": has_healthy,
            "disease_description": has_dis,
            "treatment_availability": "full_prescription" if has_rx else ("general_management" if has_dis else "species_only"),
            "prescription_available": has_rx,
            "scientific_name_available": bool((scientific_names or {}).get(sp)),
            "in_v1_prescription_set": sp in v1_prescription_hosts,
            "trained_diseases": dis_list,
            "trained_pests": pest_list,
        }
    if species_names is None and disease_names is None:
        _CAPABILITY_CACHE = reg
    return reg


def get_species_capabilities(species_name: str, registry: dict = None) -> dict:
    """Returns independent capability flags for a species (or an untrained default entry)."""
    reg = registry if registry is not None else build_capability_registry()
    if species_name in reg:
        return reg[species_name]
    norm = str(species_name or "").strip().lower()
    for k, v in reg.items():
        if k.lower() == norm or norm in [p.strip().lower() for p in k.split("/")]:
            return v
    return {
        "species": species_name,
        "scientific_name": "Unconfirmed",
        "species_identification": False,
        "disease_identification": False,
        "pest_identification": False,
        "condition_classification": False,
        "healthy_classification": False,
        "disease_description": False,
        "treatment_availability": "unavailable",
        "prescription_available": False,
        "scientific_name_available": False,
        "in_v1_prescription_set": False,
        "trained_diseases": [],
        "trained_pests": [],
    }


def build_species_disease_catalog(v2_disease_names: list = None) -> dict:
    """Builds normalized mapping species -> set of verified disease display names from diseases.json + v2 manifest."""
    catalog = {}
    for class_key, info in (DISEASE_DB or {}).items():
        if "___" not in class_key:
            continue
        sp = info.get("host_species") or info.get("crop") or class_key.split("___", 1)[0]
        dis = info.get("disease") or class_key.split("___", 1)[1].replace("_", " ")
        if sp != "Background":
            catalog.setdefault(sp, set()).add(dis)

    for full_name in v2_disease_names or []:
        if " | " not in full_name:
            continue
        sp, dis = [x.strip() for x in full_name.split(" | ", 1)]
        if sp != "Background":
            catalog.setdefault(sp, set()).add(dis)
    return catalog


def normalize_disease_name(raw_name: str, species_hint: str = None) -> str:
    txt = str(raw_name or "").strip()
    if " | " in txt:
        txt = txt.split(" | ", 1)[1].strip()
    elif "___" in txt:
        txt = txt.split("___", 1)[1].replace("_", " ").strip()
    if txt.lower() == "healthy" and species_hint:
        return f"Healthy {species_hint}"
    return txt


def is_disease_compatible_with_species(species_name: str, disease_name: str, catalog: dict = None) -> tuple:
    """
    Returns (is_compatible: bool, reason: str, pathology_meta: dict | None).
    Handles exact v2/DB catalog membership first, then verified multi-host rules.
    """
    sp = str(species_name or "").strip()
    dis_clean = normalize_disease_name(disease_name)
    dis_low = dis_clean.lower()

    if not sp or not dis_clean:
        return False, "Missing species or disease label.", None

    # Check raw 'Species | Disease' exact ownership if supplied
    if " | " in str(disease_name):
        dis_owner = str(disease_name).split(" | ", 1)[0].strip()
        if dis_owner.lower() == sp.lower():
            return True, f"'{dis_clean}' is directly trained for {sp}.", None
        # Allow true multi-host transfer only if shared disease keyword explicitly supports target species
        for kw, meta in MULTI_HOST_PATHOLOGY.items():
            if kw in dis_low and meta["hosts"] is not None:
                if sp in meta["hosts"]:
                    return True, f"Shared host syndrome ({kw}) affects both {dis_owner} and {sp}.", meta
                return False, f"'{dis_clean}' ({dis_owner}) is incompatible with {sp}.", meta
        return False, f"'{dis_clean}' belongs to {dis_owner}, not {sp}.", None

    if "healthy" in dis_low:
        return True, f"Healthy state applies to {sp}.", {"pathogen": None, "category": "Healthy"}

    if catalog and sp in catalog:
        known_low = {d.lower() for d in catalog[sp]}
        if dis_low in known_low:
            return True, f"'{dis_clean}' is verified in knowledge base for {sp}.", None

    for kw, meta in MULTI_HOST_PATHOLOGY.items():
        if kw in dis_low:
            if meta["hosts"] is None or sp in meta["hosts"]:
                return True, f"Symptom class '{kw}' is botanically compatible with {sp}.", meta
            return False, f"Symptom class '{kw}' typically affects {', '.join(sorted(meta['hosts']))}, not {sp}.", meta

    # Unlisted specific disorder (e.g. rare Vision phrase): do not invent hard incompatibility, score neutrally
    return True, f"Unregistered disorder '{dis_clean}' permitted only as differential hypothesis.", None


def analyze_non_infectious_differentials(lesion_metrics: dict = None, cv_obs: dict = None, vision: dict = None) -> list:
    """Suggests verified abiotic/nutrient differentials when chlorosis, glare stress, or spot-free discoloration appears."""
    diffs = list((vision or {}).get("alternative_explanations") or [])
    lm = lesion_metrics or {}
    obs = cv_obs or {}
    spot_cnt = int(lm.get("spot_count") or 0)
    dark_px = int(lm.get("dark_lesion_pixels") or 0)
    chl_px = int(lm.get("chlorosis_pixels") or 0)
    flags = " ".join(obs.get("cv_symptom_flags") or []).lower()

    if ("yellow" in flags or chl_px > 200) and dark_px <= 40:
        diffs.append("Nutrient deficiency (nitrogen/magnesium/iron chlorosis) or root moisture stress (few necrotic spots observed)")
    elif spot_cnt > 0 and dark_px > 40:
        if not any("insect" in d.lower() or "abiotic" in d.lower() or "sun" in d.lower() for d in diffs):
            diffs.append("Physical leaf abrasion, thrips/mite stippling, or chemical spray scorch")
    return list(dict.fromkeys(diffs))[:4]


def compute_species_disease_compatibility(
    species_name: str,
    disease_candidates: list,
    visual_symptoms: dict = None,
    morphology: dict = None,
    lesion_metrics: dict = None,
    catalog: dict = None,
) -> dict:
    """
    Scores botanical & morphological compatibility between a candidate species and predicted disease evidence.
    Used strictly as supporting evidence during multi-model fusion (never overrides image species alone).
    """
    if not species_name:
        return {"compatibility_score": 0.0, "compatible_diseases": [], "conflicts": [], "morphology_alignment": 0.0}

    compat = []
    conflicts = []
    compat_weight = 0.0
    total_w = 0.0
    morph_pat = (morphology or {}).get("pattern") or ""

    for cand in (disease_candidates or [])[:6]:
        raw_d = cand.get("raw_label") or cand.get("disease") or ""
        w = float(cand.get("confidence") if cand.get("confidence") is not None else 0.25)
        w = max(0.05, min(1.0, w))
        ok, reason, meta = is_disease_compatible_with_species(species_name, raw_d, catalog=catalog)
        total_w += w
        if ok:
            compat_weight += w
            # Morphology check against lesion pattern
            pat_bonus = 0.0
            if meta and meta.get("patterns") and morph_pat in meta["patterns"]:
                pat_bonus = 0.12
            compat.append({
                "disease": normalize_disease_name(raw_d, species_hint=species_name),
                "raw_label": raw_d,
                "source": cand.get("source", "model"),
                "confidence": cand.get("confidence"),
                "reason": reason,
                "morphology_match": pat_bonus > 0,
            })
        else:
            conflicts.append({"raw_label": raw_d, "reason": reason})

    # Also align open-ended Vision disease observations if foliar spots exist
    vis_desc = str((visual_symptoms or {}).get("description") or "").lower()
    morph_bonus = 0.0
    if "feathery_fringed" == morph_pat and species_name == "Rose":
        morph_bonus = 0.15
    elif "concentric_rings" == morph_pat and species_name in ("Tomato", "Potato"):
        morph_bonus = 0.15
    elif "angular_vein_restricted" == morph_pat and species_name in ("Tomato", "Pepper", "Cucumber"):
        morph_bonus = 0.12
    elif "blight" in vis_desc and species_name in ("Tomato", "Potato"):
        morph_bonus = 0.10

    score = round(min(1.0, (compat_weight / max(1e-6, total_w)) * 0.85 + morph_bonus), 4) if total_w > 0 else round(0.5 + morph_bonus, 4)
    return {
        "species": species_name,
        "compatibility_score": score,
        "compatible_diseases": compat,
        "conflicts": conflicts,
        "morphology_pattern": morph_pat,
        "differentials": analyze_non_infectious_differentials(lesion_metrics, None, None),
    }
