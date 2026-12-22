# FloraScan AI — Complete Read-Only Dataset & Trained Model Audit
## 1. Inspected Artifacts & Google Drive Status
- **Dataset Directories:** `plant_disease_system/dataset` (`597` images, `19.20 MB`), `plant_disease_system/raw_species_pilot` (`625` images, `91.81 MB`), `plant_disease_system/prepared_species_pilot` (`624` images, `46.34 MB`), plus referenced `PlantWild_v2` images (`17,759` clean rows, `2,511.00 MB` raw on disk).
- **Manifests & Mappings:** `plant_disease_system/species_pipeline/species_manifest.json` (`30` planned target species), `plant_disease_system/diseases.json` (`20` prescription keys), `plant_disease_system/leafvision_class_mapping.json` (`38` species/background, `92` diseases, `3` health states), `plant_disease_system/reports/clean_unified_splits.jsonl` (`18,966` zero-leak rows).
- **Colab Dataset Archive:** `plant_disease_system/florascan_colab_dataset.zip` (`572.21 MB`, `18,966` JPEG entries matching `18,966` split rows).
- **Checkpoints Audited (10 total):**
  - **Active GPU Production Checkpoint (`v1.1`):** `plant_disease_system/models/alt_backbone_efficientnet_b0.pth` (`18.41 MB`, `FloraScan-Alt-efficientnet_b0-FullGPU-v1.1`, `38` species, `92` diseases, `3` health labels).
  - **Legacy Stage-2 Disease & Prescription Checkpoint (`v1.0`):** `plant_disease_system/models/florascan_model.pth` (`4.24 MB`, `FloraScan-MobileNetV3-v1.0`, `17` classes across `6` crops + `Background`).
  - **Legacy / Backup / Multi-Task Variants:** `alt_backbone_resnet18.pth` (`44.06 MB`), `backups/alt_backbone_efficientnet_b0_cpu_pilot_bak.pth` (`18.43 MB`), `florascan_v2_multitask.pth` / `florascan_v2_ft_candidate.pth` (`4.79 MB`, `38` species / `92` diseases), `florascan_v2_baseline_frozen.pth` (`4.78 MB`), `florascan_v2_int8.pth` (`3.93 MB`), `florascan_v2_traced.pt` (`4.97 MB`), `plant_model.pth` (`8.73 MB`, 4-class raw weights).
- **Google Drive (`MyDrive/FloraScan_Phase8_Training/`):** **Inaccessible / Unverified** — Google OAuth2 consent in Phase 3 is still pending browser completion, so Google Drive contents were not fabricated or assumed.

## 2. Total Dataset Statistics
- **Total Unique Plant Species in Clean Dataset & v1.1 Checkpoint:** `37` plant species (+ `1` `Background` class = `38` classes; `18` additional manifest/requested Indian crops have `0` dedicated images).
- **Total Disease Classes:** `92` classes across `34` plant species in `v1.1`/`v2` (`17` classes across `6` crops + `Background` in legacy `v1.0`; `20` keys across `7` crops + `Background` in `diseases.json`).
- **Total Healthy Images (clean splits / raw scanned):** `7,935` clean (`8,050` raw scanned).
- **Total Diseased Images (clean splits / raw scanned):** `10,385` clean (`11,054` raw scanned).
- **Total Unknown-Health Pilot + Background Images:** `646` (`Hibiscus 124`, `Mango 125`, `Neem 125`, `Rose pilot 125`, `Tomato pilot 123`, `Background 24`).
- **Total Training Images (`split=train`):** `13,367` (`70.48%`).
- **Total Validation Images (`split=validation`):** `1,900` (`10.02%`).
- **Total Testing Images (`split=test`):** `3,699` (`19.50%`).
- **Total Unique Clean Images:** `18,966` (`18,966` unique paths and `18,966` unique SHA-256 hashes; `19,763` scanned raw files prior to leak/conflict quarantine).
- **Total Dataset Storage Size:** `2,576.14 MB` (`2.52 GB`) across the `18,966` raw source images referenced in `clean_unified_splits.jsonl` (`PlantWild_v2`: `2,511.00 MB`, `SpeciesPilot`: `46.27 MB`, `Local17`: `18.86 MB`); `572.21 MB` compressed in `florascan_colab_dataset.zip`; `157.35 MB` inside local repo dataset folders.

