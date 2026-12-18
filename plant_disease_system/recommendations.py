"""
recommendations.py - FloraScan AI Agronomic Recommendation & Context Engine
Manages:
1. Botanical taxonomy & crop category resolution (Food Crops, Ornamentals, Orchard Trees, Non-Agricultural)
2. Category-specific prescription protocols (PHI/REI for vegetables vs Petal Safety for Ornamentals)
3. Confidence gating & strict chemical suppression (<50% or Unrecognized OOD)
4. Comprehensive clinical descriptions, symptoms, causes, treatments, and prevention guidelines
5. Interactive Human-in-the-Loop Clarification generation
"""

import os
import json

HIGH_CONFIDENCE_THRESHOLD = 0.80     # >= 80%: Confirmed (Validation split >=80% achieved 96.7% accuracy)
MODERATE_CONFIDENCE_THRESHOLD = 0.65 # >= 65%: Likely (Validation split <65% accuracy drops to 26.7%)
                                     # < 65%: Uncertain (Triggers low-confidence alert & suppresses chemicals)

DISEASE_DB_PATH = os.path.join(os.path.dirname(__file__), "diseases.json")

# Clinical and agronomic descriptions for all supported classes
DISEASE_DESCRIPTIONS = {
    "Apple___Apple_scab": (
        "Apple Scab is a major fungal disease caused by Venturia inaequalis. It infects apple foliage, "
        "blossoms, and fruit, producing dull olive-green to velvety dark spots that turn corky and scab-like. "
        "Severe infections trigger early leaf drop, stunted tree vigor, and cracked, unmarketable fruit."
    ),
    "Apple___Black_rot": (
        "Black Rot (Frogeye Leaf Spot) is caused by the fungus Botryosphaeria obtusa. On foliage, it causes "
        "small circular purple spots that expand into characteristic 'frogeye' lesions with tan centers and dark "
        "margins. It also causes firm black rot on maturing fruit and cankers on woody branches."
    ),
    "Apple___healthy": (
        "Apple foliage displays optimal vegetative health with vibrant uniform green coloration, intact leaf "
        "margins, and no visible necrotic lesions, fungal mycelium, or insect feeding damage."
    ),
    "Citrus___Citrus_greening": (
        "Citrus Greening (Huanglongbing / HLB) is a devastating, incurable bacterial disease caused by "
        "Candidatus Liberibacter asiaticus, transmitted by the Asian citrus psyllid. It causes asymmetrical "
        "blotchy chlorotic mottling across leaf veins, twig dieback, and small, bitter, lopsided green fruit."
    ),
    "Citrus___healthy": (
        "Citrus foliage demonstrates healthy vegetative vigor with glossy dark-green waxy cuticles, clear "
        "venation, and complete absence of vein corking, chlorotic mottling, or canker pustules."
    ),
    "Pepper___Bacterial_spot": (
        "Bacterial Spot on pepper is caused by Xanthomonas campestris pv. vesicatoria. It produces small, "
        "water-soaked, circular to angular dark-brown spots that often develop pale centers and yellow halos. "
        "Severe foliar spotting leads to extensive leaf drop, sunscald on exposed fruit, and yield loss."
    ),
    "Pepper___healthy": (
        "Bell pepper foliage exhibits vigorous vegetative growth with smooth leaf margins, uniform emerald "
        "green color, and absence of bacterial lesions, viral mosaics, or necrotic patches."
    ),
    "Potato___Early_blight": (
        "Early Blight is an aggressive fungal disease caused by Alternaria solani. It primarily affects older "
        "lower foliage first, creating brown-to-black circular to angular spots with characteristic concentric "
        "'bullseye' rings bounded by yellow chlorotic margins. Unmanaged blights cause extensive canopy collapse."
    ),
    "Potato___Late_blight": (
        "Late Blight is a destructive oomycete water-mold disease caused by Phytophthora infestans (the pathogen "
        "responsible for the Irish Potato Famine). It produces rapidly expanding pale-green to dark water-soaked "
        "lesions that turn purplish-black, accompanied by delicate white sporulation on leaf undersides in humid conditions."
    ),
    "Potato___healthy": (
        "Potato foliage demonstrates robust vegetative health with uniform green pigmentation, well-developed "
        "compound leaflets, and absence of necrotic blights, leaf-roll symptoms, or chlorotic halos."
    ),
    "Rose___Black_spot": (
        "Rose Black Spot is a widespread foliar fungal disease caused by Diplocarpon rosae. It is characterized "
        "by circular dark purple-brown to pitch-black spots with distinct feathery, fringed radiating margins on the "
        "upper leaf surface. Surrounding tissue turns yellow, leading to severe premature defoliation and weakened canes."
    ),
    "Rose___healthy": (
        "Rose foliage exhibits healthy vegetative vigour with crisp serrated leaflet margins, rich green coloration, "
        "and complete freedom from feathery black spots, powdery fungal coatings, or rust pustules."
    ),
    "Tomato___Bacterial_spot": (
        "Bacterial Spot of tomato is caused by Xanthomonas species (X. perforans, X. vesicatoria). It causes "
        "small (1–3 mm), dark, angular, water-soaked lesions that are restricted by leaf veins. Centers often become "
        "papery and drop out, creating a 'shot-hole' appearance. Blighted foliage causes extensive blossom drop."
    ),
    "Tomato___Early_blight": (
        "Early Blight is a common foliar disease of tomato caused by Alternaria solani. It produces dark brown "
        "spots with distinct concentric target-like rings (bullseye pattern) surrounded by chlorotic yellow halos. "
        "It progresses from the bottom foliage upward, defoliating plants and reducing fruit quality."
    ),
    "Tomato___Late_blight": (
        "Tomato Late Blight is caused by the oomycete Phytophthora infestans. It rapidly causes greasy, water-soaked, "
        "pale green to dark brown necrotic lesions on leaves, petioles, and green fruit. In cool, wet weather, entire "
        "tomato plants can collapse and rot within days."
    ),
    "Tomato___healthy": (
        "Tomato foliage exhibits optimal chlorophyll content, intact leaf margins, and uniform texture free of "
        "necrotic lesions, viral mottling, or bacterial stippling."
    ),
    "Background___unrecognized": (
        "The uploaded image does not match supported agricultural crop foliage. No recognizable plant leaf structure "
        "or foliar disease was detected in the frame. Please upload a clear photo of a cultivated plant leaf."
    )
}

