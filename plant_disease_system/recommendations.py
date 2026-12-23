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

_V11_TO_V1_KEY = {
    "Apple | Apple Scab": "Apple___Apple_scab",
    "Apple | Black Rot": "Apple___Black_rot",
    "Apple | Healthy": "Apple___healthy",
    "Citrus | Citrus Greening (HLB)": "Citrus___Citrus_greening",
    "Citrus | Healthy": "Citrus___healthy",
    "Cucumber | Powdery Mildew": "Cucumber___Powdery_mildew",
    "Cucumber | Healthy": "Cucumber___healthy",
    "Pepper | Bacterial Leaf Spot": "Pepper___Bacterial_spot",
    "Pepper | Healthy": "Pepper___healthy",
    "Potato | Early Blight": "Potato___Early_blight",
    "Potato | Late Blight": "Potato___Late_blight",
    "Potato | Healthy": "Potato___healthy",
    "Rose | Black Spot": "Rose___Black_spot",
    "Rose | Healthy": "Rose___healthy",
    "Tomato | Bacterial Spot": "Tomato___Bacterial_spot",
    "Tomato | Early Blight": "Tomato___Early_blight",
    "Tomato | Late Blight": "Tomato___Late_blight",
    "Tomato | Healthy": "Tomato___healthy",
    "Background": "Background___unrecognized",
    "Background | Unrecognized": "Background___unrecognized",
}

# Verified botanical metadata for all 37 cultivated plant species in v1.1
_SPECIES_BOTANY = {
    "Apple": ("Malus domestica", "Rosaceae", "ORCHARD_TREE"),
    "Banana": ("Musa spp.", "Musaceae", "ORCHARD_TREE"),
    "Bean": ("Phaseolus vulgaris", "Fabaceae", "FOOD_CROP"),
    "Blueberry": ("Vaccinium spp.", "Ericaceae", "ORCHARD_TREE"),
    "Brinjal / Eggplant": ("Solanum melongena", "Solanaceae", "FOOD_CROP"),
    "Broccoli": ("Brassica oleracea var. italica", "Brassicaceae", "FOOD_CROP"),
    "Cabbage": ("Brassica oleracea var. capitata", "Brassicaceae", "FOOD_CROP"),
    "Carrot": ("Daucus carota", "Apiaceae", "FOOD_CROP"),
    "Cauliflower": ("Brassica oleracea var. botrytis", "Brassicaceae", "FOOD_CROP"),
    "Celery": ("Apium graveolens", "Apiaceae", "FOOD_CROP"),
    "Cherry": ("Prunus spp.", "Rosaceae", "ORCHARD_TREE"),
    "Citrus": ("Citrus spp.", "Rutaceae", "ORCHARD_TREE"),
    "Coconut": ("Cocos nucifera", "Arecaceae", "ORCHARD_TREE"),
    "Coffee": ("Coffea spp.", "Rubiaceae", "FIELD_CROP"),
    "Guava": ("Psidium guajava", "Myrtaceae", "ORCHARD_TREE"),
    "Cucumber": ("Cucumis sativus", "Cucurbitaceae", "FOOD_CROP"),
    "Garlic": ("Allium sativum", "Amaryllidaceae", "FOOD_CROP"),
    "Ginger": ("Zingiber officinale", "Zingiberaceae", "FOOD_CROP"),
    "Grape": ("Vitis vinifera", "Vitaceae", "ORCHARD_TREE"),
    "Hibiscus": ("Hibiscus rosa-sinensis", "Malvaceae", "ORNAMENTAL"),
    "Lettuce": ("Lactuca sativa", "Asteraceae", "FOOD_CROP"),
    "Maize": ("Zea mays", "Poaceae", "FIELD_CROP"),
    "Mango": ("Mangifera indica", "Anacardiaceae", "ORCHARD_TREE"),
    "Maple": ("Acer spp.", "Sapindaceae", "ORNAMENTAL"),
    "Neem": ("Azadirachta indica", "Meliaceae", "MEDICINAL_TREE"),
    "Papaya": ("Carica papaya", "Caricaceae", "ORCHARD_TREE"),
    "Peach": ("Prunus persica", "Rosaceae", "ORCHARD_TREE"),
    "Pepper": ("Capsicum annuum", "Solanaceae", "FOOD_CROP"),
    "Plum": ("Prunus domestica", "Rosaceae", "ORCHARD_TREE"),
    "Potato": ("Solanum tuberosum", "Solanaceae", "FOOD_CROP"),
    "Raspberry": ("Rubus idaeus", "Rosaceae", "ORCHARD_TREE"),
    "Rice": ("Oryza sativa", "Poaceae", "FIELD_CROP"),
    "Rose": ("Rosa spp.", "Rosaceae", "ORNAMENTAL"),
    "Soybean": ("Glycine max", "Fabaceae", "FIELD_CROP"),
    "Squash": ("Cucurbita spp.", "Cucurbitaceae", "FOOD_CROP"),
    "Strawberry": ("Fragaria x ananassa", "Rosaceae", "FOOD_CROP"),
    "Sweet Basil": ("Ocimum basilicum", "Lamiaceae", "FOOD_CROP"),
    "Tobacco": ("Nicotiana tabacum", "Solanaceae", "FIELD_CROP"),
    "Tomato": ("Solanum lycopersicum", "Solanaceae", "FOOD_CROP"),
    "Zucchini": ("Cucurbita pepo", "Cucurbitaceae", "FOOD_CROP"),
}