## 3. Complete Plant-Wise Table (All 38 Model/Dataset Classes + 18 Missing / Manifest Plants)
| # | Plant Name | Scientific Name | Category | Healthy | Diseased | Unknown/Bg | Train | Val | Test | Total | Disease Classes | Available Disease Names | Model Training Status | Per-Class Accuracy (`v1.1` / `n`) |
|---:|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---|
| 1 | Apple | *Malus domestica* | Fruits | 473 | 988 | 0 | 1029 | 149 | 283 | 1461 | 5 | Apple Mosaic Virus; Apple Scab; Black Rot; Cedar Apple Rust; Healthy | Trained (v1.1 38-sp + v1.0 Disease + diseases.json Prescription) | 71.02% (F1=0.7599, n=283) |
| 2 | Banana | *Musa spp.* | Fruits | 243 | 211 | 0 | 320 | 44 | 90 | 454 | 2 | Healthy; Panama Disease (Fusarium Wilt) | Trained (v1.1 Species & Disease logits; Diagnosis withheld in runtime & No diseases.json) | 95.56% (F1=0.9247, n=90) |
| 3 | Bean | *Phaseolus vulgaris* | Vegetables | 248 | 383 | 0 | 448 | 60 | 123 | 631 | 4 | Bean Mosaic Virus; Bean Rust; Halo Blight; Healthy | Trained (v1.1 Species & Disease logits; Diagnosis withheld in runtime & No diseases.json) | 60.16% (F1=0.5804, n=123) |
| 4 | Blueberry | *Vaccinium spp.* | Fruits | 280 | 108 | 0 | 272 | 38 | 78 | 388 | 2 | Blueberry Rust; Healthy | Trained (v1.1 Species & Disease logits; Diagnosis withheld in runtime & No diseases.json) | 70.51% (F1=0.7006, n=78) |
| 5 | Brinjal / Eggplant | *Solanum melongena* | Vegetables | 240 | 77 | 0 | 222 | 32 | 63 | 317 | 2 | Cercospora Leaf Spot; Healthy | Trained (v1.1 Species & Disease logits; Diagnosis withheld in runtime & No diseases.json) | 76.19% (F1=0.7500, n=63) |
| 6 | Broccoli | *Brassica oleracea var. italica* | Vegetables | 266 | 59 | 0 | 229 | 31 | 65 | 325 | 2 | Downy Mildew; Healthy | Trained (v1.1 Species & Disease logits; Diagnosis withheld in runtime & No diseases.json) | 70.77% (F1=0.7419, n=65) |
| 7 | Cabbage | *Brassica oleracea var. capitata* | Vegetables | 455 | 103 | 0 | 391 | 55 | 112 | 558 | 2 | Alternaria Leaf Spot; Healthy | Trained (v1.1 Species & Disease logits; Diagnosis withheld in runtime & No diseases.json) | 78.57% (F1=0.7489, n=112) |
| 8 | Carrot | *Daucus carota* | Vegetables | 0 | 74 | 0 | 53 | 7 | 14 | 74 | 1 | Cavity Spot | Trained (v1.1 Species & Disease logits; Diagnosis withheld in runtime & No diseases.json) | 100.00% (F1=0.9032, n=14) |
| 9 | Cauliflower | *Brassica oleracea var. botrytis* | Vegetables | 192 | 68 | 0 | 181 | 27 | 52 | 260 | 2 | Alternaria Leaf Spot; Healthy | Trained (v1.1 Species & Disease logits; Diagnosis withheld in runtime & No diseases.json) | 73.08% (F1=0.7238, n=52) |
| 10 | Celery | *Apium graveolens* | Vegetables | 210 | 90 | 0 | 211 | 28 | 61 | 300 | 3 | Anthracnose; Early Blight; Healthy | Trained (v1.1 Species & Disease logits; Diagnosis withheld in runtime & No diseases.json) | 80.33% (F1=0.8167, n=61) |
| 11 | Cherry | *Prunus spp.* | Fruits | 281 | 326 | 0 | 430 | 59 | 118 | 607 | 3 | Cherry Leaf Spot; Healthy; Powdery Mildew | Trained (v1.1 Species & Disease logits; Diagnosis withheld in runtime & No diseases.json) | 61.02% (F1=0.6234, n=118) |
| 12 | Citrus | *Citrus spp.* | Fruits | 34 | 792 | 0 | 581 | 86 | 159 | 826 | 3 | Citrus Canker; Citrus Greening (HLB); Healthy | Trained (v1.1 38-sp + v1.0 Disease + diseases.json Prescription) | 88.05% (F1=0.8511, n=159) |
| 13 | Coffee | *Coffea spp.* | Agricultural crops | 137 | 184 | 0 | 226 | 32 | 63 | 321 | 2 | Coffee Leaf Rust; Healthy | Trained (v1.1 Species & Disease logits; Diagnosis withheld in runtime & No diseases.json) | 88.89% (F1=0.8615, n=63) |
| 14 | Cucumber | *Cucumis sativus* | Vegetables | 343 | 599 | 0 | 668 | 90 | 184 | 942 | 4 | Angular Leaf Spot; Bacterial Wilt; Healthy; Powdery Mildew | Trained (v1.1 Species & Disease + diseases.json; not in v1.0 .pth) | 73.91% (F1=0.7598, n=184) |
| 15 | Garlic | *Allium sativum* | Vegetables | 226 | 283 | 0 | 361 | 49 | 99 | 509 | 3 | Garlic Rust; Healthy; Leaf Blight | Trained (v1.1 Species & Disease logits; Diagnosis withheld in runtime & No diseases.json) | 76.77% (F1=0.8042, n=99) |
| 16 | Ginger | *Zingiber officinale* | Medicinal plants | 175 | 150 | 0 | 232 | 30 | 63 | 325 | 3 | Healthy; Leaf Spot; Sheath Blight | Trained (v1.1 Species & Disease logits; Diagnosis withheld in runtime & No diseases.json) | 65.08% (F1=0.5985, n=63) |
| 17 | Grape | *Vitis vinifera* | Fruits | 198 | 833 | 0 | 729 | 100 | 202 | 1031 | 5 | Black Rot; Downy Mildew; Grapevine Leafroll Disease; Healthy; Leaf Spot | Trained (v1.1 Species & Disease logits; Diagnosis withheld in runtime & No diseases.json) | 77.23% (F1=0.7820, n=202) |
| 18 | Hibiscus | *Hibiscus rosa-sinensis* | Flowers | 0 | 0 | 124 | 87 | 17 | 20 | 124 | 0 | None (0 disease labels) | Trained (v1.1 Species-Only; 0 Disease Labels) | 80.00% (F1=0.8649, n=20) |
| 19 | Lettuce | *Lactuca sativa* | Vegetables | 241 | 193 | 0 | 306 | 42 | 86 | 434 | 3 | Downy Mildew; Healthy; Lettuce Mosaic Virus | Trained (v1.1 Species & Disease logits; Diagnosis withheld in runtime & No diseases.json) | 77.91% (F1=0.7528, n=86) |
| 20 | Maize | *Zea mays* | Agricultural crops | 156 | 928 | 0 | 766 | 104 | 214 | 1084 | 5 | Common Rust; Corn Smut; Gray Leaf Spot; Healthy; Northern Corn Leaf Blight | Trained (v1.1 Species & Disease logits; Diagnosis withheld in runtime & No diseases.json) | 94.39% (F1=0.9120, n=214) |
| 21 | Mango | *Mangifera indica* | Fruits | 0 | 0 | 125 | 89 | 18 | 18 | 125 | 0 | None (0 disease labels) | Trained (v1.1 Species-Only; 0 Disease Labels) | 55.56% (F1=0.4878, n=18) |
| 22 | Maple | *Acer spp.* | Other plants | 314 | 137 | 0 | 318 | 44 | 89 | 451 | 2 | Healthy; Tar Spot | Trained (v1.1 Species & Disease logits; Diagnosis withheld in runtime & No diseases.json) | 89.89% (F1=0.8649, n=89) |
| 23 | Neem | *Azadirachta indica* | Medicinal plants | 0 | 0 | 125 | 91 | 17 | 17 | 125 | 0 | None (0 disease labels) | Trained (v1.1 Species-Only; 0 Disease Labels) | 64.71% (F1=0.5641, n=17) |
| 24 | Peach | *Prunus persica* | Fruits | 157 | 232 | 0 | 273 | 38 | 78 | 389 | 2 | Healthy; Peach Leaf Curl | Trained (v1.1 Species & Disease logits; Diagnosis withheld in runtime & No diseases.json) | 62.82% (F1=0.6950, n=78) |
| 25 | Pepper | *Capsicum annuum* | Vegetables | 267 | 145 | 0 | 288 | 43 | 81 | 412 | 2 | Bacterial Leaf Spot; Healthy | Trained (v1.1 38-sp + v1.0 Disease + diseases.json Prescription) | 67.90% (F1=0.6627, n=81) |
| 26 | Plum | *Prunus domestica* | Fruits | 320 | 75 | 0 | 280 | 39 | 76 | 395 | 2 | Healthy; Plum Pocket Disease | Trained (v1.1 Species & Disease logits; Diagnosis withheld in runtime & No diseases.json) | 52.63% (F1=0.5479, n=76) |
| 27 | Potato | *Solanum tuberosum* | Vegetables | 282 | 489 | 0 | 544 | 78 | 149 | 771 | 3 | Early Blight; Healthy; Late Blight | Trained (v1.1 38-sp + v1.0 Disease + diseases.json Prescription) | 73.83% (F1=0.7074, n=149) |
| 28 | Raspberry | *Rubus idaeus* | Fruits | 176 | 0 | 0 | 123 | 18 | 35 | 176 | 1 | Healthy | Trained (v1.1 Species & Disease logits; Diagnosis withheld in runtime & No diseases.json) | 85.71% (F1=0.8333, n=35) |
| 29 | Rice | *Oryza sativa* | Agricultural crops | 251 | 378 | 0 | 444 | 63 | 122 | 629 | 3 | Healthy; Rice Blast; Sheath Blight | Trained (v1.1 Species & Disease logits; Diagnosis withheld in runtime & No diseases.json) | 91.80% (F1=0.9032, n=122) |
| 30 | Rose | *Rosa spp.* | Flowers | 35 | 37 | 125 | 137 | 29 | 31 | 197 | 2 | Black Spot; Healthy | Trained (v1.1 38-sp + v1.0 Disease + diseases.json Prescription) | 58.06% (F1=0.5902, n=31) |
| 31 | Soybean | *Glycine max* | Agricultural crops | 233 | 0 | 0 | 162 | 24 | 47 | 233 | 1 | Healthy | Trained (v1.1 Species & Disease logits; Diagnosis withheld in runtime & No diseases.json) | 59.57% (F1=0.4628, n=47) |
| 32 | Squash | *Cucurbita spp.* | Vegetables | 405 | 256 | 0 | 461 | 67 | 133 | 661 | 2 | Healthy; Powdery Mildew | Trained (v1.1 Species & Disease logits; Diagnosis withheld in runtime & No diseases.json) | 70.68% (F1=0.6963, n=133) |
| 33 | Strawberry | *Fragaria x ananassa* | Fruits | 196 | 173 | 0 | 261 | 35 | 73 | 369 | 3 | Anthracnose; Healthy; Leaf Scorch | Trained (v1.1 Species & Disease logits; Diagnosis withheld in runtime & No diseases.json) | 86.30% (F1=0.8630, n=73) |
| 34 | Sweet Basil | *Ocimum basilicum* | Medicinal plants | 579 | 84 | 0 | 467 | 65 | 131 | 663 | 2 | Downy Mildew; Healthy | Trained (v1.1 Species & Disease logits; Diagnosis withheld in runtime & No diseases.json) | 88.55% (F1=0.8657, n=131) |
| 35 | Tobacco | *Nicotiana tabacum* | Agricultural crops | 69 | 88 | 0 | 110 | 16 | 31 | 157 | 2 | Healthy; Tobacco Mosaic Virus | Trained (v1.1 Species & Disease logits; Diagnosis withheld in runtime & No diseases.json) | 61.29% (F1=0.6032, n=31) |
| 36 | Tomato | *Solanum lycopersicum* | Vegetables | 253 | 1671 | 123 | 1434 | 209 | 404 | 2047 | 8 | Bacterial Spot; Early Blight; Healthy; Late Blight; Leaf Mold; Septoria Leaf Spot; Tomato Mosaic Virus; Yellow Leaf Curl Virus | Trained (v1.1 38-sp + v1.0 Disease + diseases.json Prescription) | 74.50% (F1=0.7963, n=404) |
| 37 | Zucchini | *Cucurbita pepo* | Vegetables | 0 | 171 | 0 | 119 | 17 | 35 | 171 | 1 | Zucchini Yellow Mosaic Virus | Trained (v1.1 Species & Disease logits; Diagnosis withheld in runtime & No diseases.json) | 45.71% (F1=0.5246, n=35) |
| 38 | Background | *Non-Leaf / Unrecognized* | Background and non-plant classes | 0 | 0 | 24 | 24 | 0 | 0 | 24 | 0 | None (0 disease labels) | Trained (v1.0 & v1.1 Background / OOD Reject Class) | 0 test samples (n=0) |
| 39 | Guava | *Psidium guajava* | Fruits | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | None (0 images) | Not Trained (Missing completely: 0 images, 0 model classes) | Not Trained (0 images) |
| 40 | Papaya | *Carica papaya* | Fruits | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | None (0 images) | Not Trained (Missing completely: 0 images, 0 model classes) | Not Trained (0 images) |
| 41 | Coconut | *Cocos nucifera* | Fruits | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | None (0 images) | Not Trained (Missing completely: 0 images, 0 model classes) | Not Trained (0 images) |
| 42 | Pomegranate | *Punica granatum* | Fruits | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | None (0 images) | Not Trained (Missing completely: 0 images, 0 model classes) | Not Trained (0 images) |
| 43 | Lemon | *Citrus limon* | Fruits | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | None (0 images) | Not Trained (No dedicated Lemon species/cultivar; only generic Citrus (826 imgs mostly orange)) | Not Trained (0 images) |
| 44 | Chilli | *Capsicum annuum (hot cultivar)* | Vegetables | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | None (0 images) | Not Trained (Dataset only has 412 Bell Pepper images; no Chilli leaf curl / mosaic training data) | Not Trained (0 images) |
| 45 | Okra | *Abelmoschus esculentus* | Vegetables | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | None (0 images) | Not Trained (Missing completely: 0 images, 0 model classes) | Not Trained (0 images) |
| 46 | Coriander | *Coriandrum sativum* | Vegetables | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | None (0 images) | Not Trained (Missing completely: 0 images, 0 model classes) | Not Trained (0 images) |
| 47 | Curry Leaves | *Murraya koenigii* | Medicinal plants | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | None (0 images) | Not Trained (Missing completely: 0 manifest entry, 0 images, 0 model classes) | Not Trained (0 images) |
| 48 | Tulsi / Holy Basil | *Ocimum tenuiflorum* | Medicinal plants | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | None (0 images) | Not Trained (Missing completely: 0 images, 0 model classes (only Sweet Basil Ocimum basilicum trained)) | Not Trained (0 images) |
| 49 | Mint | *Mentha spp.* | Medicinal plants | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | None (0 images) | Not Trained (Missing completely: 0 images, 0 model classes) | Not Trained (0 images) |
| 50 | Aloe Vera | *Aloe vera* | Medicinal plants | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | None (0 images) | Not Trained (Missing completely: 0 images, 0 model classes) | Not Trained (0 images) |
| 51 | Jasmine | *Jasminum spp.* | Flowers | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | None (0 images) | Not Trained (Missing completely: 0 images, 0 model classes) | Not Trained (0 images) |
| 52 | Sunflower | *Helianthus annuus* | Flowers | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | None (0 images) | Not Trained (Missing completely: 0 images, 0 model classes) | Not Trained (0 images) |
| 53 | Marigold | *Tagetes erecta* | Flowers | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | None (0 images) | Not Trained (Missing completely: 0 images, 0 model classes) | Not Trained (0 images) |
| 54 | Wheat | *Triticum aestivum* | Agricultural crops | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | None (0 images) | Not Trained (Missing completely: 0 images, 0 model classes) | Not Trained (0 images) |
| 55 | Cotton | *Gossypium hirsutum* | Agricultural crops | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | None (0 images) | Not Trained (Missing completely: 0 images, 0 model classes) | Not Trained (0 images) |
| 56 | Sugarcane | *Saccharum officinarum* | Agricultural crops | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | None (0 images) | Not Trained (Missing completely: 0 images, 0 model classes) | Not Trained (0 images) |