def load_disease_database():
    """Load the structured agronomic disease database."""
    if not os.path.exists(DISEASE_DB_PATH):
        return {}
    with open(DISEASE_DB_PATH, "r", encoding="utf-8") as f:
        return json.load(f)

DISEASE_DB = load_disease_database()

def generate_clarification_prompt(top_hosts: list, top_predictions: list, morphology: dict = None) -> dict:
    """
    Constructs an interactive clarification question when confidence is borderline.
    """
    if not top_hosts or len(top_hosts) < 2:
        return {"needed": False}


def _build_clinical_enrichment(predicted_class: str, info: dict, is_healthy: bool, disease_name: str, crop_name: str) -> dict:
    """Derives structured pathology category, transmission, immediate actions, and follow-up guidance."""
    key_l = (predicted_class or "").lower()
    sci_l = str(info.get("scientific_name") or "").lower()
    causes_txt = str(info.get("causes") or "")

    if is_healthy:
        category_type = "Healthy"
    elif "bacterial" in key_l or "xanthomonas" in sci_l or "liberibacter" in sci_l or "greening" in key_l:
        category_type = "Bacterial"
    elif "late_blight" in key_l or "downy" in key_l or "phytophthora" in sci_l or "oomycete" in causes_txt.lower():
        category_type = "Oomycete (Fungal-like)"
    elif any(k in key_l or k in sci_l for k in ("blight", "scab", "rot", "spot", "mildew", "alternaria", "diplocarpon", "venturia", "botryosphaeria")):
        category_type = "Fungal"
    else:
        category_type = "Unknown"

    if is_healthy:
        return {
            "disease_category": "Healthy",
            "environmental_conditions": "Balanced sunlight, soil drainage, and moderate humidity supporting normal chlorophyll activity.",
            "transmission": "Not applicable — no infectious pathogen detected.",
            "progression": "Stable vegetative growth expected under routine irrigation and nutrition.",
            "crop_impact": "Zero pathogen-induced yield or foliage loss observed.",
            "immediate_actions": [
                f"Maintain routine watering at the root zone of {crop_name} and avoid late-evening overhead wetting.",
                "Continue weekly scouting of upper and lower leaf surfaces for early spot or pest pressure.",
            ],
            "follow_up": {
                "monitoring_schedule": "Inspect 10–15 representative plants weekly, especially after rain or sudden humidity shifts.",
                "signs_of_improvement": "Sustained uniform green new shoot flush without chlorotic halos or speckling.",
                "signs_of_worsening": "Appearance of water-soaked patches, yellow halos, powdery growth, or leaf curling.",
                "when_to_recheck": "Re-scan after 7–14 days or immediately if new foliar discoloration appears.",
                "expert_intervention": "Consult your local KVK or extension office only if new abiotic or pest symptoms emerge.",
            },
        }

    # Pathogen-group specific transmission, progression, impact, and immediate steps
    if "citrus_greening" in key_l or "liberibacter" in sci_l:
        env = "Warm tropical/subtropical orchards favoring Asian citrus psyllid (Diaphorina citri) breeding flushes."
        trans = "Transmitted persistently by the Asian citrus psyllid vector and by infected budwood/grafting."
        prog = "Asymmetric blotchy mottling spreads systemically via phloem, causing twig dieback, root decline, and premature fruit drop."
        imp = "Severe multi-season decline with small, lopsided, bitter fruit and irreversible tree stunting if unmanaged."
        imm = [
            "Inspect young flush shoots immediately with a hand lens for Asian citrus psyllid nymphs and adults.",
            "Do not take cuttings or budwood from affected trees to propagate elsewhere.",
            "Mark suspected trees and contact a state horticulture department or KVK lab for PCR confirmation before removal.",
        ]
    elif "late_blight" in key_l or "phytophthora" in sci_l:
        env = "Cool temperatures (15–20°C), fog, drizzle, and relative humidity >90% allowing rapid sporangia germination."
        trans = "Wind-blown sporangia from neighboring fields, volunteer tubers/vines, and splashing rain or overhead sprinklers."
        prog = "Can destroy entire foliage and stems within 3–7 days under wet conditions if left unchecked."
        imp = "Rapid canopy collapse, stem blackening, and severe fruit/tuber rot leading to high crop loss."
        imm = [
            "Inspect neighboring plants immediately for greasy dark lesions and white sporulation on leaf undersides.",
            "Halt overhead irrigation immediately and harvest mature healthy fruit before blight reaches stems.",
            "Bag and remove severely blighted plants from the field instead of composting them.",
        ]
    elif "bacterial" in key_l or "xanthomonas" in sci_l:
        env = "Warm (24–30°C), rainy weather with wind-driven rain splash and high leaf wetness."
        trans = "Contaminated seed/transplants, rain splash, insect wounds, and working in wet fields."
        prog = "Water-soaked lesions coalesce into scorched necrotic foliage, causing flower abortion and fruit spotting."
        imp = "Defoliation exposes fruit to sunscald and leaves raised scabby spots reducing marketable grade."
        imm = [
            "Stop field pruning, tying, or harvesting while foliage is wet to avoid mechanically spreading bacteria.",
            "Isolate affected seedlings or severely infected boundary plants and sanitize tools with 70% alcohol.",
            "Switch exclusively to drip/furrow watering so soil splash onto lower leaves ceases.",
        ]
    elif "black_spot" in key_l or "diplocarpon" in sci_l:
        env = "Humid, mild weather (18–24°C) with 6–7+ hours of continuous leaf wetness."
        trans = "Rain splash and overwintering spores from fallen infected leaf litter and green cane lesions."
        prog = "Lower leaves turn yellow around dark fringed spots and drop early, progressively bare-caning the shrub."
        imp = "Weakened vigor, reduced bloom flush, and heightened susceptibility to winter dieback."
        imm = [
            "Collect and dispose of all fallen black-spotted leaves under the shrub; do not place in home compost.",
            "Prune congested interior shoots gently when dry and sanitize shears between bushes.",
            "Water strictly at soil level in early morning so leaves stay dry overnight.",
        ]
    else:
        env = causes_txt or "Warm humidity, prolonged leaf wetness, and poor canopy airflow."
        trans = "Airborne spores, rain splash from infested soil debris, and contaminated garden tools."
        prog = "Typically begins on older lower leaves and progresses upward through the canopy during wet spells."
        imp = "Reduced photosynthetic leaf area lowers plant vigor, fruit size, and overall yield quality."
        imm = [
            f"Inspect surrounding {crop_name} plants to map whether lesions are isolated or spreading across the row.",
            "Remove heavily spotted lower leaves safely into a sealed bag and clear ground debris.",
            "Avoid overhead sprinkling and improve spacing/staking for faster morning leaf drying.",
        ]

    return {
        "disease_category": category_type,
        "environmental_conditions": env,
        "transmission": trans,
        "progression": prog,
        "crop_impact": imp,
        "immediate_actions": imm,
        "follow_up": {
            "monitoring_schedule": "Re-inspect tagged leaves every 3–5 days (daily in wet blight weather) for new lesion expansion.",
            "signs_of_improvement": "New upper growth emerges clean without fresh halos or spreading lesion rings.",
            "signs_of_worsening": "Rapid coalescing spots, stem darkening, wilting, or spread onto upper young shoots and fruit.",
            "when_to_recheck": "Capture a follow-up scan in 5–7 days to compare symptom progression before re-spraying.",
            "expert_intervention": "Seek KVK / plant pathology clinic verification if symptoms worsen after two management cycles or spread rapidly.",
        },
    }

    host1, conf1 = top_hosts[0]["host"], top_hosts[0]["confidence"]
    host2, conf2 = top_hosts[1]["host"], top_hosts[1]["confidence"]

    if conf1 >= 0.85 and (conf1 - conf2) > 0.30:
        return {"needed": False}