# Verified pathology profiles: (pathogen_sci, severity, description, symptoms, causes, cultural, organic)
_V11_DISEASE_PROFILES = {
    "Apple | Apple Mosaic Virus": (
        "Apple mosaic ilarvirus (ApMV)", "Moderate",
        "Apple Mosaic Virus causes pale cream to bright yellow irregular mottling and banding across spring foliage, reducing photosynthetic efficiency and tree vigor over time.",
        ["Bright yellow to cream angular mottling or vein-banding on leaves.", "Symptomatic leaves may turn necrotic along chlorotic patches in hot sun."],
        "Viral infection (ApMV) spread mainly through infected grafting budwood and rootstocks.",
        ["Source certified virus-free nursery stock and budwood.", "Prune symptomatic shoots cleanly and sanitize grafting knives."],
        ["Focus on balanced nutrition and water stress reduction; no chemical cure exists for plant viruses."],
    ),
    "Apple | Cedar Apple Rust": (
        "Gymnosporangium juniperi-virginianae", "Moderate",
        "Cedar Apple Rust is a heteroecious fungal disease producing bright yellow-orange spots bordered by red halos on apple foliage during spring.",
        ["Bright yellow-orange circular leaf lesions with reddish margins.", "Tiny dark fruiting bodies (pycnia) on upper leaf surface and cup-like aecia below."],
        "Spores blown from overwintering galls on nearby Juniper/Eastern red cedar hosts during spring rains.",
        ["Remove ornamental juniper hosts within 300 m where feasible.", "Plant rust-resistant apple cultivars and prune for canopy airflow."],
        ["Apply sulfur or approved bio-fungicides early in spring only under KVK/extension guidance."],
    ),
    "Banana | Panama Disease (Fusarium Wilt)": (
        "Fusarium oxysporum f. sp. cubense", "High",
        "Panama Disease (Fusarium Wilt) is a destructive soil-borne vascular wilt causing progressive yellowing from older lower leaf margins inward, followed by petiole buckling.",
        ["Bright yellowing starting along outer margins of older lower leaves toward the midrib.", "Skirt of dead brown leaves hanging around pseudostem and internal vascular browning."],
        "Soil-borne fungus surviving for decades in infested soil and spread via infected suckers, runoff water, and contaminated tools.",
        ["Uproot and destroy confirmed infected mats; never take suckers from symptomatic plantations.", "Disinfect farm tools and footwear, improve drainage, and grow resistant Cavendish/somaclonal varieties."],
        ["Soil drenching with Trichoderma viride or Pseudomonas fluorescens in planting pits helps suppress inoculum."],
    ),
    "Bean | Bean Mosaic Virus": (
        "Bean common mosaic virus (BCMV)", "Moderate",
        "Bean Mosaic Virus induces light-green and dark-green patchwork mottling, downward leaf cupping, and stunted pod set in bean crops.",
        ["Irregular light and dark green mosaic mottling on trifoliate leaves.", "Downward curling or puckering of leaf blades and stunted pods."],
        "Seed-borne potyvirus transmitted rapidly in-field by sap-feeding aphids.",
        ["Use certified virus-free seed and rogue out symptomatic seedlings early.", "Control weeds hosting aphids along field borders and apply reflective mulches."],
        ["Use neem oil or insecticidal potassium soap early to suppress aphid vectors."],
    ),
    "Bean | Bean Rust": (
        "Uromyces appendiculatus", "Moderate",
        "Bean Rust produces raised cinnamon-brown powdery pustules (uredinia) often ringed by narrow yellow chlorotic halos across leaves and pods.",
        ["Small chlorotic flecks enlarging into raised reddish-brown powdery pustules.", "Heavy pustule clusters cause leaves to yellow, wither, and drop early."],
        "Wind-borne fungal urediniospores favored by moderate temperatures (17–27°C) and heavy dew.",
        ["Rotate out of beans for 2–3 years and incorporate/remove post-harvest crop residue.", "Avoid working in fields while dew or rain lingers on foliage."],
        ["Early dusting/spraying with wettable sulfur or Bacillus subtilis preventive sprays."],
    ),
    "Bean | Halo Blight": (
        "Pseudomonas syringae pv. phaseolicola", "Moderate",
        "Halo Blight is a cool-weather bacterial disease characterized by small water-soaked spots encircled by wide, distinct pale yellow-green halos.",
        ["Pinpoint water-soaked brown spots surrounded by broad lemon-yellow halos.", "Upper young leaves may show systemic interveinal yellowing under cool conditions."],
        "Seed-borne bacteria splashed by rain or overhead irrigation under cool (<24°C) humid weather.",
        ["Plant pathogen-free certified seed and avoid overhead sprinkler irrigation.", "Keep machinery and workers out of wet bean rows and practice 3-year non-host rotation."],
        ["Copper-based bactericide protection may slow spread only under verified extension advice."],
    ),
    "Blueberry | Blueberry Rust": (
        "Thekopsorastra minima", "Moderate",
        "Blueberry Leaf Rust produces reddish leaf spots on upper surfaces paired with powdery yellow-orange spore pustules underneath.",
        ["Reddish-purple angular spots on upper leaves.", "Orange-yellow powdery pustules on the lower leaf surface leading to premature defoliation."],
        "Fungal rust overwintering on evergreen foliage/alternate conifer hosts and dispersed by wind and rain.",
        ["Prune out dead twigs, clear fallen leaves, and open bushes for air circulation.", "Avoid late-evening overhead irrigation."],
        ["Apply approved sulfur or horticultural bio-fungicide sprays at bud break under local advisory."],
    ),
    "Brinjal / Eggplant | Cercospora Leaf Spot": (
        "Cercospora melongenae", "Moderate",
        "Cercospora Leaf Spot on eggplant creates circular to irregular grayish-brown spots with concentric zonation and chlorotic haloes that trigger leaf drop.",
        ["Circular to irregular chlorotic spots turning tan-gray with darker concentric rings.", "Severe coalescing spots cause lower leaves to dry and shed early."],
        "Fungal spores splashing from infected soil debris during warm, humid monsoon conditions.",
        ["Remove severely spotted lower leaves and maintain balanced spacing for airflow.", "Use drip irrigation and rotate away from solanaceous crops for 2+ seasons."],
        ["Neem-based bio-formulations or Trichoderma foliar hygiene alongside field sanitation."],
    ),
    "Broccoli | Downy Mildew": (
        "Hyaloperonospora parasitica", "Moderate",
        "Broccoli Downy Mildew is an oomycete disease producing angular yellow patches on upper leaves with sparse grayish-white fluffy sporulation directly beneath during cool damp mornings.",
        ["Angular yellow-to-brown leaf patches bounded by secondary leaf veins.", "White-to-grayish downy growth visible on leaf undersides in high morning humidity."],
        "Cool (10–20°C), dewy or foggy conditions favoring oomycete sporangia germination and splashing.",
        ["Space seedlings well, remove infected lower wrapper leaves, and water strictly at soil level in early morning.", "Rotate away from brassicas (cabbage, cauliflower, mustard) for 2–3 years and clear crop debris."],
        ["Neem extract or potassium bicarbonate/bio-fungicides combined with strict morning irrigation hygiene."],
    ),
    "Cabbage | Alternaria Leaf Spot": (
        "Alternaria brassicae", "Moderate",
        "Alternaria Leaf Spot causes dark brown-black circular lesions with distinct concentric target rings and yellow halos on older cabbage wrapper leaves.",
        ["Pinhead black specks enlarging into concentric ringed dark spots.", "Yellowing around necrotic rings causing papery tearing and wrapper rot."],
        "Warm, wet weather splashing spores from seed coat, brassica weeds, or decaying host residue.",
        ["Use hot-water-treated seed, control cruciferous weeds, and maintain wide row spacing.", "Cleanly bag and destroy infected lower outer leaves."],
        ["Bacillus subtilis or Trichoderma preventive bio-sprays help reduce secondary spore buildup."],
    ),
    "Carrot | Cavity Spot": (
        "Pythium violae / Pythium sulcatum", "Moderate",
        "Carrot Cavity Spot is a soil-borne oomycete disorder causing sunken elliptical lesions on taproots, often accompanied by stress or yellowing in dense poorly drained beds.",
        ["Small sunken horizontal elliptical lesions on root surface (or secondary canopy stress).", "Water-logged soil pockets and uneven stand vigor."],
        "Excess soil moisture and high inoculum of Pythium species in repeatedly cropped carrot beds.",
        ["Grow on raised, well-drained beds and avoid over-irrigation prior to root sizing.", "Rotate with non-umebelliferous crops for 3+ years."],
        ["Incorporate well-composted organic matter and beneficial Trichoderma soil amendments."],
    ),
    "Cauliflower | Alternaria Leaf Spot": (
        "Alternaria brassicae", "Moderate",
        "Alternaria Leaf Spot produces target-patterned dark necrotic spots with chlorotic borders on outer cauliflower leaves, threatening curd quality if unchecked.",
        ["Dark circular concentric lesions with distinct yellow halos on older leaves.", "Sunken brownish speckling if infection reaches developing curds."],
        "Seed- or residue-borne fungal spores activated by persistent leaf wetness and rain splash.",
        ["Treat seeds before sowing, avoid overhead irrigation late in the day, and rotate away from brassicas.", "Promptly remove spotted lower leaves from the field."],
        ["Apply Bacillus-based bio-fungicide protectants alongside crop sanitation."],
    ),
    "Celery | Anthracnose": (
        "Colletotrichum acutatum", "Moderate",
        "Celery Anthracnose (leaf curl) causes cupped, twisted young leaves, sunken tan-brown lesions along petioles, and stunted crowns.",
        ["Downward curling and twisting of heart leaves.", "Sunken reddish-brown lesions on petioles and leaf blades in warm wet periods."],
        "Rain splash and contaminated seed/transplants in warm, humid nurseries or fields.",
        ["Inspect transplants closely, discard curled crowns, and avoid working wet foliage.", "Rotate beds away from celery and clear crop residue deeply."],
        ["Copper/bio-fungicide sanitation under extension guidance plus drip watering."],
    ),
    "Celery | Early Blight": (
        "Cercospora apii", "Moderate",
        "Celery Early Blight produces rapidly enlarging circular pale-yellow spots that turn dusty ash-gray on leaves and elongate on stalks.",
        ["Yellowish-green circular flecks expanding to papery ash-gray spots.", "Severe infections scorch outer foliage during warm humid afternoons."],
        "Airborne fungal conidia spread rapidly by wind, rain splash, and field workers.",
        ["Irrigate early in the day at soil level and increase plant spacing.", "Remove blighted outer stalks and rotate crops for 2+ years."],
        ["Bio-protectants (Bacillus subtilis) paired with sanitation slow field buildup."],
    ),
    "Cherry | Cherry Leaf Spot": (
        "Blumeriella jaapii", "Moderate",
        "Cherry Leaf Spot causes numerous tiny purple-red spots on upper leaves that coalesce and turn foliage bright yellow before premature defoliation.",
        ["Tiny purplish-red flecks across upper leaf blades with pale pink spore masses underneath.", "Rapid leaf yellowing followed by heavy mid-summer leaf drop."],
        "Overwintering fungal apothecia in fallen leaf litter releasing ascospores during spring rain.",
        ["Rake and destroy or deeply shred all fallen cherry leaves in autumn.", "Prune canopy for rapid morning drying."],
        ["Preventive organic sulfur/copper sprays at shuck split only with orchard extension advice."],
    ),
    "Cherry | Powdery Mildew": (
        "Podosphaera clandestina", "Moderate",
        "Cherry Powdery Mildew forms a dusty white felt-like fungal coating across young leaves and shoots, causing upward leaf curling and stunting.",
        ["Powdery white cobweb-like patches on upper and lower surfaces of young shoots.", "Leaf distortion, upward margin rolling, and stunted terminal twigs."],
        "Fungal conidia favored by mild dry days paired with humid nights and dense succulent shoots.",
        ["Avoid excessive nitrogen fertilization that promotes overly lush sucker growth.", "Prune out water sprouts and open tree centers for sunlight penetration."],
        ["Potassium bicarbonate, wettable sulfur, or neem oil timed away from high heat (>32°C)."],
    ),
    "Citrus | Citrus Canker": (
        "Xanthomonas citri subsp. citri", "High",
        "Citrus Canker is a contagious bacterial quarantine disease causing raised, corky crater-like brown lesions surrounded by oily yellow halos on leaves, twigs, and fruit.",
        ["Raised corky tan-brown scabs visible on both sides of the leaf.", "Prominent bright yellow chlorotic halo ringing each raised lesion."],
        "Wind-driven rain splashing bacteria into stomata and citrus leafminer feeding tunnels.",
        ["Install orchard windbreaks, prune out cankered twigs during dry weather, and sanitize shears.", "Manage citrus leafminer flushes to seal bacterial entry wounds."],
        ["Protective copper hydroxide/oxychloride sprays only under state horticulture / KVK quarantine protocol."],
    ),
    "Coffee | Coffee Leaf Rust": (
        "Hemileia vastatrix", "High",
        "Coffee Leaf Rust produces pale yellow spots on upper leaves corresponding to powdery bright-orange spore masses underneath, causing heavy defoliation and yield loss.",
        ["Pale yellow translucent spots visible on upper leaf surface.", "Powdery yellow-orange urediniospore pustules concentrated on the underside."],
        "Rain splash and wind dispersal during monsoon humidity in dense shaded plantations.",
        ["Plant rust-tolerant coffee selections, regulate overhead shade for airflow, and maintain potassium nutrition.", "Prune deadwood and collect heavily rusted leaf litter."],
        ["Preventive bio-control or extension-approved copper protection timed before monsoon peaks."],
    ),
    "Cucumber | Angular Leaf Spot": (
        "Pseudomonas syringae pv. lachrymans", "Moderate",
        "Cucumber Angular Leaf Spot forms vein-delimited angular water-soaked patches that dry into tan centers and tear away to leave ragged holes.",
        ["Angular water-soaked spots strictly bounded by small leaf veins.", "Dried lesions fall out leaving tattered 'shot-hole' leaves; whitish bacterial ooze in dew."],
        "Seed-borne bacteria spread aggressively by overhead water splash, wind, and harvesting when wet.",
        ["Plant pathogen-free seed and stay out of trellises until vines are completely dry.", "Rotate away from cucurbits for at least 2–3 years."],
        ["Sanitation plus cautious extension-recommended copper protectant early at symptom onset."],
    ),
    "Cucumber | Bacterial Wilt": (
        "Erwinia tracheiphila", "High",
        "Cucumber Bacterial Wilt causes sudden daytime flagging of individual runners followed by permanent collapse of entire vines as xylem vessels clog with bacterial slime.",
        ["Rapid wilting of single leaves or runners during afternoon sun despite moist soil.", "Sticky white bacterial strands stretch when a cut stem is pressed together and pulled apart."],
        "Bacteria overwintering in cucumber beetles and inoculated into leaf feeding wounds.",
        ["Install floating row covers early and immediately rogue out wilting vines cleanly.", "Control striped and spotted cucumber beetles throughout early vine growth."],
        ["Insect-exclusion netting and botanical kaolin/neem repellents targeting beetle vectors."],
    ),
    "Garlic | Garlic Rust": (
        "Puccinia allii", "Moderate",
        "Garlic Rust causes tiny white-yellow flecks that burst open into bright orange powdery pustules along elongated leaves, reducing bulb sizing.",
        ["Pinhead chlorotic flecks expanding into raised orange powdery pustules.", "Heavily rusted leaves yellow from tips downward and dry prematurely."],
        "Wind-borne fungal spores favored by mild cool temperatures (10–20°C) and heavy morning dew.",
        ["Ensure wide row spacing, weed-free beds, and 3-year rotation out of Allium crops.", "Avoid over-fertilization with quick-release nitrogen."],
        ["Sulfur-based bio-fungicides applied before heavy pustule buildup per local extension advice."],
    ),
    "Garlic | Leaf Blight": (
        "Stemphylium vesicarium", "Moderate",
        "Garlic Leaf Blight causes small pale yellow water-soaked lesions that coalesce into brown-purple blighted streaks drying leaf blades from the tips back.",
        ["Small tan-to-purple elongated streaks starting on older leaves.", "Dark olive-brown spore velvet developing over dead tip tissue in humid weather."],
        "Fungal spores overwintering on onion/garlic trash and splashing during warm wet spells.",
        ["Deeply bury or destroy harvest trash, improve field drainage, and irrigate via drip.", "Avoid thrips damage which creates fungal entry sites."],
        ["Trichoderma/Bacillus bio-sprays paired with neem-based thrips suppression."],
    ),
    "Ginger | Leaf Spot": (
        "Phyllosticta zingiberi", "Moderate",
        "Ginger Phyllosticta Leaf Spot develops oval white-centered papery spots framed by dark brown rings and yellow halos across ginger leaves.",
        ["Water-soaked specks turning oval papery white-to-tan spots with dark rims.", "Shot-hole perforations in older spots and reduced rhizome bulking."],
        "Monsoon rain splash and dense shaded beds holding prolonged moisture.",
        ["Select disease-free seed rhizomes, remove spotted lower foliage, and manage overhead shade.", "Ensure raised-bed drainage during heavy monsoon rains."],
        ["Foliar Trichoderma / Pseudomonas bio-protection and phytosanitation."],
    ),
    "Ginger | Sheath Blight": (
        "Rhizoctonia solani", "High",
        "Ginger Sheath Blight forms large irregular water-soaked bands near the collar/sheath that spread upward, causing pseudostem lodging and rotting.",
        ["Irregular grayish-green water-soaked patches near lower leaf sheaths.", "White cottony mycelium or brown mustard-seed sclerotia visible in damp collars."],
        "Soil-borne fungus thriving in waterlogged heavy soils and dense mulched beds.",
        ["Ensure strict raised-bed drainage and remove standing water quickly.", "Treat seed rhizomes and drench collars with clean biological antagonists."],
        ["Soil and collar application of Trichoderma harzianum and Pseudomonas fluorescens."],
    ),
    "Grape | Black Rot": (
        "Guignardia bidwellii", "High",
        "Grape Black Rot creates reddish-brown circular leaf spots containing a ring of tiny black pimple-like fruiting bodies (pycnidia) and turns berries into hard black mummies.",
        ["Reddish-brown circular leaf spots ringed by dark margins and tiny black dots inside.", "Infected berries shrivel into hard, wrinkled black mummies remaining on clusters."],
        "Overwintering fungal mummies and cane lesions releasing spores during spring rains.",
        ["Prune out and remove all mummified clusters and dead canes during dormancy.", "Train canopies for rapid air circulation and sunlight exposure."],
        ["Early-season sulfur/bio-protectants combined with strict vineyard mummy sanitation."],
    ),
    "Grape | Downy Mildew": (
        "Plasmopara viticola", "High",
        "Grape Downy Mildew produces translucent yellow 'oil spots' on the upper leaf surface accompanied by dense white cottony sporulation on the underside.",
        ["Translucent yellowish-green 'oil spots' on upper leaf surface.", "Dense white frosty sporulation strictly on the matching underside patch."],
        "Warm rainy spring/summer weather (18–25°C) triggering rapid zoospore swimming and stomatal entry.",
        ["Tuck shoots, pull excess shaded leaves around fruit zones, and eliminate standing puddles.", "Clear overwintered leaf litter from vineyard rows."],
        ["Botanical/copper protectants only under regional viticulture KVK schedules."],
    ),
    "Grape | Grapevine Leafroll Disease": (
        "Grapevine leafroll-associated viruses (GLRaV)", "Moderate",
        "Grapevine Leafroll Disease triggers downward margin rolling of mature leaves paired with interveinal reddening (red cultivars) or chlorosis while primary veins stay green.",
        ["Leaves roll tightly downward along margins in mid-to-late season.", "Interveinal areas turn deep crimson or yellow while major veins stay distinctly green."],
        "Systemic viral complex transmitted by mealybugs, soft scale insects, and infected propagation wood.",
        ["Plant certified virus-tested propagation material only.", "Monitor and suppress vineyard mealybug and ant populations."],
        ["Remove severely declining virus-infected vines cleanly; prioritize biological vector control."],
    ),
    "Grape | Leaf Spot": (
        "Pseudocercospora vitis", "Moderate",
        "Grape Leaf Spot (Isariopsis leaf spot) causes irregular angular dark brown spots with fuzzy dark olive spore mats underneath, leading to premature fall leaf drop.",
        ["Irregular dark brown necrotic spots across older leaves.", "Dark sooty-olive spore tufts on the underside causing premature senescence."],
        "Humid post-monsoon conditions splashing spores from fallen vineyard leaves.",
        ["Remove fallen vineyard debris and open shaded canopy zones.", "Irrigate via drip rather than overhead sprinklers."],
        ["Sanitation plus bio-fungicides if canopy loss threatens bud maturity."],
    ),
    "Lettuce | Downy Mildew": (
        "Bremia lactucae", "Moderate",
        "Lettuce Downy Mildew causes pale yellow-green angular spots restricted by veins on upper leaves with white fluffy growth underneath.",
        ["Angular pale-green to yellow patches bounded cleanly by leaf veins.", "White dusty oomycete growth on lower leaf surface turning brown and slimy later."],
        "Cool (10–18°C), damp mornings and extended leaf wetness in tightly spaced beds.",
        ["Plant resistant lettuce cultivars, widen plant spacing, and water exclusively in mid-morning.", "Incorporate infected harvest residue promptly."],
        ["Preventive bio-fungicides paired with crisp airflow management."],
    ),
    "Lettuce | Lettuce Mosaic Virus": (
        "Lettuce mosaic virus (LMV)", "Moderate",
        "Lettuce Mosaic Virus creates vein clearing, mottled pale-green/yellow patches, twisted stunted heads, and necrotic tip burn.",
        ["Light-and-dark green mottling with distorted, ruffled leaf margins.", "Failure to form tight heads and bitter stunted growth."],
        "Seed-borne potyvirus spread rapidly across rows by migrating aphids.",
        ["Sow strictly certified mosaic-indexed (MT0) lettuce seed and pull infected plants immediately.", "Control aphids and sow-thistle weeds near beds."],
        ["Neem oil or insecticidal soap sprays targeting aphids early."],
    ),
    "Maize | Common Rust": (
        "Puccinia sorghi", "Moderate",
        "Maize Common Rust produces elongated cinnamon-brown pustules scattered across both upper and lower leaf surfaces that rupture to release powdery rust spores.",
        ["Small golden flecks bursting into elongated cinnamon-brown powdery pustules.", "Pustules form on both upper and lower sides of maize leaves, turning black late in season."],
        "Wind-blown fungal urediniospores arriving with cool-to-mild (16–23°C) humid winds.",
        ["Grow rust-tolerant maize hybrids and manage balanced nitrogen nutrition.", "Clear volunteer corn stalks after harvest."],
        ["Rarely warrants chemical spray on tolerant hybrids; monitor upper ear leaves before silking."],
    ),
    "Maize | Corn Smut": (
        "Ustilago maydis", "Moderate",
        "Corn Smut induces dramatic silvery-white swollen tumor-like galls on leaves, stalks, or ears that darken and burst to release powdery black teliospores.",
        ["Swollen shiny grayish-white fleshy galls on leaves, tassels, or kernels.", "Galls turn dark inside and rupture into sooty black spore powder."],
        "Soil- and debris-borne basidiomycete entering mechanical, hail, or insect feeding wounds.",
        ["Remove intact immature white galls from the field in sealed bags BEFORE they turn black and burst.", "Avoid mechanical injury during cultivation and rotate out of maize."],
        ["Early gall removal plus balanced fertility and borer control."],
    ),
    "Maize | Gray Leaf Spot": (
        "Cercospora zeae-maydis", "High",
        "Gray Leaf Spot forms diagnostic rectangular, matchstick-shaped gray-tan lesions strictly bordered by parallel leaf veins.",
        ["Narrow rectangular tan-gray lesions sharply bounded by parallel leaf veins.", "Lesions coalesce upward from lower leaves, prematurely firing upper leaves around grain fill."],
        "Warm (>25°C) humid weather and high overnight fog/dew splashing spores from surface corn stubble.",
        ["Plant resistant maize hybrids and practice residue-burying tillage or 2-year crop rotation.", "Avoid excessive plant density in fog-prone pockets."],
        ["Cultural rotation and resistant hybrids are primary controls; consult local agronomy extension for spray thresholds."],
    ),
    "Maize | Northern Corn Leaf Blight": (
        "Exserohilum turcicum", "High",
        "Northern Corn Leaf Blight produces large, long, elliptical grayish-green 'cigar-shaped' lesions (2.5–15 cm) across lower and mid-canopy maize leaves.",
        ["Long boat- or cigar-shaped grayish-green to tan lesions across leaf blades.", "Lesions merge in humid weather, scorching large areas of photosynthetic leaf."],
        "Warm humid days paired with heavy dew spreading conidia from overwintered maize residue.",
        ["Select hybrids carrying Ht resistance genes and rotate with soybean or pulses.", "Manage infested surface stalks promptly post-harvest."],
        ["Bio-fungicide seed/foliar support only where threshold ear-leaf loss threatens yield."],
    ),
    "Mango | Anthracnose": (
        "Colletotrichum gloeosporioides", "High",
        "Mango Anthracnose produces dark brown-to-black irregular sunken necrotic spots on young tender leaves, blossom panicles, and fruits that expand and tear in wet weather.",
        ["Dark brown to black irregular necrotic spots on leaves, often near tips or margins, sometimes cracking or dropping out ('shot-hole').", "Blackish sunken blighting on panicles and tear-stain fruit lesions in humid weather."],
        "Fungal conidia splashed from dead orchard twigs and blighted panicles during warm rains and morning dew.",
        ["Prune dead twigs, dry panicles, and heavily spotted foliage cleanly and destroy away from orchard rows.", "Open dense orchard canopies through selective pruning after harvest to speed morning leaf drying."],
        ["Sanitation pruning paired with orchard airflow management and biocontrol sprays (e.g., Bacillus / Trichoderma) per local KVK guidance."],
    ),
    "Mango | Bacterial Canker": (
        "Xanthomonas citri pv. mangiferaeindicae", "High",
        "Mango Bacterial Canker forms angular, water-soaked dark brown-to-black raised lesions bounded by leaf veins, frequently surrounded by distinct chlorotic yellow halos.",
        ["Angular raised black lesions restricted by secondary leaf veins with bright yellow chlorotic halos.", "Gummy exudates may ooze from stem/fruit cankers under wet windy weather."],
        "Wind-driven rain splash and storm wounds spreading bacteria from twig/leaf cankers and infected nursery scions.",
        ["Avoid planting wind-exposed seedlings without windbreaks and prune infected twigs 10–15 cm below visible cankers.", "Disinfect pruning secateurs between trees and avoid overhead sprinkler wetting."],
        ["Copper-free orchard windbreaks, strict tool hygiene, and certified pathogen-free nursery grafts."],
    ),
    "Mango | Dieback": (
        "Lasiodiplodia theobromae", "High",
        "Mango Dieback starts with browning and drying of terminal tender shoots and adjacent leaves from the tip backward, accompanied by dark vascular streaking beneath bark.",
        ["Marginal scorching and backward browning/rolling of leaves on drying terminal twigs.", "Dark brown internal vascular discoloration when split lengthwise and bark cracking with gum ooze."],
        "Opportunistic twig/vascular fungus invading pruning wounds, sunscald, and drought- or frost-stressed shoots.",
        ["Prune drying twigs 10–15 cm below discolored woody tissue and paste clean cut ends per orchard practice.", "Irrigate steadily during dry summer stress and avoid rough mechanical bark damage."],
        ["Sanitation pruning of dead wood plus Trichoderma paste on major pruning wounds."],
    ),
    "Mango | Powdery Mildew": (
        "Oidium mangiferae", "High",
        "Mango Powdery Mildew coats young tender leaves, blossom panicles, and fruitlets in white-to-grayish powdery fungal growth, causing curling, stunting, and heavy blossom/fruit drop.",
        ["White flour-like powdery patches on young emerging leaves, panicle stalks, and young pea-sized fruitlets.", "Young leaves curl/distort along midribs and turn purplish-brown as mildew ages."],
        "Dry cool-to-mild nights with high relative humidity and morning dews during active pre-bloom/flowering flushes.",
        ["Monitor tender vegetative and pre-bloom flushes every 3 days during cool humid mornings.", "Prune shaded inner water sprouts to reduce trapped canopy humidity."],
        ["Wettable/micronized sulfur or potassium bicarbonate sprays strictly outside peak afternoon heat and active pollinator hours per KVK guidance."],
    ),
    "Mango | Sooty Mould": (
        "Capnodium / Meliola spp.", "Moderate",
        "Mango Sooty Mould forms superficial velvety charcoal-black fungal crusts across upper leaf surfaces growing on sugary honeydew secreted by phloem-feeding insects.",
        ["Thick black powdery or papery soot-like coating covering upper leaf surfaces that partially wipes off.", "Presence of mango hoppers, scale insects, mealybugs, or sticky honeydew on shoots."],
        "Superficial saprophytic fungi colonizing sticky honeydew excreted by mango hoppers, scales, mealybugs, or whiteflies.",
        ["Inspect leaf undersides and panicles to control honeydew-secreting hoppers, scales, and mealybugs first — mould recedes once honeydew stops.", "Prune congested interior branches and control honeydew-tending ants around trunks."],
        ["Horticultural neem oil + mild botanical insecticidal soap wash targeting underlying sap-sucking insects cleanly."],
    ),
    "Mango | Gall Midge": (
        "Procontarinia matteiana (Mango gall midge)", "Moderate",
        "Mango Gall Midge damage appears as numerous raised, small, dark brown-to-black wart-like galls or blisters scattered across the leaf surface, often distorting young foliage.",
        ["Clusters of small raised dark circular galls or blister-like swellings on the leaf lamina.", "Curling, puckering, or stunted growth of tender mango flushes with dense galling."],
        "Gall midge adults lay eggs on tender mango flushes; larvae feed inside leaf tissue inducing raised gall formation.",
        ["Prune and destroy heavily galled young flushes before adult emergence; avoid excessive nitrogen flushes during peak midge season.", "Conserve natural parasitoids and keep the orchard floor clear of fallen galled leaves."],
        ["Hand-remove and destroy heavily galled shoots; use yellow sticky traps for monitoring; consult local KVK for approved midge management."],
    ),
    "Mango | Cutting Weevil": (
        "Deporaus marginatus (Mango cutting weevil)", "Moderate",
        "Mango Cutting Weevil adults cut through the base of tender mango leaves, causing characteristic elongated slit-like incisions and hanging or detached leaf blades.",
        ["Linear cut marks or slits across young leaves, often with leaf blades hanging or dropping.", "Notched or severed leaf margins on fresh mango flushes with reduced canopy vigor."],
        "Adult weevils cut tender leaf petioles/blades for feeding and egg-laying during new flush periods.",
        ["Remove and destroy fallen severed leaves and monitor fresh flushes during weevil activity periods.", "Maintain orchard sanitation and avoid overlapping tender flush periods where possible."],
        ["Collect and destroy fallen leaves; use light traps or sticky bands for monitoring; consult local KVK for approved weevil management."],
    ),
    "Maple | Tar Spot": (
        "Rhytisma acerinum", "Mild",
        "Maple Tar Spot causes striking raised, glossy pitch-black spots resembling drops of tar on upper leaf surfaces, surrounded by yellow halos late in summer.",
        ["Yellowish leaf spots developing thick, raised, glossy jet-black tar-like stromata.", "Primarily cosmetic late-season spotting on ornamental maples."],
        "Ascospores ejected from fallen overwintered maple leaves during moist spring budbreak.",
        ["Rake and compost/dispose of fallen maple leaves thoroughly in autumn to break the spore cycle.", "Fungicides are usually unnecessary for established ornamental trees."],
        ["Leaf litter sanitation in fall is the most effective management practice."],
    ),
    "Peach | Peach Leaf Curl": (
        "Taphrina deformans", "Moderate",
        "Peach Leaf Curl causes emerging spring leaves to become thickened, puckered, blistered, and flushed bright reddish-purple before turning grayish and dropping.",
        ["Swollen, curled, blistered red-to-purple distortion on emerging spring leaves.", "Leaves thicken abnormally, turn silvery-powdery, and drop early."],
        "Cool wet spring weather washing overwintering fungal spores onto swelling buds.",
        ["Collect fallen curled leaves cleanly and prune weakened twigs cleanly.", "Critical preventive treatment must occur during winter dormancy BEFORE bud swell (never mid-season after curling appears)."],
        ["Maintain tree vigor with light compost mulch and irrigation after spring leaf drop."],
    ),
    "Plum | Plum Pocket Disease": (
        "Taphrina pruni", "Moderate",
        "Plum Pocket Disease infects young developing fruitlets and shoots, causing hollow, swollen, bladder-like pale distorted pods lacking normal stones.",
        ["Young plums swell rapidly into elongated hollow, spongy pale pouches.", "Shoots and adjacent leaves may also curl or thicken slightly before turning gray-powdery."],
        "Cool damp spring weather activating overwintered fungal spores on dormant bark scales.",
        ["Pick off and destroy deformed bladder fruits before spores mature on their surface.", "Plan preventive dormant-bud sanitation sprays prior to spring budbreak per local orchard guides."],
        ["Prune out malformed twigs and destroy fallen infected fruits cleanly."],
    ),
    "Rice | Rice Blast": (
        "Magnaporthe oryzae", "High",
        "Rice Blast is a major fungal rice disease causing diamond- or spindle-shaped lesions with whitish-gray centers and dark brown borders; neck blast threatens panicle grain fill.",
        ["Spindle/diamond-shaped spots with gray-white centers and reddish-brown margins.", "Severe infection kills whole tillers or causes 'neck rot' with chaffy empty panicles."],
        "Cool humid nights, heavy dew, upland water stress, and excessive nitrogen applications.",
        ["Use resistant paddy varieties, avoid excessive split nitrogen doses, and keep shallow continuous flooding rather than drought stress.", "Use clean treated seed and remove collateral grassy weeds."],
        ["Pseudomonas fluorescens / Bacillus bio-formulations alongside balanced silicon-potassium fertility; consult KVK promptly if neck blast threatens."],
    ),
    "Rice | Sheath Blight": (
        "Rhizoctonia solani", "High",
        "Rice Sheath Blight creates large oval greenish-gray water-soaked lesions with brown rims ('cobra skin' pattern) starting on lower leaf sheaths above the waterline.",
        ["Oval greenish-gray lesions turning straw-colored with irregular dark brown borders on lower sheaths.", "Tiny brown mustard-seed sclerotia loosely attached near lesions."],
        "High planting density, excessive nitrogen, and warm humid canopy conditions floating sclerotia across paddy water.",
        ["Use wider spacing, balanced split nitrogen + potash nutrition, and drain stagnant water periodically.", "Clear bund weeds and plow straw under after harvest."],
        ["Soil/foliar application of Trichoderma viride or Pseudomonas fluorescens as advised by KVK."],
    ),
    "Squash | Powdery Mildew": (
        "Podosphaera xanthii", "Moderate",
        "Squash Powdery Mildew coats upper and lower leaf blades with talcum-like white powdery fungal colonies, speeding senescence and exposing fruit to sunscald.",
        ["Circular white talcum-like powdery spots on older leaves spreading to petioles.", "Leaves gradually turn yellow, papery brown, and collapse."],
        "Airborne conidia thriving in warm dry-to-humid crowded canopies even without free rain.",
        ["Plant powdery-mildew-tolerant varieties, keep rows spaced cleanly, and prune dense shaded older leaves.", "Remove dead vines promptly post-harvest."],
        ["Early morning applications of wettable sulfur, potassium bicarbonate, or neem oil before severe canopy coverage."],
    ),
    "Strawberry | Anthracnose": (
        "Colletotrichum acutatum", "High",
        "Strawberry Anthracnose produces black sunken spots on runners, petioles, and fruit alongside small black leaf spots and sudden crown wilt.",
        ["Small circular gray-black leaf spots and sunken dark runner girdles.", "Firm dark sunken spots on green/ripe fruit producing salmon-pink spore ooze in wet weather."],
        "Splashing rain or overhead irrigation spreading sticky conidia from infected crowns and transplants.",
        ["Use certified clean transplants, plant on black/straw plastic mulch to reduce soil splash, and drip-irrigate.", "Harvest and discard rotted fruit outside the patch immediately."],
        ["Strict sanitation and drip watering; seek local extension advice for transplant crown dips."],
    ),
    "Strawberry | Leaf Scorch": (
        "Diplocarpon earlianum", "Moderate",
        "Strawberry Leaf Scorch causes numerous irregular dark purple blotches without white centers that coalesce until leaves curl upward and appear burned or scorched.",
        ["Small dark purple blotches scattered across upper leaves (lacking the white center of common leaf spot).", "Blotches merge until leaf margins turn reddish-brown, dry, and curl upward."],
        "Warm humid weather splashing spores from overwintered strawberry foliage.",
        ["Renovate beds after harvest by removing older scorched leaves, ensure good row ventilation, and switch to drip irrigation.", "Plant Leaf-Scorch-resistant cultivars."],
        ["Sanitation mowing and bio-fungicides where heavy foliage infection persists."],
    ),
    "Sweet Basil | Downy Mildew": (
        "Peronospora belbahrii", "High",
        "Sweet Basil Downy Mildew causes yellowing between leaf veins resembling nitrogen deficiency, paired with diagnostic dark purplish-gray fuzzy spore carpets underneath.",
        ["Yellowing bounded loosely between major veins on older basil leaves.", "Dark grayish-purple dusty sporulation visible strictly on the leaf underside."],
        "Infected seed/transplants and wind-blown sporangia during high humidity and mild nights.",
        ["Grow downy-mildew-resistant basil varieties (e.g., Rutgers/Prospera series), avoid overhead watering, and harvest early if spread begins.", "Ensure warm, well-ventilated greenhouse/garden airflow."],
        ["Use clean spacing and certified seed; remove symptomatic stems immediately."],
    ),
    "Tobacco | Tobacco Mosaic Virus": (
        "Tobacco mosaic virus (TMV)", "Moderate",
        "Tobacco Mosaic Virus creates distinct light-and-dark green patchwork mosaic mottling, leaf puckering, and narrow shoestring malformation across leaves.",
        ["Sharp light-green and dark-green mosaic mottling across young leaves.", "Blistered 'dark green islands', leaf malformation, and stunted plants."],
        "Extremely heat-stable virus transmitted mechanically by hands, tools, contaminated tobacco smoke/products, and infected soil debris.",
        ["Wash hands thoroughly with soap/skim-milk solution before handling seedlings and prohibit tobacco products near nurseries.", "Rogue out infected plants carefully and sanitize tools with trisodium phosphate."],
        ["No cure exists for TMV; mechanical hygiene and resistant varieties are essential."],
    ),
    "Tomato | Leaf Mold": (
        "Passalora fulva", "Moderate",
        "Tomato Leaf Mold causes pale greenish-yellow patches on the upper leaf surface accompanied by olive-green to velvety brownish-purple fungal growth underneath.",
        ["Pale green-to-yellow blotches on upper surfaces of lower leaves.", "Velvety olive-green to grayish-purple spore mats directly beneath on leaf undersides."],
        "High relative humidity (>85%) common in unventilated polyhouses, shade nets, and dense trellised tomato rows.",
        ["Ventilate greenhouses aggressively to keep humidity <85%, prune lower suckers, and water at soil level.", "Destroy infected residue and sanitize polyhouse surfaces between crops."],
        ["Bacillus subtilis bio-protectants and aggressive canopy humidity reduction."],
    ),
    "Tomato | Septoria Leaf Spot": (
        "Septoria lycopersici", "Moderate",
        "Tomato Septoria Leaf Spot produces numerous small circular spots (2–5 mm) with dark brown rims and distinctive tan-gray centers dotted with tiny black pycnidia specks.",
        ["Numerous small uniform circular spots with dark borders and pale gray centers on older lower leaves.", "Affected leaves turn yellow around spots and drop progressively from the bottom up."],
        "Rain splash from overwintered soil debris and solanaceous weeds (e.g., horse nettle) in warm humid weather.",
        ["Mulch soil beneath tomato plants, stake/prune bottom leaves 30 cm off ground, and water strictly at the root zone.", "Practice 2–3 year rotation away from tomato/potato."],
        ["Preventive bio-fungicides or organic copper soaps combined with strict lower-leaf pruning and mulching."],
    ),
    "Tomato | Tomato Mosaic Virus": (
        "Tomato mosaic virus (ToMV)", "Moderate",
        "Tomato Mosaic Virus causes light and dark green mottled foliage, fern-like narrow leaflets, and occasional internal browning of fruit.",
        ["Mottled light/dark green patches and fern-like narrowing of young leaflets.", "Mild leaf distortion and uneven fruit ripening."],
        "Seed-borne and mechanically transmitted by hands, pruning shears, stakes, and crop debris.",
        ["Sow heat- or bleach-treated seed from resistant cultivars, rogue symptomatic plants carefully, and wash hands/tools between rows.", "Rotate out of solanaceous beds and remove root debris cleanly."],
        ["Mechanical sanitation and resistant cultivars (Tm-2^2 resistance genes)."],
    ),
    "Tomato | Yellow Leaf Curl Virus": (
        "Tomato yellow leaf curl virus (TYLCV)", "High",
        "Tomato Yellow Leaf Curl Virus stunts plants severely, curling young upper leaves tightly upward into cup shapes with crisp yellow margins and massive flower drop.",
        ["Upward cupping and curling of small young leaves with yellowed margins.", "Severe stunting giving plants a bushy dwarf appearance and severe flower/fruit drop."],
        "Begomovirus transmitted persistently by the silverleaf whitefly (Bemisia tabaci).",
        ["Install fine insect-proof 50-mesh netting in nurseries, plant TYLCV-tolerant hybrids, and pull early-infected seedlings immediately.", "Deploy yellow sticky traps and eliminate nearby weed hosts."],
        ["Neem oil, Beauveria bassiana, or Lecanicillium lecanii targeted against whitefly nymphs under leaves."],
    ),
    "Zucchini | Zucchini Yellow Mosaic Virus": (
        "Zucchini yellow mosaic virus (ZYMV)", "High",
        "Zucchini Yellow Mosaic Virus produces dramatic yellow mosaic mottling, deep 'shoestring' narrowing of leaves, and severely knobby, misshapen green-blistered fruit.",
        ["Severe yellow mosaic mottling, blistering, and deep fern-like leaf strapping.", "Stunted vines producing bumpy, knobbly, unmarketable fruit."],
        "Potyvirus transmitted within seconds of probing by aphids and mechanically via cutting knives.",
        ["Use silver reflective mulch to repel aphids early, sanitize harvest knives frequently, and rogue early-infected vines.", "Control cucurbit weeds along field borders."],
        ["Horticultural stylet oils or neem sprays early against aphid stylet transmission; no viral cure exists."],
    ),
    # --- v1.3 expanded crops (Neem / Guava / Banana / Papaya / Coconut) ---
    "Neem | Alternaria Leaf Spot": (
        "Alternaria azadirachtae", "Moderate",
        "Neem Alternaria Leaf Spot forms dark brown circular necrotic spots with faint concentric rings, often surrounded by yellow halos on mature leaflets.",
        ["Dark brown circular to irregular spots with concentric zonation.", "Yellow chlorotic halos and premature leaflet drop under humid weather."],
        "Airborne Alternaria conidia infecting wounded or senescing neem foliage during warm humid periods.",
        ["Prune heavily infected twigs and clear fallen leaflets; avoid overhead irrigation.", "Maintain tree spacing and balanced potassium nutrition to reduce susceptibility."],
        ["Neem oil or Trichoderma-based bio-fungicide sprays applied during early lesion appearance."],
    ),
    "Neem | Dieback": (
        "Complex fungal/bacterial twig dieback", "High",
        "Neem Dieback causes progressive tip browning and dieback of shoots from the apex downward, with dry curled leaves remaining attached.",
        ["Progressive browning and drying of shoot tips from top downward.", "Dry curled leaves persisting on twigs and darkening of vascular tissue."],
        "Twig pathogens entering through pruning wounds, insect damage, or drought-stressed tissues.",
        ["Prune dieback branches 10-15 cm below the affected zone with sterilized tools and seal wounds.", "Avoid waterlogging and correct micronutrient deficiencies."],
        ["Copper-based bio-protectant paste on pruning wounds and field sanitation; consult KVK for severe cases."],
    ),
    "Neem | Leaf Blight": (
        "Fungal leaf blight complex", "Moderate",
        "Neem Leaf Blight produces irregular brown-to-gray blighted patches that expand from leaf margins and coalesce into large dried necrotic areas.",
        ["Irregular marginal to interveinal brown blighted patches.", "Rapid coalescing of lesions leading to leaf curl and defoliation."],
        "Warm humid foliage conditions and rain-splashed fungal spores.",
        ["Remove blighted leaves and improve canopy airflow through light pruning.", "Avoid overhead sprinkling and keep orchard floor free of infected debris."],
        ["Copper oxychloride-free bio-fungicides or neem-oil based sprays as preventive hygiene."],
    ),
    "Neem | Leaf Miners": (
        "Neem leaf miner (Acrocercops spp.)", "Moderate",
        "Neem Leaf Miners are insect larvae tunneling within leaf tissue, creating winding silvery-white serpentine mines and blotch patches.",
        ["Silvery winding serpentine mines or pale blotch tunnels inside leaf lamina.", "Distorted leaf margins and reduced photosynthetic area with mined tips."],
        "Adult moths lay eggs on tender leaves; larvae feed inside the leaf tissue creating mines.",
        ["Prune and destroy heavily mined shoots; conserve natural parasitoids and avoid broad-spectrum sprays.", "Place yellow sticky traps and monitor new flush growth."],
        ["Horticultural neem oil or azadirachtin sprays targeting early larval stages; hand-remove severely mined leaves."],
    ),
    "Neem | Leaf Miners and Powdery Mildew": (
        "Combined leaf miner damage and powdery mildew", "Moderate",
        "Neem leaves show concurrent silvery leaf-miner tunnels and white powdery mildew coating on the lamina surface.",
        ["Silvery winding leaf miner trails combined with white powdery fungal growth.", "Leaf distortion and chlorosis from combined insect and fungal stress."],
        "Overlapping leaf miner infestation and Erysiphe/oidium powdery mildew in humid foliage.",
        ["Prune affected shoots and improve air circulation; remove fallen mined leaves.", "Avoid excessive nitrogen and overhead wetting."],
        ["Neem oil or potassium bicarbonate bio-sprays combined with miner sanitation."],
    ),
    "Neem | Powdery Mildew": (
        "Erysiphe / Oidium spp.", "Moderate",
        "Neem Powdery Mildew produces white-to-gray talc-like powdery fungal patches on leaf surfaces, causing curling and dull chlorotic foliage.",
        ["White powdery talc-like patches on upper leaf surfaces.", "Leaf curling, dull chlorosis, and premature leaflet drop in severe cases."],
        "Powdery mildew fungi favored by warm days, cool nights, and high humidity.",
        ["Prune congested shoots for airflow and avoid overhead irrigation.", "Maintain balanced nutrition and remove heavily affected foliage."],
        ["Potassium bicarbonate or horticultural neem oil sprays during early infection."],
    ),
    "Guava | Cercospora Leaf Spot": (
        "Cercospora psidii", "Moderate",
        "Guava Cercospora Leaf Spot causes numerous small circular dark brown spots with gray centers and reddish-brown margins on leaves.",
        ["Small circular dark brown spots with grayish centers and darker borders.", "Heavy spotting leads to leaf yellowing and premature defoliation."],
        "Cercospora conidia spread by rain splash and wind in warm humid orchards.",
        ["Collect and destroy fallen leaves; prune low crowded branches for airflow.", "Avoid overhead irrigation and keep orchard floor clean."],
        ["Bio-fungicide sprays such as Bacillus or neem-based formulations for early season protection."],
    ),
    "Guava | Rust and Pest Damage": (
        "Combined rust (Puccinia psidii) and foliar pest damage", "Moderate",
        "Guava foliage shows yellow-orange rust pustules alongside chewing or sucking pest injury such as mottling, curling, and skeletonized patches.",
        ["Yellow to orange powdery rust pustules on leaf undersides.", "Pest chewing holes, mottling, or curled leaf margins."],
        "Rust spores spread by wind/rain and overlapping sap-sucking or chewing insect pests.",
        ["Prune affected shoots, remove fallen leaves, and monitor leaf undersides for pests.", "Avoid dense canopy humidity and excessive nitrogen."],
        ["Horticultural neem oil or sulfur-based bio-fungicide combined with pest sanitation."],
    ),
    "Guava | Pest Damage": (
        "Guava foliar pest complex", "Moderate",
        "Guava Pest Damage appears as irregular chewing holes, leaf curling, mottled stippling, or skeletonized areas caused by foliar insects.",
        ["Chewed holes, notched margins, or skeletonized leaf patches.", "Curled or distorted young leaves with mottled stippling."],
        "Chewing caterpillars, beetles, or sap-sucking pests attacking tender guava flushes.",
        ["Hand-remove visible pests and destroy heavily damaged shoots; conserve natural predators.", "Use yellow sticky traps and avoid excessive nitrogen flushes."],
        ["Neem oil or insecticidal soap targeted at early pest stages; consult KVK for severe infestations."],
    ),
    "Banana | Cordana Leaf Spot": (
        "Cordana musae", "Moderate",
        "Banana Cordana Leaf Spot produces oval brown lesions with dark margins and golden-yellow halos, mainly on older leaves in humid weather.",
        ["Oval to elliptical brown spots with dark brown borders and yellow halos.", "Lesions coalesce on older leaves causing extensive leaf drying."],
        "Fungal conidia spread by wind and rain splash onto older banana leaves.",
        ["Remove severely infected older leaves and improve plantation airflow.", "Avoid overhead irrigation and maintain balanced potassium nutrition."],
        ["Neem oil or bio-fungicide sprays for early infection; sanitation is primary."],
    ),
    "Banana | Pestalotiopsis": (
        "Pestalotiopsis spp.", "Moderate",
        "Banana Pestalotiopsis causes grayish-brown necrotic leaf spots with dark borders, often starting at leaf margins or wounds.",
        ["Grayish-brown necrotic spots with dark margins and concentric zones.", "Dry necrotic leaf tips and margin patches under humid stress."],
        "Fungal pathogen infecting stressed or wounded banana foliage during wet weather.",
        ["Remove affected leaves and clear debris; reduce leaf wetness and plant stress.", "Maintain balanced nutrition and proper spacing."],
        ["Bio-fungicide or neem-based sprays early; avoid unnecessary synthetic sprays."],
    ),
    "Banana | Sigatoka Leaf Spot": (
        "Pseudocercospora fijiensis / musicola", "High",
        "Banana Sigatoka Leaf Spot causes narrow brown-to-black streaks that enlarge into elliptical spots with gray centers and yellow halos.",
        ["Small dark streaks expanding into elongated spots with gray centers.", "Yellow halos and rapid coalescence causing widespread leaf necrosis."],
        "Airborne ascospores and conidia spread rapidly during warm humid rainy periods.",
        ["Remove infected leaves and improve plantation drainage and airflow.", "Avoid dense planting and overhead irrigation; monitor weekly."],
        ["Horticultural oil or bio-fungicide rotation for early stages; consult KVK for severe outbreaks."],
    ),
    "Papaya | Anthracnose": (
        "Colletotrichum gloeosporioides", "High",
        "Papaya Anthracnose causes dark brown sunken spots on leaves, petioles, and fruit, expanding rapidly in warm wet weather.",
        ["Dark brown irregular sunken necrotic spots on leaves and petioles.", "Spots coalesce and cause leaf blighting and fruit lesions."],
        "Colletotrichum conidia spread by rain splash from infected debris and fruit.",
        ["Remove infected leaves and fruit; sanitize pruning tools and avoid overhead watering.", "Keep canopy open and orchard floor free of fallen debris."],
        ["Neem oil or bio-fungicide sprays early; sanitation and resistant planting material."],
    ),
    "Papaya | Bacterial Spot": (
        "Xanthomonas spp.", "Moderate",
        "Papaya Bacterial Spot produces water-soaked angular dark spots on leaves that turn brown with yellow halos and may coalesce.",
        ["Water-soaked dark angular spots becoming brown with yellow halos.", "Leaf yellowing and premature drop under wet windy conditions."],
        "Bacterial pathogen spread by rain splash and contaminated tools or seed.",
        ["Avoid overhead irrigation and working in wet foliage; remove infected leaves.", "Use clean seed and sanitized tools; improve field drainage."],
        ["Copper-free bio-protectants and sanitation; avoid antibiotics; consult KVK for approved options."],
    ),
    "Papaya | Leaf Curl": (
        "Papaya leaf curl virus (PaLCuV)", "High",
        "Papaya Leaf Curl causes severe upward curling, crinkling, and narrowing of young leaves with vein thickening and stunted growth.",
        ["Upward curling and crinkling of young leaves with thickened veins.", "Stunted plants with reduced lamina and poor fruit set."],
        "Begomovirus transmitted by whitefly (Bemisia tabaci) and infected planting material.",
        ["Rogue out infected plants early and control whitefly vectors with sticky traps and barriers.", "Use healthy seedlings and remove weed hosts around the field."],
        ["Neem oil or insecticidal soap for whitefly suppression; no viral cure exists."],
    ),
    "Papaya | Mealybug": (
        "Papaya mealybug (Paracoccus marginatus)", "High",
        "Papaya Mealybug infestations form white cottony wax clusters on leaves, shoots, and fruit, causing chlorosis, curling, and sooty mould.",
        ["White cottony waxy colonies on leaf undersides, veins, and shoot tips.", "Leaf yellowing, curling, stunted growth, and sticky honeydew with sooty mould."],
        "Mealybug crawlers spread by wind, ants, and infested nursery plants.",
        ["Remove heavily infested shoots and control ants; conserve parasitoids like Acerophagus papayae.", "Avoid excessive nitrogen flushes and inspect new growth weekly."],
        ["Neem oil or insecticidal soap targeted at crawlers; hand-remove small colonies."],
    ),
    "Papaya | Mite Disease": (
        "Papaya leaf mite complex (Tetranychus / Eriophyes spp.)", "Moderate",
        "Papaya Mite Disease produces fine yellow stippling, bronzing, and downward curling of leaves with silky webbing on undersides.",
        ["Fine yellow to bronze stippling across leaf lamina.", "Leaf curling, russeting, and fine webbing under severe infestations."],
        "Spider or gall mites multiplying rapidly in hot dry weather.",
        ["Spray water on leaf undersides and maintain field humidity; remove severely affected leaves.", "Conserve predatory mites and avoid dusty field margins."],
        ["Horticultural neem oil or sulfur-based miticide for early stages; consult KVK for severe cases."],
    ),
    "Papaya | Mosaic": (
        "Papaya mosaic / ringspot virus complex", "High",
        "Papaya Mosaic produces mottled yellow-green mosaic patterns, leaf distortion, and stunted growth with reduced fruit quality.",
        ["Yellow-green mosaic mottling and blistering on leaves.", "Leaf narrowing, distortion, and stunted plant growth."],
        "Viral infection transmitted by aphids, whiteflies, or infected planting material.",
        ["Rogue out infected plants and control aphid/whitefly vectors.", "Use certified virus-free seedlings and remove weed hosts."],
        ["Vector suppression with neem oil or insecticidal soap; no viral cure exists."],
    ),
    "Papaya | Ringspot": (
        "Papaya ringspot virus (PRSV)", "High",
        "Papaya Ringspot causes distinctive concentric dark green rings and mottling on leaves, water-soaked streaks on stems, and rings on fruit.",
        ["Concentric green rings and yellow mosaic mottling on leaves.", "Leaf distortion, stunted growth, and ring-spotted fruit."],
        "Potyvirus transmitted non-persistently by aphids and through infected seedlings.",
        ["Remove infected plants promptly and control aphid vectors early.", "Plant virus-free seedlings and avoid overlapping susceptible crops."],
        ["Horticultural oils or insecticidal soap for aphid suppression; no viral cure exists."],
    ),
    "Coconut | Bud Root Dropping": (
        "Phytoplasma / fungal bud rot complex", "High",
        "Coconut Bud Root Dropping causes premature dropping of young nuts and rotting of the growing bud, with yellowing and wilting of the crown.",
        ["Premature dropping of young coconuts and browning of the crown.", "Yellowing and wilting of emerging fronds with foul-smelling bud tissue."],
        "Soil-borne pathogens or phytoplasma entering the bud through wounds and waterlogged roots.",
        ["Improve drainage around the root zone and avoid wounding the crown.", "Remove severely affected palms and sanitize tools; avoid overhead irrigation on the bud."],
        ["Field sanitation and balanced nutrition; consult KVK for approved palm management."],
    ),
    "Coconut | Bud Rot": (
        "Phytophthora palmivora", "High",
        "Coconut Bud Rot rots the tender bud and surrounding fronds, turning them yellow-brown and collapsing the crown.",
        ["Yellowing and browning of the central bud with foul odour.", "Collapse of young fronds and progressive crown rot."],
        "Phytophthora oospores spread by rain splash and wind during wet monsoon periods.",
        ["Remove affected bud tissue and apply bio-fungicide paste; improve drainage.", "Avoid crown injuries and reduce overhead moisture during wet season."],
        ["Copper-free bio-fungicide or Bordeaux-type sanitation paste; consult KVK for dosage."],
    ),
    "Coconut | Gray Leaf Spot": (
        "Pestalotiopsis palmarum", "Moderate",
        "Coconut Gray Leaf Spot produces elongated grayish-white lesions with dark brown margins on leaflets, often coalescing in humid weather.",
        ["Grayish-white elongated spots with dark brown borders on leaflets.", "Leaflet drying and tattering when lesions coalesce."],
        "Fungal spores spread by wind and rain splash onto coconut leaflets.",
        ["Remove heavily infected fronds and improve air circulation; avoid overhead irrigation.", "Maintain balanced potassium and magnesium nutrition."],
        ["Bio-fungicide or neem-oil based sprays early; sanitation of fallen fronds."],
    ),
    "Coconut | Leaf Rot": (
        "Fungal leaf rot complex", "Moderate",
        "Coconut Leaf Rot causes water-soaked brownish lesions on young fronds that turn black and rot, causing the spear leaf to collapse.",
        ["Water-soaked brown to black lesions on emerging fronds.", "Rotting and collapse of the spear leaf and young leaflets."],
        "Fungal pathogens entering tender tissue during wet humid weather and bud injury.",
        ["Improve drainage and airflow; remove affected fronds and debris.", "Avoid wounding the crown and maintain balanced nutrition."],
        ["Field sanitation and bio-fungicide paste; consult KVK for severe outbreaks."],
    ),
    "Coconut | Stem Bleeding": (
        "Thielaviopsis paradoxa (Chalara paradoxa)", "High",
        "Coconut Stem Bleeding causes dark reddish-brown oozing from trunk cracks and progressive internal decay, weakening the palm.",
        ["Dark reddish-brown liquid oozing from vertical trunk fissures.", "Trunk decay, crown yellowing, and reduced nut production."],
        "Fungal pathogen entering trunk wounds via pruning cuts or insect damage.",
        ["Avoid trunk wounds and sanitize cutting tools; remove oozing tissue and apply bio-fungicide paste.", "Improve palm nutrition and monitor affected trunks regularly."],
        ["Sanitation and bio-fungicide paste; consult KVK for approved palm treatment."],
    ),
}