## 4. Plants Separated by Category
- **Fruits:**
  - Trained (`11`): Apple (1461), Banana (454), Blueberry (388), Cherry (607), Citrus (826), Grape (1031), Mango (125), Peach (389), Plum (395), Raspberry (176), Strawberry (369)
  - Missing / 0 Images (`5`): Guava, Papaya, Coconut, Pomegranate, Lemon
- **Vegetables:**
  - Trained (`15`): Bean (631), Brinjal / Eggplant (317), Broccoli (325), Cabbage (558), Carrot (74), Cauliflower (260), Celery (300), Cucumber (942), Garlic (509), Lettuce (434), Pepper (412), Potato (771), Squash (661), Tomato (2047), Zucchini (171)
  - Missing / 0 Images (`3`): Chilli, Okra, Coriander
- **Agricultural crops:**
  - Trained (`5`): Coffee (321), Maize (1084), Rice (629), Soybean (233), Tobacco (157)
  - Missing / 0 Images (`3`): Wheat, Cotton, Sugarcane
- **Medicinal plants:**
  - Trained (`3`): Ginger (325), Neem (125), Sweet Basil (663)
  - Missing / 0 Images (`4`): Curry Leaves, Tulsi / Holy Basil, Mint, Aloe Vera
- **Flowers:**
  - Trained (`2`): Hibiscus (124), Rose (197)
  - Missing / 0 Images (`3`): Jasmine, Sunflower, Marigold