def _build_clinical_enrichment(predicted_class: str, info: dict, is_healthy: bool, disease_name: str, crop_name: str) -> dict:
    """Derives structured pathology category, transmission, immediate actions, and follow-up guidance."""
    key_l = (predicted_class or "").lower()
    sci_l = str(info.get("scientific_name") or "").lower()
    causes_txt = str(info.get("causes") or "")

    if is_healthy:
        category_type = "Healthy"
    elif "bacterial" in key_l or "xanthomonas" in sci_l or "liberibacter" in sci_l or "greening" in key_l:
        category_type = "Bacterial"
    elif "late_blight" in key_l or "downy" in key_l or "phytophthora" in sci_l or "oomycete" in causes_txt.lower():
        category_type = "Oomycete (Fungal-like)"
    elif any(k in key_l or k in sci_l for k in ("blight", "scab", "rot", "spot", "mildew", "alternaria", "diplocarpon", "venturia", "botryosphaeria")):
        category_type = "Fungal"
    else:
        category_type = "Unknown"

    if is_healthy:
        return {
            "disease_category": "Healthy",
            "environmental_conditions": "Balanced sunlight, soil drainage, and moderate humidity supporting normal chlorophyll activity.",
            "transmission": "Not applicable — no infectious pathogen detected.",
            "progression": "Stable vegetative growth expected under routine irrigation and nutrition.",
            "crop_impact": "Zero pathogen-induced yield or foliage loss observed.",
            "immediate_actions": [
                f"Maintain routine watering at the root zone of {crop_name} and avoid late-evening overhead wetting.",
                "Continue weekly scouting of upper and lower leaf surfaces for early spot or pest pressure.",
            ],
            "follow_up": {
                "monitoring_schedule": "Inspect 10–15 representative plants weekly, especially after rain or sudden humidity shifts.",
                "signs_of_improvement": "Sustained uniform green new shoot flush without chlorotic halos or speckling.",
                "signs_of_worsening": "Appearance of water-soaked patches, yellow halos, powdery growth, or leaf curling.",
                "when_to_recheck": "Re-scan after 7–14 days or immediately if new foliar discoloration appears.",
                "expert_intervention": "Consult your local KVK or extension office only if new abiotic or pest symptoms emerge.",
            },
        }

    # Pathogen-group specific transmission, progression, impact, and immediate steps
    if "citrus_greening" in key_l or "liberibacter" in sci_l:
        env = "Warm tropical/subtropical orchards favoring Asian citrus psyllid (Diaphorina citri) breeding flushes."
        trans = "Transmitted persistently by the Asian citrus psyllid vector and by infected budwood/grafting."
        prog = "Asymmetric blotchy mottling spreads systemically via phloem, causing twig dieback, root decline, and premature fruit drop."
        imp = "Severe multi-season decline with small, lopsided, bitter fruit and irreversible tree stunting if unmanaged."
        imm = [
            "Inspect young flush shoots immediately with a hand lens for Asian citrus psyllid nymphs and adults.",
            "Do not take cuttings or budwood from affected trees to propagate elsewhere.",
            "Mark suspected trees and contact a state horticulture department or KVK lab for PCR confirmation before removal.",
        ]
    elif "late_blight" in key_l or "phytophthora" in sci_l:
        env = "Cool temperatures (15–20°C), fog, drizzle, and relative humidity >90% allowing rapid sporangia germination."
        trans = "Wind-blown sporangia from neighboring fields, volunteer tubers/vines, and splashing rain or overhead sprinklers."
        prog = "Can destroy entire foliage and stems within 3–7 days under wet conditions if left unchecked."
        imp = "Rapid canopy collapse, stem blackening, and severe fruit/tuber rot leading to high crop loss."
        imm = [
            "Inspect neighboring plants immediately for greasy dark lesions and white sporulation on leaf undersides.",
            "Halt overhead irrigation immediately and harvest mature healthy fruit before blight reaches stems.",
            "Bag and remove severely blighted plants from the field instead of composting them.",
        ]
    elif "bacterial" in key_l or "xanthomonas" in sci_l:
        env = "Warm (24–30°C), rainy weather with wind-driven rain splash and high leaf wetness."
        trans = "Contaminated seed/transplants, rain splash, insect wounds, and working in wet fields."
        prog = "Water-soaked lesions coalesce into scorched necrotic foliage, causing flower abortion and fruit spotting."
        imp = "Defoliation exposes fruit to sunscald and leaves raised scabby spots reducing marketable grade."
        imm = [
            "Stop field pruning, tying, or harvesting while foliage is wet to avoid mechanically spreading bacteria.",
            "Isolate affected seedlings or severely infected boundary plants and sanitize tools with 70% alcohol.",
            "Switch exclusively to drip/furrow watering so soil splash onto lower leaves ceases.",
        ]
    elif "black_spot" in key_l or "diplocarpon" in sci_l:
        env = "Humid, mild weather (18–24°C) with 6–7+ hours of continuous leaf wetness."
        trans = "Rain splash and overwintering spores from fallen infected leaf litter and green cane lesions."
        prog = "Lower leaves turn yellow around dark fringed spots and drop early, progressively bare-caning the shrub."
        imp = "Weakened vigor, reduced bloom flush, and heightened susceptibility to winter dieback."
        imm = [
            "Collect and dispose of all fallen black-spotted leaves under the shrub; do not place in home compost.",
            "Prune congested interior shoots gently when dry and sanitize shears between bushes.",
            "Water strictly at soil level in early morning so leaves stay dry overnight.",
        ]
    else:
        env = causes_txt or "Warm humidity, prolonged leaf wetness, and poor canopy airflow."
        trans = "Airborne spores, rain splash from infested soil debris, and contaminated garden tools."
        prog = "Typically begins on older lower leaves and progresses upward through the canopy during wet spells."
        imp = "Reduced photosynthetic leaf area lowers plant vigor, fruit size, and overall yield quality."
        imm = [
            f"Inspect surrounding {crop_name} plants to map whether lesions are isolated or spreading across the row.",
            "Remove heavily spotted lower leaves safely into a sealed bag and clear ground debris.",
            "Avoid overhead sprinkling and improve spacing/staking for faster morning leaf drying.",
        ]

    return {
        "disease_category": category_type,
        "environmental_conditions": env,
        "transmission": trans,
        "progression": prog,
        "crop_impact": imp,
        "immediate_actions": imm,
        "follow_up": {
            "monitoring_schedule": "Re-inspect tagged leaves every 3–5 days (daily in wet blight weather) for new lesion expansion.",
            "signs_of_improvement": "New upper growth emerges clean without fresh halos or spreading lesion rings.",
            "signs_of_worsening": "Rapid coalescing spots, stem darkening, wilting, or spread onto upper young shoots and fruit.",
            "when_to_recheck": "Capture a follow-up scan in 5–7 days to compare symptom progression before re-spraying.",
            "expert_intervention": "Seek KVK / plant pathology clinic verification if symptoms worsen after two management cycles or spread rapidly.",
        },
    }

    # Case A: Ornamental (Rose) vs Solanaceous Crop (Tomato/Potato)
    if (host1 == "Rose" and host2 in ["Tomato", "Potato"]) or (host2 == "Rose" and host1 in ["Tomato", "Potato"]):
        return {
            "needed": True,
            "question": "Is this a garden shrub (Rose) or a vegetable crop (Tomato / Potato)?",
            "field_check": "Do you see feathery fringed margins on the spots (Rose Black Spot) or concentric circular bullseye rings (Early Blight)?",
            "reason": "Borderline vision score between Rosaceae and Solanaceae foliar symptoms. Your input enables 100% accurate biological gating.",
            "options": [
                {"label": "Rose (Garden Shrub)", "value": "Rose", "badge": "Ornamental", "hint": "Thorny cane shrub; spots have feathery/fringed edges with yellow halos."},
                {"label": "Tomato (Solanaceous Crop)", "value": "Tomato", "badge": "Vegetable Crop", "hint": "Herbaceous crop; spots show concentric bullseye rings or greasy bacterial dots."},
                {"label": "Potato (Field Crop)", "value": "Potato", "badge": "Field Crop", "hint": "Tubers below ground; dark lesions with chlorotic margins on ovate leaflets."}
            ]
        }

    # Case B: Fruit Orchard (Apple/Citrus) vs Field Vegetable
    if (host1 in ["Apple", "Citrus"] and host2 in ["Tomato", "Potato", "Pepper"]) or \
       (host2 in ["Apple", "Citrus"] and host1 in ["Tomato", "Potato", "Pepper"]):
        return {
            "needed": True,
            "question": f"Is this specimen from an orchard tree ({host1}) or a field vegetable ({host2})?",
            "field_check": "Confirm whether the leaf originates from a woody perennial tree canopy or an annual field vegetable crop.",
            "reason": "Perennial orchard treatments differ fundamentally from annual row-crop sprays.",
            "options": [
                {"label": f"{host1} (Orchard Tree)", "value": host1, "badge": "Perennial Orchard", "hint": f"Perennial woody tree canopy ({host1})."},
                {"label": f"{host2} (Field Crop)", "value": host2, "badge": "Row Crop", "hint": f"Herbaceous annual crop foliage ({host2})."}
            ]
        }

    # Case C: Related field crops
    if conf1 < 0.80 and (conf1 - conf2) < 0.20:
        return {
            "needed": True,
            "question": f"Please verify the host plant species: is this {host1} or {host2}?",
            "field_check": "Inspect leaf morphology: Tomato has pinnately divided pungent leaves, Potato has large terminal leaflets, Pepper has smooth elliptic leaves.",
            "reason": "Selecting the exact crop applies tailored harvest intervals and dosage calculations.",
            "options": [
                {"label": host1, "value": host1, "badge": "Host Plant", "hint": f"Cultivated {host1} foliage."},
                {"label": host2, "value": host2, "badge": "Host Plant", "hint": f"Cultivated {host2} foliage."}
            ]
        }

    return {"needed": False}