def _resolve_disease_info(predicted_class: str):
    """Resolves either v1 ('Crop___Disease') or v1.1 ('Species | Disease') labels without fabricating chemicals."""
    mapped_v1 = _V11_TO_V1_KEY.get(predicted_class)
    if mapped_v1 and mapped_v1 in DISEASE_DB:
        return DISEASE_DB[mapped_v1], mapped_v1, True

    if predicted_class in DISEASE_DB:
        return DISEASE_DB[predicted_class], predicted_class, True

    raw_pc = str(predicted_class or "").strip()
    sp_name = dis_label = None
    if " | " in raw_pc:
        sp_name, dis_label = [p.strip() for p in raw_pc.split(" | ", 1)]
    elif "___" in raw_pc:
        sp_part, dis_part = raw_pc.split("___", 1)
        sp_name = sp_part.replace("_", " ").strip()
        dis_label = dis_part.replace("_", " ").strip()

    if sp_name and dis_label:
        bot_sci, bot_fam, bot_cat = _SPECIES_BOTANY.get(sp_name, ("Agricultural Crop", "Angiosperms", "FOOD_CROP"))
        if dis_label.lower() == "healthy":
            return {
                "disease": f"Healthy {sp_name}",
                "crop": sp_name,
                "host_species": sp_name,
                "botanical_name": bot_sci,
                "plant_family": bot_fam,
                "category": bot_cat,
                "scientific_name": "N/A (Healthy Specimen)",
                "status": "Healthy",
                "severity": "None",
                "symptoms": ["No infectious spots, blights, pustules, or viral mottling detected on visible foliage."],
                "causes": "Healthy plant tissue showing normal chlorophyll pigmentation.",
                "cultural_management": [
                    f"Continue consistent root-zone irrigation and balanced fertilization for {sp_name}.",
                    "Scout new shoots weekly and keep spacing open for clean air movement.",
                ],
                "organic_remedies": ["No pathogen treatment needed; maintain preventive soil organic matter and mulching."],
                "chemical_remedies": [],
                "tank_mix": "No chemical sprays required for healthy foliage.",
                "source": "FloraScan Botanical & Agronomy Reference",
            }, predicted_class, False

        prof = _V11_DISEASE_PROFILES.get(raw_pc) or _V11_DISEASE_PROFILES.get(f"{sp_name} | {dis_label}")
        if not prof:
            target_low = f"{sp_name} | {dis_label}".lower()
            for pk, pv in _V11_DISEASE_PROFILES.items():
                if pk.lower() == target_low:
                    dis_label = pk.split(" | ", 1)[1]
                    prof = pv
                    break
        if prof:
            pathogen_sci, sev, desc, symps, causes, cultural, organic = prof
            return {
                "disease": dis_label,
                "crop": sp_name,
                "host_species": sp_name,
                "botanical_name": bot_sci,
                "plant_family": bot_fam,
                "category": bot_cat,
                "scientific_name": pathogen_sci,
                "status": "Diseased",
                "severity": sev,
                "morphological_indicators": {"description": desc},
                "symptoms": symps,
                "causes": causes,
                "cultural_management": cultural,
                "organic_remedies": organic,
                "chemical_remedies": [],
                "tank_mix": "Consult a local Krishi Vigyan Kendra (KVK) or licensed agronomist for approved crop-specific label dosages.",
                "source": "FloraScan Plant Pathology Knowledge Base (Non-Chemical IPM Advisory)",
            }, predicted_class, False

    sp_fallback = predicted_class.split(" | ")[0] if " | " in str(predicted_class or "") else (
        predicted_class.split("___")[0] if "___" in str(predicted_class or "") else "Unknown"
    )
    bot_sci, bot_fam, bot_cat = _SPECIES_BOTANY.get(sp_fallback, ("Agricultural Crop", "Angiosperms", "FOOD_CROP"))
    return {
        "disease": predicted_class.split(" | ")[-1] if " | " in str(predicted_class or "") else predicted_class.replace("___", " ").replace("_", " "),
        "crop": sp_fallback,
        "host_species": sp_fallback,
        "botanical_name": bot_sci,
        "plant_family": bot_fam,
        "category": bot_cat,
        "scientific_name": "N/A",
        "status": "Unknown",
        "severity": "Unassessed",
        "symptoms": ["Unspecified foliar symptoms observed."],
        "causes": "Etiological cause requires field or laboratory confirmation.",
        "cultural_management": ["Prune visibly diseased tissue cleanly and monitor nearby plants."],
        "organic_remedies": ["Prioritize field sanitation and consult local agricultural extension guidance."],
        "chemical_remedies": [],
        "source": "FloraScan Extension Advisory",
    }, predicted_class, False


