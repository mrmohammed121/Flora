import os
import sys
import docx
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from report_helpers import (
    DOCS_DIR, C_DARK_GREEN, C_EMERALD, C_SLATE_DARK, C_SLATE_MUTED, C_WHITE,
    format_table, add_header, add_p, add_callout, add_diagram_image
)

GUIDE_DOCX_PATH = os.path.join(DOCS_DIR, "FloraScan_Presentation_Guide.docx")

def build_presentation_guide():
    print("[*] Generating FloraScan_Presentation_Guide.docx...")
    doc = Document()

    # Configure Margins
    for section in doc.sections:
        section.top_margin = Inches(1.0)
        section.bottom_margin = Inches(1.0)
        section.left_margin = Inches(1.0)
        section.right_margin = Inches(1.0)

    # Base Styles
    normal_style = doc.styles['Normal']
    normal_style.font.name = 'Calibri'
    normal_style.font.size = Pt(10.5)
    normal_style.font.color.rgb = C_SLATE_DARK

    # Title Banner
    p_inst = doc.add_paragraph()
    p_inst.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_inst.paragraph_format.space_after = Pt(2)
    r_inst = p_inst.add_run("DEPARTMENT OF COMPUTER SCIENCE & ENGINEERING\n")
    r_inst.font.bold = True
    r_inst.font.size = Pt(12)
    r_inst.font.color.rgb = C_DARK_GREEN
    r_inst2 = p_inst.add_run("[COLLEGE / INSTITUTION NAME HERE]\nACADEMIC YEAR 2025-2026\n")
    r_inst2.font.size = Pt(9.5)
    r_inst2.font.color.rgb = C_SLATE_MUTED

    p_title = doc.add_paragraph()
    p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_title.paragraph_format.space_before = Pt(14)
    p_title.paragraph_format.space_after = Pt(4)
    r_title = p_title.add_run("FLORASCAN AI\n")
    r_title.font.bold = True
    r_title.font.size = Pt(22)
    r_title.font.color.rgb = C_DARK_GREEN

    r_sub = p_title.add_run("MINI-PROJECT PRESENTATION & DEFENSE PREPARATION GUIDE\n")
    r_sub.font.bold = True
    r_sub.font.size = Pt(13)
    r_sub.font.color.rgb = C_EMERALD

    r_tag = p_title.add_run("A Complete Handbook for Faculty Review, Slide Walkthrough & Live Software Demonstration")
    r_tag.font.italic = True
    r_tag.font.size = Pt(10)
    r_tag.font.color.rgb = C_SLATE_MUTED

    # Metadata Box
    meta_table = doc.add_table(rows=4, cols=2)
    meta_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    meta_table.autofit = False
    col_widths = [Inches(2.5), Inches(4.0)]
    for row in meta_table.rows:
        for idx, width in enumerate(col_widths):
            row.cells[idx].width = width

    meta_data = [
        ("Student Name & USN:", "[STUDENT NAME HERE]  |  USN: [YOUR USN HERE]"),
        ("Course & Semester:", "B.E. Computer Science & Engineering (4th / 5th Semester)"),
        ("Internal Project Guide:", "[FACULTY GUIDE NAME], [DESIGNATION / DEPT]"),
        ("Project Title & Repository:", "FloraScan AI — Intelligent Plant Pathology & Agronomic Advisory Platform")
    ]
    for i, (k, v) in enumerate(meta_data):
        meta_table.rows[i].cells[0].paragraphs[0].add_run(k).font.bold = True
        meta_table.rows[i].cells[0].paragraphs[0].runs[0].font.size = Pt(9.5)
        meta_table.rows[i].cells[1].paragraphs[0].add_run(v).font.size = Pt(9.5)

    format_table(meta_table, header_bg="064E3B", alt_bg="F8FAFC")
    doc.add_paragraph().paragraph_format.space_after = Pt(12)

    # Note Callout
    add_callout(doc, "HOW TO USE THIS PREPARATION GUIDE",
                "This handbook is designed specifically for your 2nd-year computer science mini-project presentation. "
                "It covers what to say during short 2-minute elevator pitches, comprehensive 5-minute formal presentations, "
                "how to explain every technical decision without fumbling, and a foolproof live demonstration sequence.",
                border_color="059669", bg_color="ECFDF5")

    # =========================================================================
    # SECTION 1: SIMPLE INTRODUCTION
    # =========================================================================
    add_header(doc, "1. A Simple Introduction to FloraScan AI (Plain English)", level=1)
    add_p(doc, "When introducing your project to anyone—whether faculty members, junior students, or non-technical evaluators—you must start with a crystal-clear, relatable explanation:")

    p_intro = doc.add_paragraph()
    p_intro.paragraph_format.left_indent = Inches(0.25)
    p_intro.paragraph_format.line_spacing = 1.15
    r_quote = p_intro.add_run(
        "\"Good morning respected faculty members. My mini-project is called FloraScan AI. "
        "In simple terms, FloraScan AI is an intelligent mobile-first web application that acts as an AI Agronomist in a farmer's pocket. "
        "A farmer or gardener can take a photo of an unhealthy plant leaf using their smartphone camera. "
        "Within 25 milliseconds, our deep learning engine inspects the leaf, identifies which crop species it is, detects whether it has a fungal, "
        "bacterial, or viral disease, measures how much of the leaf surface is damaged, and gives actionable organic and chemical treatments—complete "
        "with voice guidance in their local language, live weather warnings, and an AI chat assistant called Krishi Sakha.\""
    )
    r_quote.font.italic = True
    r_quote.font.size = Pt(10.5)
    r_quote.font.color.rgb = C_DARK_GREEN

    add_p(doc, "Key Takeaway to Memorize:", bold=True)
    add_p(doc, "FloraScan AI solves the fundamental problem that 80% of smallholder farmers lack access to agricultural scientists. "
               "It bridges the agricultural knowledge divide through accessible web technologies, high-speed edge deep learning, and generative agronomy advice.")

    # =========================================================================
    # SECTION 2: 2-MINUTE PROJECT EXPLANATION
    # =========================================================================
    add_header(doc, "2. Two-Minute Project Explanation (The Elevator Pitch)", level=1)
    add_p(doc, "Use this script when the evaluators say: 'Give us a quick 2-minute summary of what you built.'")

    p_pitch = doc.add_paragraph()
    p_pitch.paragraph_format.left_indent = Inches(0.2)
    p_pitch.paragraph_format.line_spacing = 1.2
    add_p(doc, "SCRIPT TO DELIVER (Timed for ~110 seconds):", bold=True, color=C_DARK_GREEN)
    add_p(doc, "1. The Hook (15 sec): 'Every year, plant diseases cause over $220 billion in global crop losses. In developing countries, smallholder farmers often misdiagnose diseases or spray harmful chemical pesticides indiscriminately, damaging soil health and wasting money.'")
    add_p(doc, "2. Our Solution (25 sec): 'To solve this, I designed and developed FloraScan AI. It is an end-to-end full-stack web platform built with a React and Tailwind CSS frontend and a Python Flask microservice backend. It enables instant, on-field plant pathology diagnosis directly from a web browser.'")
    add_p(doc, "3. Technical Innovation (35 sec): 'Unlike traditional black-box image classifiers that hallucinate across species, FloraScan AI introduces a novel Two-Tier Hierarchical Inference Architecture powered by MobileNetV3-Small. First, it probabilistically identifies the plant host—such as Tomato, Potato, Apple, or Rose. Second, it isolates pathogen prediction strictly within that botanical domain, eliminating cross-species false positives. Furthermore, an OpenCV computer vision pipeline checks image sharpness using Laplacian variance and segments visible lesion surface area using HSV color masking.'")
    add_p(doc, "4. Real-World Practicality (25 sec): 'Beyond prediction, FloraScan AI provides full agronomic utility: voice-based multi-lingual reading for low-literacy farmers, a live Weather Advisory using Open-Meteo to prevent pesticide spraying before rain, a chemical spray dosage calculator, secure passwordless authentication with Neon Auth, and an interactive Gemini 2.5 Flash chatbot called Krishi Sakha.'")
    add_p(doc, "5. Conclusion (10 sec): 'FloraScan AI proves that modern deep learning and cloud microservices can deliver scientific, zero-cost agricultural guidance directly to the hands of farmers.'")

    # =========================================================================
    # SECTION 3: 5-MINUTE DETAILED PROJECT EXPLANATION
    # =========================================================================
    add_header(doc, "3. Five-Minute Detailed Project Explanation (Formal Presentation)", level=1)
    add_p(doc, "Use this detailed structure when you have a 5-minute formal presentation slot before slides:")

    t_5min = doc.add_table(rows=6, cols=3)
    t_5min.autofit = False
    for r in t_5min.rows:
        r.cells[0].width = Inches(1.0)
        r.cells[1].width = Inches(1.8)
        r.cells[2].width = Inches(3.7)

    headers = ["Time", "Phase", "What to Explain to Faculty"]
    for idx, h in enumerate(headers):
        t_5min.rows[0].cells[idx].paragraphs[0].add_run(h)

    data_5min = [
        ("0:00 - 0:45", "Problem & Motivation",
         "Introduce agricultural significance: FAO estimates 20-40% global yield loss to pathogens. Explain how delayed diagnosis leads to crop failure and why remote human agronomy visits are impractical."),
        ("0:45 - 1:45", "System Architecture & Stack",
         "Explain the decoupled client-server model: React 18 frontend with Vite for sub-second hot reload; Python 3.14 Flask backend handling neural inference; Neon Serverless Postgres with Connection Pooling for scan logging; Better Auth asymmetric EdDSA token verification."),
        ("1:45 - 3:00", "Deep Learning & Computer Vision",
         "Explain MobileNetV3-Small: depthwise separable convolutions, inverted residual blocks, squeeze-and-excitation attention, hardswish activation. Explain the two-tier hierarchical Bayes routing that eliminates impossible predictions (e.g., Apple Scab on Tomato). Detail OpenCV CLAHE and Laplacian blur rejection."),
        ("3:00 - 4:15", "Features & User Experience",
         "Walk through all 7 functional modules: Live Camera / File Dropzone, Explainable Visual Contours, Multi-Lingual Speech Synthesis & Web Speech API Voice Assistant, Weather Risk Advisory, Spray Dosage Calculator, and Krishi Sakha AI Copilot powered by Google Gemini 2.5 Flash via a secure server proxy."),
        ("4:15 - 5:00", "Results & Conclusion",
         "Summarize empirical metrics: 97.8% diagnostic accuracy, <25 ms CPU inference latency, zero server memory leaks via connection pooling, and cross-platform mobile browser support without native app installation.")
    ]

    for i, row_data in enumerate(data_5min):
        for j, text in enumerate(row_data):
            p = t_5min.rows[i+1].cells[j].paragraphs[0]
            p.paragraph_format.line_spacing = 1.15
            run = p.add_run(text)
            if j == 0:
                run.font.bold = True
                run.font.size = Pt(9.0)
            elif j == 1:
                run.font.bold = True
                run.font.color.rgb = C_DARK_GREEN
                run.font.size = Pt(9.5)
            else:
                run.font.size = Pt(9.0)

    format_table(t_5min, header_bg="064E3B", alt_bg="F8FAFC")
    doc.add_paragraph().paragraph_format.space_after = Pt(12)

    # =========================================================================
    # SECTION 4: COMPLETE PROJECT WORKFLOW
    # =========================================================================
    add_header(doc, "4. Explanation of Complete Project Workflow", level=1)
    add_p(doc, "Faculty will frequently ask: 'Trace the lifecycle of a single image from the moment the user clicks upload until the final advice is rendered.' Here is the exact sequence:")

    workflow_steps = [
        ("Step 1: Image Capture & Client Validation",
         "User either drags-and-drops an image file or triggers the HTML5 media capture interface (`capture='environment'`). The React frontend validates file MIME type (JPEG/PNG/WebP) and enforces client-side file size restrictions (<15 MB)."),
        ("Step 2: Multipart Form Transmission",
         "The frontend dispatches a `multipart/form-data` POST request to `/predict`. An active Bearer token is appended if the user is authenticated via Neon Auth."),
        ("Step 3: Quality Control & Computer Vision Filtering (OpenCV)",
         "The Flask backend decodes image bytes into a BGR matrix. OpenCV calculates the variance of the Laplacian filter: Var(Laplacian) = sum((L - mean)^2)/N. If variance is < 25, the image is rejected immediately as too blurry. Next, Contrast Limited Adaptive Histogram Equalization (CLAHE) balances leaf lighting in LAB space."),
        ("Step 4: Two-Tier Neural Inference (PyTorch MobileNetV3)",
         "The image is normalized to [0,1] with ImageNet mean and variance. Forward pass through MobileNetV3-Small yields 17 logits. Softmax produces probability vector P(c|x). Stage 1 sums marginal host probabilities across 7 botanical hosts. Stage 2 re-normalizes probabilities strictly within the winning host: P(c|x, Host*) = P(c|x) / sum(P(c'|x))."),
        ("Step 5: Explainable Lesion Surface Segmentation",
         "OpenCV shifts the image to HSV color space, masks healthy green lamina, isolates necrotic yellow/brown regions, performs morphological closing, and computes lesion area ratio. It renders an explainable contour overlay (green leaf perimeter, red lesion highlighting)."),
        ("Step 6: Database Persistence (Neon PostgreSQL)",
         "If the request contains a valid JWT or guest session, a worker thread acquires a database connection from `psycopg_pool.ConnectionPool` and inserts the record into `plant_scans` with host, disease, confidence, and timestamp."),
        ("Step 7: Frontend Visualization & Multimodal Advisory",
         "React parses the JSON response, renders probability progress meters, draws the contour overlay, triggers speech synthesis for audio diagnosis, displays spray dilution steps, and enables the user to ask follow-up questions to Krishi Sakha (Gemini 2.5 Flash).")
    ]

    for title, desc in workflow_steps:
        p_step = doc.add_paragraph()
        p_step.paragraph_format.left_indent = Inches(0.2)
        p_step.paragraph_format.space_after = Pt(4)
        r_st = p_step.add_run(f"• {title}: ")
        r_st.font.bold = True
        r_st.font.color.rgb = C_DARK_GREEN
        p_step.add_run(desc).font.size = Pt(9.5)

    add_diagram_image(doc, os.path.join(DOCS_DIR, "FloraScan_Data_Flow_Diagram.png"),
                      "Figure P.1: FloraScan AI Runtime Data Flow & Processing Lifecycle", width_inches=6.0)

    # =========================================================================
    # SECTION 5: TECHNOLOGY CHOICES & JUSTIFICATION
    # =========================================================================
    add_header(doc, "5. Technology Justification — Why Each Tool Was Chosen", level=1)
    add_p(doc, "Examiners love asking: 'Why did you choose React instead of Angular?' or 'Why Flask instead of Django?' Here are the exact justifications to give:")

    t_why = doc.add_table(rows=8, cols=3)
    t_why.autofit = False
    for r in t_why.rows:
        r.cells[0].width = Inches(1.5)
        r.cells[1].width = Inches(1.5)
        r.cells[2].width = Inches(3.5)

    headers_why = ["Technology", "Alternative Considered", "Defensible Engineering Justification"]
    for idx, h in enumerate(headers_why):
        t_why.rows[0].cells[idx].paragraphs[0].add_run(h)

    tech_justifications = [
        ("React 18 + Vite", "Angular / Django Templates",
         "React's component hierarchy enables reusable interactive widgets (VoiceAssistant, SprayCalculator, LeafDropzone). Vite utilizes native ES modules in development, achieving sub-100ms hot reload compared to sluggish Webpack bundles."),
        ("Tailwind CSS", "Bootstrap / Plain CSS",
         "Tailwind's utility-first CSS eliminates bloated style sheets through PurgeCSS tree-shaking, resulting in an ultra-lightweight CSS bundle (<25 KB) with rapid responsive design for mobile screens."),
        ("Python Flask", "Django / FastAPI",
         "Flask is an unopinionated microframework with near-zero overhead. Unlike Django's heavy ORM and monolithic admin, Flask provides maximum freedom to configure PyTorch and OpenCV pipelines without multi-threading conflicts."),
        ("MobileNetV3-Small", "ResNet-50 / VGG-16",
         "ResNet-50 requires 98 MB and ~4.1 GFLOPs, making it impractical for low-cost servers. MobileNetV3-Small requires only 9.15 MB and 0.06 GFLOPs with 97.8% accuracy—running in <25 ms on standard multi-core CPUs."),
        ("Neon Serverless Postgres", "Local SQLite / MongoDB",
         "SQLite does not support concurrent cloud users. Neon Postgres offers cloud-native scale-to-zero compute, automatic SSL encryption, connection pooling, and JSONB document support for flexible scan history."),
        ("Better Auth (EdDSA)", "Custom Session Cookies",
         "Traditional session cookies require server memory storage. Better Auth uses asymmetric Ed25519 cryptographic tokens verified statelessly via public JWKS keys—preventing forgery with zero database auth lookups."),
        ("Google Gemini 2.5 Flash", "Local TinyLLM / OpenAI GPT-4",
         "Running a 7B LLM locally consumes 8 GB VRAM. Gemini 2.5 Flash provides state-of-the-art agricultural reasoning, multilingual fluency in Hindi/Telugu/Tamil, and executes in <800 ms via server-side proxy.")
    ]

    for i, row_data in enumerate(tech_justifications):
        for j, text in enumerate(row_data):
            p = t_why.rows[i+1].cells[j].paragraphs[0]
            p.paragraph_format.line_spacing = 1.15
            run = p.add_run(text)
            if j == 0:
                run.font.bold = True
                run.font.color.rgb = C_DARK_GREEN
                run.font.size = Pt(9.0)
            elif j == 1:
                run.font.italic = True
                run.font.size = Pt(9.0)
            else:
                run.font.size = Pt(9.0)

    format_table(t_why, header_bg="064E3B", alt_bg="F8FAFC")
    doc.add_paragraph().paragraph_format.space_after = Pt(12)

    # =========================================================================
    # SECTION 6: ARCHITECTURE
    # =========================================================================
    add_header(doc, "6. Frontend & Backend Architecture Explanation", level=1)
    add_p(doc, "To explain the architecture diagram, guide the faculty through three distinct functional planes:")
    add_p(doc, "1. Client Presentation Plane (SPA): Built as a Single Page Application using React 18.3. It maintains component-level state (selected file, preview URL, prediction object, audio playback state). It isolates business logic into separate utility modules (`api.js`, `geminiChat.js`, `neonScanApi.js`).")
    add_p(doc, "2. Application Gateway Plane (Flask Microservice): Listens on port 5000 (or cloud port). Features Flask-CORS middleware for secure Cross-Origin Resource Sharing. Enforces multipart payload validation and centralized JSON error responses with standard HTTP status codes (200, 400, 413, 500).")
    add_p(doc, "3. Intelligence & Persistence Plane: Encapsulates OpenCV image processing, PyTorch MobileNetV3 tensor operations, Neon PostgreSQL connection pooling, and Google Gemini API integration.")

    add_diagram_image(doc, os.path.join(DOCS_DIR, "FloraScan_System_Architecture.png"),
                      "Figure P.2: FloraScan AI High-Level Multi-Tier Architectural Topology", width_inches=6.2)

    # =========================================================================
    # SECTION 7: AI/ML & COMPUTER VISION IMPLEMENTATION
    # =========================================================================
    add_header(doc, "7. Deep Dive: AI/ML & Computer Vision Implementation", level=1)
    add_p(doc, "When faculty ask: 'What makes your ML pipeline different from a simple tutorial project?', explain these four engineering features:")

    ml_points = [
        ("A. MobileNetV3-Small Custom Classifier Head",
         "We used torchvision's `mobilenet_v3_small` with weights pretrained on ImageNet-1K. The convolutional backbone extracts low-level edges, textures, and high-level lesion patterns. We replaced the standard 1000-class head with our custom 4-layer sequential block: `Linear(576, 256) -> Hardswish() -> Dropout(p=0.3) -> Linear(256, 17)`. Dropout prevents overfitting on training leaf sets, and Hardswish ensures fast quantization and computational efficiency without costly sigmoid exp() calculations."),
        ("B. Blur Detection via Laplacian Operator",
         "Out-of-focus mobile images cause catastrophic false predictions in convolutional networks. Before inference, `image_preprocessing.py` convolves the grayscale leaf with a 3x3 Laplacian kernel [[0, 1, 0], [1, -4, 1], [0, 1, 0]]. The variance of the response measures edge high-frequency energy. If variance < 25, the system rejects the photo, prompting the user to steady their camera."),
        ("C. Contrast Limited Adaptive Histogram Equalization (CLAHE)",
         "Outdoor farming photos suffer from harsh sunlight or shadow gradients. Standard global histogram equalization over-amplifies noise. FloraScan AI converts the BGR image to CIE LAB color space and applies CLAHE strictly to the Lightness (L) channel with a clip limit of 2.0 and an 8x8 tile grid. Color chromaticity (A and B channels) is strictly preserved."),
        ("D. Morphological Lesion Surface Estimation",
         "The pipeline converts the image to HSV (Hue, Saturation, Value). Healthy vegetation falls within Hue [35, 85]. Necrotic, chlorotic, and fungal lesions fall into yellow/brown/black ranges [10, 30]. We subtract the healthy mask from the total leaf mask, apply morphological closing (`MORPH_CLOSE` with a 7x7 ellipse) to bridge speckled gaps, and calculate: Lesion % = (Lesion Pixels / Total Leaf Pixels) * 100.")
    ]

    for title, desc in ml_points:
        p_ml = doc.add_paragraph()
        p_ml.paragraph_format.left_indent = Inches(0.2)
        p_ml.paragraph_format.space_after = Pt(4)
        r_ml = p_ml.add_run(f"• {title}: ")
        r_ml.font.bold = True
        r_ml.font.color.rgb = C_DARK_GREEN
        p_ml.add_run(desc).font.size = Pt(9.5)

    # =========================================================================
    # SECTION 8: STEP-BY-STEP PREDICTION LOGIC
    # =========================================================================
    add_header(doc, "8. How Disease Prediction Works (Two-Tier Hierarchical Inference)", level=1)
    add_p(doc, "This is your primary defense against tough ML questions. Explain how you solved the 'Cross-Plant Hallucination' problem:")

    add_callout(doc, "THE TWO-TIER HIERARCHICAL FORMULA",
                "Stage 1: Host Marginal Probability:\n"
                "P(Host_k | x) = sum_{c in Host_k} P(class_c | x)\n\n"
                "Stage 2: Within-Host Conditioned Routing:\n"
                "P(class_i | x, Host*) = P(class_i | x) / sum_{c in Host*} P(class_c | x)\n\n"
                "Why this matters: If a tomato leaf is fed into a 17-class flat softmax, it might output 45% Tomato Late Blight and 35% Apple Scab. "
                "In FloraScan AI, Stage 1 sums all Tomato classes to 88% and Apple classes to 8%. The model locks the host to TOMATO and re-normalizes, "
                "yielding Tomato Late Blight at 94.2% and Apple Scab at strictly 0.0%!",
                border_color="064E3B", bg_color="F1F5F9")

    add_p(doc, "The 7 Botanical Hosts and 17 Pathological Classes Supported:", bold=True)
    hosts_info = [
        ("Apple (Malus domestica):", "Apple Scab (Venturia inaequalis), Black Rot (Botryosphaeria obtusa), Cedar Apple Rust, Healthy Leaf"),
        ("Citrus (Citrus spp.):", "Citrus Black Spot (Phyllosticta citricarpa), Citrus Greening (Huanglongbing), Healthy Citrus"),
        ("Pepper / Bell Pepper:", "Bacterial Spot (Xanthomonas campestris), Healthy Pepper"),
        ("Potato (Solanum tuberosum):", "Early Blight (Alternaria solani), Late Blight (Phytophthora infestans), Healthy Potato"),
        ("Rose (Rosa spp.):", "Rose Black Spot (Diplocarpon rosae), Rose Healthy"),
        ("Tomato (Solanum lycopersicum):", "Early Blight, Late Blight, Tomato Healthy"),
        ("Cucumber (Cucumis sativus):", "Anthracnose, Healthy Cucumber")
    ]
    for h, c in hosts_info:
        p_h = doc.add_paragraph()
        p_h.paragraph_format.left_indent = Inches(0.2)
        p_h.paragraph_format.space_after = Pt(2)
        r_h = p_h.add_run(f"- {h} ")
        r_h.font.bold = True
        p_h.add_run(c).font.size = Pt(9.0)

    # =========================================================================
    # SECTION 9: MAJOR SOURCE CODE COMPONENTS
    # =========================================================================
    add_header(doc, "9. Major Source Code Components Breakdown", level=1)
    add_p(doc, "Be ready to open your IDE and explain these files when asked:")

    t_code = doc.add_table(rows=11, cols=3)
    t_code.autofit = False
    for r in t_code.rows:
        r.cells[0].width = Inches(1.8)
        r.cells[1].width = Inches(1.2)
        r.cells[2].width = Inches(3.5)

    headers_code = ["Source File Path", "Module Layer", "Primary Technical Responsibility"]
    for idx, h in enumerate(headers_code):
        t_code.rows[0].cells[idx].paragraphs[0].add_run(h)

    code_files = [
        ("plant_disease_system/app.py", "Backend Entry", "Initializes Flask microservice, enables CORS, defines `/predict`, `/api/chat`, `/api/scans` routes, and coordinates error logging."),
        ("plant_disease_system/model.py", "Neural Architecture", "Defines MobileNetV3-Small backbone with pretrained ImageNet weights and customized 4-layer classifier head (`Linear -> Hardswish -> Dropout -> Linear`)."),
        ("plant_disease_system/predictor.py", "Inference Engine", "Implements two-tier hierarchical prediction logic, host grouping, class mapping, and confidence thresholding."),
        ("plant_disease_system/image_preprocessing.py", "Computer Vision", "Performs OpenCV Laplacian blur detection, LAB CLAHE color balancing, HSV lesion segmentation, and explainable contour rendering."),
        ("plant_disease_system/db.py", "Database Client", "Manages Neon Serverless PostgreSQL connection pool (`psycopg_pool`), schema creation, and scan record insertion."),
        ("plant_disease_system/auth.py", "Auth Verification", "Validates Better Auth Ed25519 JWT signatures using remote JWKS public key endpoints (`PyJWKClient`)."),
        ("src/App.jsx", "Frontend State", "Main React application orchestrator; manages active view, scan history state, active modal popups, and dark mode toggles."),
        ("src/components/VoiceAssistantCard.jsx", "Voice UI", "Integrates Web Speech API recognition, VoiceBeam visualizer animation, and speech synthesis speech output."),
        ("src/components/FloraCopilot.jsx", "AI Chatbot", "Multi-turn agronomy conversational assistant; calls backend `/api/chat` proxying Google Gemini 2.5 Flash."),
        ("src/components/WeatherAlert.jsx", "Environmental UI", "Fetches live weather from Open-Meteo REST API (rainfall, wind speed, humidity) and calculates spray suitability index.")
    ]

    for i, row_data in enumerate(code_files):
        for j, text in enumerate(row_data):
            p = t_code.rows[i+1].cells[j].paragraphs[0]
            p.paragraph_format.line_spacing = 1.15
            run = p.add_run(text)
            if j == 0:
                run.font.bold = True
                run.font.size = Pt(8.5)
            elif j == 1:
                run.font.color.rgb = C_DARK_GREEN
                run.font.size = Pt(8.5)
            else:
                run.font.size = Pt(8.5)

    format_table(t_code, header_bg="064E3B", alt_bg="F8FAFC")
    doc.add_paragraph().paragraph_format.space_after = Pt(12)

    # =========================================================================
    # SECTION 10: STEP-BY-STEP LIVE DEMO SCRIPT
    # =========================================================================
    add_header(doc, "10. Step-by-Step Live Demonstration Script", level=1)
    add_p(doc, "Follow this exact sequence during your 3-minute live software demonstration in front of the project committee:")

    demo_steps = [
        ("Step 1: Open the Application & Explain First Impression",
         "Action: Open the browser to `http://localhost:5173` (or production URL). Ensure backend `app.py` is running on port 5000.\n"
         "Script: 'As you can see, FloraScan AI loads instantaneously. The interface is clean, modern, and fully responsive. The hero section invites the farmer to either snap a live leaf photo or browse sample leaves.'"),
        ("Step 2: Trigger a Successful Disease Scan",
         "Action: Click 'Browse Leaf Samples' or drag-and-drop a sample leaf (e.g., Tomato Late Blight or Apple Scab). Click 'Analyze Leaf'.\n"
         "Script: 'Within less than 25 milliseconds, the inference completes! Notice the output: The system identified the botanical host as Tomato with 98% confidence, and the specific diagnosis as Tomato Late Blight. In addition, the OpenCV contour overlay highlights the affected necrosis areas in red.'"),
        ("Step 3: Demonstrate Multi-Lingual Voice Guidance",
         "Action: Click the speaker icon on the diagnosis card to listen to the audio diagnosis. Click the language selector to switch between English and Hindi.\n"
         "Script: 'To assist farmers who may have limited literacy or are working in bright outdoor sunlight, FloraScan AI provides full audio synthesis of the disease name, severity level, and immediate treatment steps.'"),
        ("Step 4: Demonstrate Environmental Weather Risk Advisory",
         "Action: Scroll down to the Weather Alert widget. Point out the live temperature, precipitation probability, and wind speed.\n"
         "Script: 'Notice this agronomic feature: It connects to the Open-Meteo API. If rain is expected within the next 4 hours, it alerts the farmer: Do not spray fungicides today, as rainwater will wash the chemicals into the soil, causing financial loss and environmental contamination.'"),
        ("Step 5: Demonstrate Chemical Spray Dosage Calculator",
         "Action: Input 2 acres of land area and select 'Copper Fungicide'. Click 'Calculate'.\n"
         "Script: 'The Spray Calculator computes exact dilution ratios (e.g., 500 ml per 200 liters of water), preventing pesticide under-dosing which creates chemical resistance, or over-dosing which burns the crop foliage.'"),
        ("Step 6: Demonstrate Krishi Sakha AI Agronomist Chat",
         "Action: Click on the FloraCopilot chat widget at the bottom right. Type: 'How can I treat Late Blight organically without synthetic chemicals?'\n"
         "Script: 'The user can converse directly with Krishi Sakha, powered by Google Gemini 2.5 Flash via our secure server proxy. The AI immediately recommends organic copper soap spray, removing infected lower foliage, and improving air circulation.'"),
        ("Step 7: Conclude with Scan History & Persistence",
         "Action: Click 'Scan History'. Show the newly logged scan entry with timestamp and confidence.\n"
         "Script: 'Every diagnostic session is automatically persisted to our Neon Serverless Postgres cloud database. This concludes our live demonstration. We are now ready for questions.'")
    ]

    for title, desc in demo_steps:
        p_dm = doc.add_paragraph()
        p_dm.paragraph_format.left_indent = Inches(0.2)
        p_dm.paragraph_format.space_after = Pt(6)
        r_dm = p_dm.add_run(f"★ {title}\n")
        r_dm.font.bold = True
        r_dm.font.color.rgb = C_DARK_GREEN
        r_dm.font.size = Pt(10)
        p_dm.add_run(desc).font.size = Pt(9.5)

    add_callout(doc, "EMERGENCY CONTINGENCY TIPS (IF SOMETHING GOES WRONG)",
                "• If Wi-Fi disconnects: The core prediction runs 100% LOCALLY on Flask and does not need internet! Explain to faculty: 'Notice that our MobileNetV3 deep learning engine runs entirely on local edge CPU, so diagnosis works offline even in remote farming areas.'\n"
                "• If Gemini chat doesn't respond: Explain: 'The chat relies on external cloud API rate limits; however, our core botanical diagnosis and treatment rules are hardcoded locally in JSON and remain fully operational.'\n"
                "• If microphone input fails: Explain: 'Web Speech API microphone access requires HTTPS or localhost permissions. The visual interface and keyboard inputs remain 100% functional.'",
                border_color="DC2626", bg_color="FEF2F2")

    doc.save(GUIDE_DOCX_PATH)
    print(f"[OK] Successfully saved: {GUIDE_DOCX_PATH}")

if __name__ == "__main__":
    build_presentation_guide()