- **Other plants:**
  - Trained (`1`): Maple (451)
  - Missing / 0 Images (`0`): None
- **Background and non-plant classes:**
  - Trained (`1`): Background (24)
  - Missing / 0 Images (`0`): None

## 5. Checkpoint & Functional Capability Breakdown
- **Available in Clean Dataset (`37` species + Background):** Apple, Banana, Bean, Blueberry, Brinjal / Eggplant, Broccoli, Cabbage, Carrot, Cauliflower, Celery, Cherry, Citrus, Coffee, Cucumber, Garlic, Ginger, Grape, Hibiscus, Lettuce, Maize, Mango, Maple, Neem, Peach, Pepper, Plum, Potato, Raspberry, Rice, Rose, Soybean, Squash, Strawberry, Sweet Basil, Tobacco, Tomato, Zucchini
- **Actually Trained in Active `v1.1` Checkpoint (`37` species + Background):** Apple, Banana, Bean, Blueberry, Brinjal / Eggplant, Broccoli, Cabbage, Carrot, Cauliflower, Celery, Cherry, Citrus, Coffee, Cucumber, Garlic, Ginger, Grape, Hibiscus, Lettuce, Maize, Mango, Maple, Neem, Peach, Pepper, Plum, Potato, Raspberry, Rice, Rose, Soybean, Squash, Strawberry, Sweet Basil, Tobacco, Tomato, Zucchini
- **Full End-to-End Disease Detection + Chemical Prescriptions (`6` v1.0 crops):** Apple, Citrus, Pepper, Potato, Rose, Tomato (`Cucumber` also has `diseases.json` entries + `v1.1` disease classes, but is absent from `v1.0` `florascan_model.pth`).
- **Disease Detection in `v1.1` 92-class Head Only (`28` crops, withheld as `unsupported_species` in default v1-gated clinical flow):** Banana, Bean, Blueberry, Brinjal / Eggplant, Broccoli, Cabbage, Carrot, Cauliflower, Celery, Cherry, Coffee, Cucumber, Garlic, Ginger, Grape, Lettuce, Maize, Maple, Peach, Plum, Raspberry, Rice, Soybean, Squash, Strawberry, Sweet Basil, Tobacco, Zucchini
- **Species Identification ONLY (`3` species — 0 disease labels):** Hibiscus, Mango, Neem
- **Missing Treatment Recommendations in `diseases.json` (`30` trained species):** Banana, Bean, Blueberry, Brinjal / Eggplant, Broccoli, Cabbage, Carrot, Cauliflower, Celery, Cherry, Coffee, Garlic, Ginger, Grape, Hibiscus, Lettuce, Maize, Mango, Maple, Neem, Peach, Plum, Raspberry, Rice, Soybean, Squash, Strawberry, Sweet Basil, Tobacco, Zucchini
- **Insufficient Training Images (`<200` train images, `10` species):** Carrot (53 train), Cauliflower (181 train), Hibiscus (87 train), Mango (89 train), Neem (91 train), Raspberry (123 train), Rose (137 train), Soybean (162 train), Tobacco (110 train), Zucchini (119 train)
- **Missing Indian Fruits, Vegetables & Herbs (`18`):** Guava, Papaya, Coconut, Pomegranate, Lemon, Chilli, Okra, Coriander, Curry Leaves, Tulsi / Holy Basil, Mint, Aloe Vera, Jasmine, Sunflower, Marigold, Wheat, Cotton, Sugarcane