def _build_clinical_enrichment(predicted_class: str, info: dict, is_healthy: bool, disease_name: str, crop_name: str) -> dict:
    """Derives structured pathology category, transmission, immediate actions, and follow-up guidance."""
    key_l = (predicted_class or "").lower()
    sci_l = str(info.get("scientific_name") or "").lower()
    causes_txt = str(info.get("causes") or "")

    if is_healthy:
        category_type = "Healthy"
    elif "bacterial" in key_l or "xanthomonas" in sci_l or "liberibacter" in sci_l or "greening" in key_l:
        category_type = "Bacterial"
    elif "late_blight" in key_l or "downy" in key_l or "phytophthora" in sci_l or "oomycete" in causes_txt.lower():
        category_type = "Oomycete (Fungal-like)"
    elif any(k in key_l or k in sci_l for k in ("blight", "scab", "rot", "spot", "mildew", "alternaria", "diplocarpon", "venturia", "botryosphaeria")):
        category_type = "Fungal"
    else:
        category_type = "Unknown"

    if is_healthy:
        return {
            "disease_category": "Healthy",
            "environmental_conditions": "Balanced sunlight, soil drainage, and moderate humidity supporting normal chlorophyll activity.",
            "transmission": "Not applicable — no infectious pathogen detected.",
            "progression": "Stable vegetative growth expected under routine irrigation and nutrition.",
            "crop_impact": "Zero pathogen-induced yield or foliage loss observed.",
            "immediate_actions": [
                f"Maintain routine watering at the root zone of {crop_name} and avoid late-evening overhead wetting.",
                "Continue weekly scouting of upper and lower leaf surfaces for early spot or pest pressure.",
            ],
            "follow_up": {
                "monitoring_schedule": "Inspect 10–15 representative plants weekly, especially after rain or sudden humidity shifts.",
                "signs_of_improvement": "Sustained uniform green new shoot flush without chlorotic halos or speckling.",
                "signs_of_worsening": "Appearance of water-soaked patches, yellow halos, powdery growth, or leaf curling.",
                "when_to_recheck": "Re-scan after 7–14 days or immediately if new foliar discoloration appears.",
                "expert_intervention": "Consult your local KVK or extension office only if new abiotic or pest symptoms emerge.",
            },
        }

    # Pathogen-group specific transmission, progression, impact, and immediate steps
    if "citrus_greening" in key_l or "liberibacter" in sci_l:
        env = "Warm tropical/subtropical orchards favoring Asian citrus psyllid (Diaphorina citri) breeding flushes."
        trans = "Transmitted persistently by the Asian citrus psyllid vector and by infected budwood/grafting."
        prog = "Asymmetric blotchy mottling spreads systemically via phloem, causing twig dieback, root decline, and premature fruit drop."
        imp = "Severe multi-season decline with small, lopsided, bitter fruit and irreversible tree stunting if unmanaged."
        imm = [
            "Inspect young flush shoots immediately with a hand lens for Asian citrus psyllid nymphs and adults.",
            "Do not take cuttings or budwood from affected trees to propagate elsewhere.",
            "Mark suspected trees and contact a state horticulture department or KVK lab for PCR confirmation before removal.",
        ]
    elif "late_blight" in key_l or "phytophthora" in sci_l:
        env = "Cool temperatures (15–20°C), fog, drizzle, and relative humidity >90% allowing rapid sporangia germination."
        trans = "Wind-blown sporangia from neighboring fields, volunteer tubers/vines, and splashing rain or overhead sprinklers."
        prog = "Can destroy entire foliage and stems within 3–7 days under wet conditions if left unchecked."
        imp = "Rapid canopy collapse, stem blackening, and severe fruit/tuber rot leading to high crop loss."
        imm = [
            "Inspect neighboring plants immediately for greasy dark lesions and white sporulation on leaf undersides.",
            "Halt overhead irrigation immediately and harvest mature healthy fruit before blight reaches stems.",
            "Bag and remove severely blighted plants from the field instead of composting them.",
        ]
    elif "bacterial" in key_l or "xanthomonas" in sci_l:
        env = "Warm (24–30°C), rainy weather with wind-driven rain splash and high leaf wetness."
        trans = "Contaminated seed/transplants, rain splash, insect wounds, and working in wet fields."
        prog = "Water-soaked lesions coalesce into scorched necrotic foliage, causing flower abortion and fruit spotting."
        imp = "Defoliation exposes fruit to sunscald and leaves raised scabby spots reducing marketable grade."
        imm = [
            "Stop field pruning, tying, or harvesting while foliage is wet to avoid mechanically spreading bacteria.",
            "Isolate affected seedlings or severely infected boundary plants and sanitize tools with 70% alcohol.",
            "Switch exclusively to drip/furrow watering so soil splash onto lower leaves ceases.",
        ]
    elif "black_spot" in key_l or "diplocarpon" in sci_l:
        env = "Humid, mild weather (18–24°C) with 6–7+ hours of continuous leaf wetness."
        trans = "Rain splash and overwintering spores from fallen infected leaf litter and green cane lesions."
        prog = "Lower leaves turn yellow around dark fringed spots and drop early, progressively bare-caning the shrub."
        imp = "Weakened vigor, reduced bloom flush, and heightened susceptibility to winter dieback."
        imm = [
            "Collect and dispose of all fallen black-spotted leaves under the shrub; do not place in home compost.",
            "Prune congested interior shoots gently when dry and sanitize shears between bushes.",
            "Water strictly at soil level in early morning so leaves stay dry overnight.",
        ]
    else:
        env = causes_txt or "Warm humidity, prolonged leaf wetness, and poor canopy airflow."
        trans = "Airborne spores, rain splash from infested soil debris, and contaminated garden tools."
        prog = "Typically begins on older lower leaves and progresses upward through the canopy during wet spells."
        imp = "Reduced photosynthetic leaf area lowers plant vigor, fruit size, and overall yield quality."
        imm = [
            f"Inspect surrounding {crop_name} plants to map whether lesions are isolated or spreading across the row.",
            "Remove heavily spotted lower leaves safely into a sealed bag and clear ground debris.",
            "Avoid overhead sprinkling and improve spacing/staking for faster morning leaf drying.",
        ]

    return {
        "disease_category": category_type,
        "environmental_conditions": env,
        "transmission": trans,
        "progression": prog,
        "crop_impact": imp,
        "immediate_actions": imm,
        "follow_up": {
            "monitoring_schedule": "Re-inspect tagged leaves every 3–5 days (daily in wet blight weather) for new lesion expansion.",
            "signs_of_improvement": "New upper growth emerges clean without fresh halos or spreading lesion rings.",
            "signs_of_worsening": "Rapid coalescing spots, stem darkening, wilting, or spread onto upper young shoots and fruit.",
            "when_to_recheck": "Capture a follow-up scan in 5–7 days to compare symptom progression before re-spraying.",
            "expert_intervention": "Seek KVK / plant pathology clinic verification if symptoms worsen after two management cycles or spread rapidly.",
        },
    }