def generate_clarification_prompt(top_hosts: list, top_predictions: list, morphology: dict = None) -> dict:
    """
    Constructs an interactive clarification question when confidence is borderline.
    """
    if not top_hosts or len(top_hosts) < 2:
        return {"needed": False}

    host1, conf1 = top_hosts[0]["host"], top_hosts[0]["confidence"]
    host2, conf2 = top_hosts[1]["host"], top_hosts[1]["confidence"]

    if conf1 >= 0.85 and (conf1 - conf2) > 0.30:
        return {"needed": False}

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
    key_l = f"{predicted_class or ''} {disease_name or ''}".lower()
    sci_l = str(info.get("scientific_name") or "").lower()
    causes_txt = str(info.get("causes") or "")

    if is_healthy:
        category_type = "Healthy"
    elif any(k in key_l for k in ("pest damage", "gall midge", "cutting weevil", "leaf miners", "mealybug", "mite disease")):
        category_type = "Pest"
    elif any(k in key_l or k in sci_l for k in ("virus", "mosaic", "leafroll", "tylcv", "zymv", "tmv", "tomv", "bcmv", "glrav", "lmv", "begomovirus", "potyvirus", "ilarvirus")):
        category_type = "Viral"
    elif any(k in key_l or k in sci_l for k in ("bacterial", "halo blight", "angular leaf spot", "canker", "greening", "xanthomonas", "pseudomonas", "erwinia", "liberibacter")):
        category_type = "Bacterial"
    elif any(k in key_l or k in sci_l for k in ("late_blight", "late blight", "downy", "cavity spot", "phytophthora", "peronospora", "hyaloperonospora", "plasmopara", "bremia", "pythium", "oomycete")) or "oomycete" in causes_txt.lower():
        category_type = "Oomycete (Fungal-like)"
    elif any(k in key_l or k in sci_l for k in ("blight", "scab", "rot", "spot", "mildew", "rust", "smut", "curl", "pocket", "scorch", "anthracnose", "wilt", "blast", "mold", "alternaria", "diplocarpon", "venturia", "botryosphaeria", "cercospora", "rhizoctonia", "fusarium", "puccinia", "taphrina", "magnaporthe", "septoria")):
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
    if "citrus_greening" in key_l or "citrus greening" in key_l or "liberibacter" in sci_l:
        env = "Warm tropical/subtropical orchards favoring Asian citrus psyllid (Diaphorina citri) breeding flushes."
        trans = "Transmitted persistently by the Asian citrus psyllid vector and by infected budwood/grafting."
        prog = "Asymmetric blotchy mottling spreads systemically via phloem, causing twig dieback, root decline, and premature fruit drop."
        imp = "Severe multi-season decline with small, lopsided, bitter fruit and irreversible tree stunting if unmanaged."
        imm = [
            "Inspect young flush shoots immediately with a hand lens for Asian citrus psyllid nymphs and adults.",
            "Do not take cuttings or budwood from affected trees to propagate elsewhere.",
            "Mark suspected trees and contact a state horticulture department or KVK lab for PCR confirmation before removal.",
        ]
    elif category_type == "Viral":
        env = "Warm weather supporting insect vector activity (aphids, whiteflies, mealybugs) or contaminated mechanical handling."
        trans = "Sap-feeding vectors, infected seed/vegetative planting material, or contaminated tools and hands."
        prog = "Systemic foliar mosaic, curling, or stunting; infected plants remain carriers throughout their season."
        imp = "Stunted growth, poor fruit set, and deformed produce if infected early in vegetative growth."
        imm = [
            f"Isolate or rogue severely symptomatic young {crop_name} plants safely so vectors do not spread virus.",
            "Sanitize pruning tools and wash hands thoroughly before handling healthy rows.",
            "Inspect undersides of leaves for aphids, whiteflies, or mealybugs and manage vectors promptly.",
        ]
    elif "late_blight" in key_l or "late blight" in key_l or "phytophthora" in sci_l:
        env = "Cool temperatures (15–20°C), fog, drizzle, and relative humidity >90% allowing rapid sporangia germination."
        trans = "Wind-blown sporangia from neighboring fields, volunteer tubers/vines, and splashing rain or overhead sprinklers."
        prog = "Can destroy entire foliage and stems within 3–7 days under wet conditions if left unchecked."
        imp = "Rapid canopy collapse, stem blackening, and severe fruit/tuber rot leading to high crop loss."
        imm = [
            "Inspect neighboring plants immediately for greasy dark lesions and white sporulation on leaf undersides.",
            "Halt overhead irrigation immediately and harvest mature healthy fruit before blight reaches stems.",
            "Bag and remove severely blighted plants from the field instead of composting them.",
        ]
    elif category_type == "Bacterial":
        env = "Warm, humid or rainy weather with wind-driven rain splash and prolonged leaf wetness."
        trans = "Contaminated seed/transplants, rain splash, insect wounds, and working in wet fields."
        prog = "Water-soaked lesions coalesce into scorched necrotic foliage, causing flower abortion and fruit spotting."
        imp = "Defoliation exposes fruit to sunscald and reduces marketable yield."
        imm = [
            "Stop field pruning, tying, or harvesting while foliage is wet to avoid mechanically spreading bacteria.",
            "Isolate affected seedlings or severely infected boundary plants and sanitize tools with 70% alcohol.",
            "Switch exclusively to drip/furrow watering so soil splash onto lower leaves ceases.",
        ]
    elif "black_spot" in key_l or "black spot" in key_l or "diplocarpon" in sci_l:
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
    info, desc_key, has_v1_prescription_db = _resolve_disease_info(predicted_class)

    disease_name = info.get("disease", predicted_class)
    crop_name = info.get("crop", "Plant")
    host_species = info.get("host_species", crop_name)
    botanical_name = info.get("botanical_name", "N/A")
    category = info.get("category", "FOOD_CROP")
    is_healthy = "healthy" in str(predicted_class or "").lower()

    # Description synthesis
    default_desc = (
        f"{crop_name} foliage appears healthy with uniform natural pigmentation and no visible infectious lesions or pest feeding damage."
        if is_healthy
        else f"{disease_name} affecting {crop_name} foliage."
    )
    description = DISEASE_DESCRIPTIONS.get(
        desc_key,
        info.get("morphological_indicators", {}).get("description", default_desc)
    )

    # 1. Out-of-Distribution or Non-Agricultural Object handling
    if is_ood or category == "NON_AGRICULTURAL" or desc_key == "Background___unrecognized":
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

    # 2. Determine Diagnostic Status based on calibrated confidence
    is_healthy_verified = bool(is_healthy and confidence >= MODERATE_CONFIDENCE_THRESHOLD)
    if is_healthy_verified:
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

    # 3. Chemical Treatments Gating (<65% confidence withheld, and never fabricated for classes without verified label DB)
    raw_chem_list = info.get("chemical_remedies", []) or []
    chemical_treatments_allowed = bool(
        not is_healthy_verified
        and status_code in ["confirmed", "likely"]
        and len(raw_chem_list) > 0
    )
    chemical_notice = None
    chem_list = raw_chem_list if chemical_treatments_allowed else []

    if status_code == "uncertain":
        chemical_treatments_allowed = False
        chemical_notice = (
            "Chemical treatments are suppressed due to uncertain prediction confidence (<65%). "
            "To prevent inappropriate pesticide usage, FloraScan AI requires a confirmed or likely "
            "diagnosis (>=65%) before recommending chemical controls. Please upload a clearer leaf image."
        )
        chemical_overview = chemical_notice
    elif is_healthy_verified:
        chemical_notice = (
            f"No chemical fungicides are required. {crop_name} foliage appears healthy — "
            "maintain balanced nutrition, clean airflow, and preventive organic care."
        )
        chemical_overview = "No synthetic fungicides needed for healthy foliage."
    elif chem_list:
        names = ", ".join(r.get("name", "") for r in chem_list[:2] if r.get("name"))
        chemical_overview = f"Recommended FRAC-stewarded targeted options for {disease_name} on {crop_name}: {names}."
    elif status_code in ["confirmed", "likely"]:
        chemical_notice = (
            f"Automated synthetic chemical dosages are unavailable for {disease_name} on {crop_name}; "
            "apply cultural sanitation/IPM measures and consult a local KVK or licensed agronomist for registered product rates."
        )
        chemical_overview = f"Prioritize sanitation and biological management for {disease_name} on {crop_name}; consult KVK for chemical label rates."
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
        "is_healthy": is_healthy_verified,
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
        "prescription_available": bool(has_v1_prescription_db and len(raw_chem_list) > 0),
        "treatment_availability": (
            "none_required" if is_healthy_verified
            else ("full_prescription" if (has_v1_prescription_db and len(raw_chem_list) > 0) else "general_management")
        ),
        "safety_message": safety_message,
        "clarification": clarification,
        "source": info.get("source", "FloraScan Extension Advisory")
    }