## 6. Specific Verification of the 15 Requested Indian & Key Plants
- **Mango:** In v1.1? Yes (Species-only, 125 images: 89 train / 18 val / 18 test; 0 disease labels). Accuracy: 55.56% (F1=0.4878). Missing disease detection & treatments.
- **Guava:** NOT in dataset or any checkpoint (0 images, 0 classes; listed only in species_manifest.json id=3 with trained_in_disease_cnn=false).
- **Neem:** In v1.1? Yes (Species-only, 125 images: 91 train / 17 val / 17 test; 0 disease labels). Accuracy: 64.71% (F1=0.5641). Missing disease detection & treatments.
- **Tomato:** FULLY SUPPORTED (`v1.0`, `v1.1`, `diseases.json`): 2,047 images (253 healthy, 1,671 diseased, 123 unknown-health pilot), 8 diseases. v1.1 species acc: 74.50% (F1=0.7963, n=404).
- **Potato:** FULLY SUPPORTED (`v1.0`, `v1.1`, `diseases.json`): 771 images (282 healthy, 489 diseased), 3 classes. v1.1 species acc: 73.83% (F1=0.7074, n=149).
- **Banana:** In v1.1 (`454` images: 243 healthy, 211 diseased; `Healthy`, `Panama Disease`). v1.1 species acc: 95.56% (F1=0.9247, n=90). Missing v1.0 & diseases.json prescription.
- **Papaya:** NOT in dataset or any checkpoint (0 images, 0 classes; listed only in species_manifest.json id=4).
- **Coconut:** NOT in dataset or any checkpoint (0 images, 0 classes; listed only in species_manifest.json id=5).
- **Chilli:** Missing hot Chilli cultivar / leaf curl dataset (`species_manifest.json` id=12 lists `Chilli / Pepper` untrained=0; trained `Pepper` class has 412 Bell Pepper images only).
- **Brinjal:** In v1.1 as `Brinjal / Eggplant` (`317` images: 240 healthy, 77 diseased; `Healthy`, `Cercospora Leaf Spot`). v1.1 species acc: 76.19% (F1=0.7500, n=63). Missing v1.0 & diseases.json prescription.
- **Lemon:** No dedicated `Lemon` (*Citrus limon*) class; only generic `Citrus` (`826` images: 34 healthy, 792 diseased across `Citrus Canker`, `Citrus Greening (HLB)`, `Healthy`; v1.1 acc 88.05%, Citrus Greening in diseases.json).
- **Rose:** FULLY SUPPORTED (`v1.0`, `v1.1`, `diseases.json`): 197 images (35 healthy, 37 diseased, 125 pilot), 2 classes (`Black Spot`, `Healthy`). v1.1 species acc: 58.06% (F1=0.5902, n=31; only 137 train images).
- **Tulsi:** NOT in dataset or any checkpoint (0 images; `species_manifest.json` id=26 *Ocimum tenuiflorum* has 0 images; only `Sweet Basil` *Ocimum basilicum* `663` images is trained).
- **Hibiscus:** In v1.1? Yes (Species-only, 124 images: 87 train / 17 val / 20 test; 0 disease labels). Accuracy: 80.00% (F1=0.8649). Missing disease detection & treatments.
- **Curry Leaves:** NOT in dataset, NOT in `species_manifest.json`, and NOT in any checkpoint (0 images, 0 classes).