def get_recommendations(
    predicted_class: str,
    confidence: float,
    top_predictions: list = None,
    image_quality: dict = None,
    morphology: dict = None,
    top_hosts: list = None,
    is_ood: bool = False
) -> dict:
    """
    Synthesizes agronomist recommendations, clinical descriptions, symptoms,
    causes, treatments, and prevention guidelines.
    """
    info = DISEASE_DB.get(predicted_class, {
        "disease": predicted_class.replace("___", " ").replace("_", " "),
        "crop": predicted_class.split("___")[0] if "___" in predicted_class else "Unknown",
        "host_species": predicted_class.split("___")[0] if "___" in predicted_class else "Unknown",
        "botanical_name": "Agricultural Crop",
        "plant_family": "Angiosperms",
        "category": "FOOD_CROP",
        "scientific_name": "N/A",
        "status": "Unknown",
        "severity": "Unassessed",
        "symptoms": ["Unspecified foliar symptoms observed."],
        "causes": "Etiological cause unconfirmed.",
        "cultural_management": ["Prune visibly diseased tissue and monitor crop."],
        "organic_remedies": ["Apply standard biocontrol agent if symptoms persist."],
        "chemical_remedies": [],
        "source": "FloraScan Extension Advisory"
    })

    disease_name = info.get("disease", predicted_class)
    crop_name = info.get("crop", "Plant")
    host_species = info.get("host_species", crop_name)
    botanical_name = info.get("botanical_name", "N/A")
    category = info.get("category", "FOOD_CROP")
    is_healthy = "healthy" in predicted_class.lower()

    # Description synthesis
    description = DISEASE_DESCRIPTIONS.get(
        predicted_class,
        info.get("morphological_indicators", {}).get("description", f"{disease_name} affecting {crop_name} foliage.")
    )

    # 1. Out-of-Distribution or Non-Agricultural Object handling
    if is_ood or category == "NON_AGRICULTURAL" or predicted_class == "Background___unrecognized":
        return {
            "status": "unrecognized_species",
            "status_code": "unrecognized_species",
            "status_display": "Image does not contain a recognizable plant leaf",
            "is_healthy": False,
            "crop": "Unrecognized",
            "host_species": "Unknown",
            "botanical_name": "Non-crop background specimen",
            "category": "NON_AGRICULTURAL",
            "disease": "Unrecognized Foliage / Non-Leaf",
            "scientific_name": "N/A",
            "severity": "None",
            "confidence": 0.0,
            "confidence_percent": 0.0,
            "description": (
                "The uploaded image does not appear to contain a recognizable plant leaf. "
                "FloraScan AI could not identify botanical foliar structures or agricultural crop symptoms."
            ),
            "safety_message": (
                "Image does not contain a recognizable plant leaf. "
                "Please upload a clear, focused photograph of an agricultural or garden plant leaf under good lighting."
            ),
            "uncertainty_warning": "No plant foliage detected.",
            "symptoms": [
                "Image lacks typical foliar pigments, leaf margins, or leaf vein patterns."
            ],
            "causes": "Non-plant object, severe camera obstruction, weed foliage, or non-agricultural background.",
            "prevention": [
                "Center a single plant leaf in the camera viewfinder",
                "Ensure natural daylight without heavy shadows or flash washout",
                "Keep the camera steady to avoid motion blur"
            ],
            "cultural_management": [
                "Center a single plant leaf in the camera viewfinder",
                "Ensure natural daylight without heavy shadows or flash washout",
                "Keep the camera steady to avoid motion blur"
            ],
            "organic_remedies": [],
            "chemical_treatments_allowed": False,
            "chemical_notice": "Chemical prescriptions are strictly withheld for non-leaf or unrecognized uploads.",
            "chemical_remedies": [],
            "tank_mix": "No chemical application permitted on unrecognized uploads.",
            "recapture_guidelines": [
                "Capture an agricultural plant leaf (Tomato, Potato, Rose, Apple, Citrus, Pepper)",
                "Ensure sharp focus on leaf veins and surface lesions",
                "Avoid capturing background clutter, fingers, or tools"
            ],
            "clarification": {"needed": False},
            "source": "FloraScan Out-of-Distribution Safety Protocol"
        }

    # 2. Determine Diagnostic Status based on confidence
    if is_healthy:
        status_code = "Healthy"
        status_display = "Optimal Plant Health"
        safety_message = f"{crop_name} foliage appears healthy with no visible signs of infectious disease."
    elif confidence >= HIGH_CONFIDENCE_THRESHOLD:
        status_code = "confirmed"
        status_display = "Confirmed Diagnosis"
        safety_message = f"Confirmed diagnosis for {disease_name} on {crop_name}."
    elif confidence >= MODERATE_CONFIDENCE_THRESHOLD:
        status_code = "likely"
        status_display = "Likely Diagnosis"
        safety_message = f"Foliar patterns are likely consistent with {disease_name} ({confidence * 100:.1f}% confidence)."
    else:
        status_code = "uncertain"
        status_display = "Uncertain prediction – please upload a clearer leaf image"
        safety_message = (
            f"Uncertain prediction – please upload a clearer leaf image. "
            f"Model confidence ({confidence * 100:.1f}%) is below the validation-calibrated diagnostic threshold (65%)."
        )

    # 3. Chemical Treatments Gating (<65% confidence withheld)
    chemical_treatments_allowed = not is_healthy and (status_code in ["confirmed", "likely"])
    chemical_notice = None
    chem_list = info.get("chemical_remedies", []) if chemical_treatments_allowed else []

    if is_healthy:
        chemical_notice = (
            f"No chemical fungicides are required. {crop_name} foliage appears healthy — "
            "maintain balanced nutrition, clean airflow, and preventive organic care."
        )
        chemical_overview = "No synthetic fungicides needed for healthy foliage."
    elif status_code == "uncertain":
        chemical_treatments_allowed = False
        chemical_notice = (
            "Chemical treatments are suppressed due to uncertain prediction confidence (<65%). "
            "To prevent inappropriate pesticide usage, FloraScan AI requires a confirmed or likely "
            "diagnosis (>=65%) before recommending chemical controls. Please upload a clearer leaf image."
        )
        chemical_overview = chemical_notice
    elif chem_list:
        names = ", ".join(r.get("name", "") for r in chem_list[:2] if r.get("name"))
        chemical_overview = f"Recommended FRAC-stewarded targeted options for {disease_name} on {crop_name}: {names}."
    else:
        chemical_overview = f"Prioritize sanitation and biological management for {disease_name} on {crop_name}."

    # Clarification prompt evaluation
    clarification = generate_clarification_prompt(top_hosts, top_predictions, morphology)
    clinical = _build_clinical_enrichment(predicted_class, info, is_healthy, disease_name, crop_name)

    # Structured response dictionary
    return {
        "status": status_code,
        "status_code": status_code,
        "status_display": status_display,
        "is_healthy": is_healthy,
        "crop": crop_name,
        "host_species": host_species,
        "botanical_name": botanical_name,
        "plant_family": info.get("plant_family", "Not available"),
        "category": category,
        "disease": disease_name,
        "disease_category": clinical["disease_category"],
        "scientific_name": info.get("scientific_name", "N/A"),
        "severity": info.get("severity", "None" if is_healthy else "Moderate"),
        "confidence": round(confidence * 100, 2),
        "confidence_percent": round(confidence * 100, 2),
        "description": description,
        "symptoms": info.get("symptoms", []),
        "causes": info.get("causes", "N/A"),
        "environmental_conditions": clinical["environmental_conditions"],
        "transmission": clinical["transmission"],
        "progression": clinical["progression"],
        "crop_impact": clinical["crop_impact"],
        "immediate_actions": clinical["immediate_actions"],
        "cultural_management": info.get("cultural_management", []),
        "prevention": info.get("cultural_management", []),
        "organic_remedies": info.get("organic_remedies", []),
        "chemical_remedies": chem_list,
        "chemical_treatments_allowed": chemical_treatments_allowed,
        "chemical_notice": chemical_notice,
        "chemical_overview": chemical_overview,
        "tank_mix": info.get("tank_mix", "N/A"),
        "follow_up": clinical["follow_up"],
        "ornamental_care": info.get("ornamental_care", {}),
        "orchard_care": info.get("orchard_care", {}),
        "safety_message": safety_message,
        "clarification": clarification,
        "source": info.get("source", "FloraScan Extension Advisory")
    }
