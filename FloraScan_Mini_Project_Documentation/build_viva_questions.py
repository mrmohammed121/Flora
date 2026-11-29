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
    format_table, add_header, add_p, add_callout
)

VIVA_DOCX_PATH = os.path.join(DOCS_DIR, "FloraScan_Viva_Questions.docx")

def build_viva_questions():
    print("[*] Generating FloraScan_Viva_Questions.docx...")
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

    r_sub = p_title.add_run("COMPREHENSIVE MINI-PROJECT VIVA VOCE EXAMINATION GUIDE\n")
    r_sub.font.bold = True
    r_sub.font.size = Pt(13)
    r_sub.font.color.rgb = C_EMERALD

    r_tag = p_title.add_run("52 High-Yield Technical Viva Questions & Concept-Clearing Answers for 2nd-Year Engineering Students")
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
        ("Subject & Examination:", "Mini-Project / Project-Based Learning Viva Voce")
    ]
    for i, (k, v) in enumerate(meta_data):
        meta_table.rows[i].cells[0].paragraphs[0].add_run(k).font.bold = True
        meta_table.rows[i].cells[0].paragraphs[0].runs[0].font.size = Pt(9.5)
        meta_table.rows[i].cells[1].paragraphs[0].add_run(v).font.size = Pt(9.5)

    format_table(meta_table, header_bg="064E3B", alt_bg="F8FAFC")
    doc.add_paragraph().paragraph_format.space_after = Pt(12)

    add_callout(doc, "VIVA VOCE SUCCESS STRATEGY",
                "Examiners evaluate four key dimensions: (1) Did you build and understand the project yourself? "
                "(2) Can you explain your tech stack without buzzwords? (3) Do you know why a specific tool or algorithm was chosen? "
                "and (4) Are you honest about limitations? Answer confidently, concisely, and use real engineering examples from your code.",
                border_color="059669", bg_color="ECFDF5")

    # Categories of Questions
    qa_sections = [
        ("Category 1: Project Overview & Core Fundamentals", [
            ("Q1. What is the core objective of FloraScan AI, and who is the intended end-user?",
             "FloraScan AI is an automated, web-based plant pathology advisory system. Its primary objective is to allow farmers, agricultural workers, and gardeners to diagnose crop diseases within 25 milliseconds using a smartphone camera. The system provides botanical identification, disease classification, damage severity quantification, treatment advisories, multilingual voice guidance, and an AI agronomist chatbot."),
            
            ("Q2. Why is plant disease detection an important computer science problem?",
             "Globally, plant pathogens cause over $220 billion in economic crop damage annually. Traditional diagnosis requires trained agronomists, who are scarce in rural farming regions. Computer science solves this through edge deep learning and computer vision, democratizing expert pathology knowledge instantly at zero marginal cost."),
            
            ("Q3. What makes FloraScan AI different from standard plant disease classifiers found online?",
             "Most online models are simple black-box classifiers that suffer from cross-species hallucination—for example, predicting Apple Scab on a Tomato leaf. FloraScan AI introduces a Two-Tier Hierarchical Bayesian Inference architecture: Stage 1 isolates the crop host, and Stage 2 computes disease probability conditioned strictly within that host. Furthermore, it incorporates OpenCV blur validation, explainable lesion contour segmentation, live weather risk filtering, and an AI assistant."),
            
            ("Q4. Did you build this project as a Monolith or a Microservices architecture?",
             "FloraScan AI uses a Decoupled Microservices Architecture. The frontend is an independent React Single Page Application (SPA), while the backend is a lightweight Python Flask REST microservice. This decouples user interface rendering from heavy PyTorch tensor computations and enables independent scaling."),
            
            ("Q5. Is the application responsive and mobile-friendly?",
             "Yes. The interface is engineered with Tailwind CSS using a mobile-first responsive layout (fluid grids, flexible touch dropzones, and media query breakpoints at sm, md, and lg). Farmers can access it directly via Google Chrome or Safari on Android and iOS devices.")
        ]),

        ("Category 2: HTML5, CSS3, and Modern JavaScript (ES6+)", [
            ("Q6. What HTML5 APIs did you use in FloraScan AI?",
             "We utilized three major HTML5 APIs: (1) HTML5 Media Capture API (`<input type='file' accept='image/*' capture='environment'>`) for opening the device camera directly, (2) HTML5 Web Speech API (`SpeechRecognition` and `SpeechSynthesis`) for voice search and audio playback, and (3) HTML5 Canvas and Drag-and-Drop APIs for interactive leaf uploading and visual contour overlays."),
            
            ("Q7. Why did you choose Tailwind CSS instead of regular Vanilla CSS or Bootstrap?",
             "Tailwind CSS uses utility-first atomic classes. Unlike Bootstrap, which forces pre-styled rigid components with heavy CSS overrides, Tailwind provides full design flexibility. Additionally, Tailwind uses PurgeCSS during the Vite production build to strip unused styles, keeping the final CSS bundle under 25 KB."),
            
            ("Q8. How does modern asynchronous JavaScript (ES6+) work in your frontend?",
             "All network requests in FloraScan AI use the ES6 `async/await` syntax with the native `fetch()` API. Asynchronous functions return Promises. Using `await` allows non-blocking execution while awaiting responses from Flask or Open-Meteo, preventing browser UI freezes."),
            
            ("Q9. What is the difference between `let`, `const`, and `var` in JavaScript?",
             "`var` is function-scoped and hoisted to the top, which can cause unpredictable bugs. `let` and `const` are block-scoped (confined to curly braces `{}`). `const` creates immutable variable references, while `let` allows reassignment. In FloraScan AI, we strictly use `const` for fixed values and functions, and `let` for mutable counters or state accumulators."),
            
            ("Q10. What is CORS and why did you configure it in Flask?",
             "CORS stands for Cross-Origin Resource Sharing. Browsers enforce the Same-Origin Policy, blocking requests when the frontend (e.g., `http://localhost:5173`) requests data from a different backend origin (e.g., `http://localhost:5000`). We used Flask-CORS to send `Access-Control-Allow-Origin: *` headers, allowing secure cross-origin API calls.")
        ]),

        ("Category 3: React 18, Vite & Component-Driven Architecture", [
            ("Q11. What is React and why did you choose it over vanilla JavaScript?",
             "React is a declarative, component-based JavaScript library for building user interfaces. It uses a Virtual DOM (Document Object Model) to minimize expensive direct browser DOM updates. When leaf prediction data arrives, React re-renders only the changed result components rather than reloading the entire webpage."),
            
            ("Q12. What React Hooks did you use in FloraScan AI?",
             "We extensively used: (1) `useState` for managing local component state (e.g., selected file, prediction results, modal visibility, audio status), (2) `useEffect` for handling side effects (fetching weather data on component mount, setting up speech listeners, and managing cleanup timers), and (3) `useRef` for directly referencing the file input and canvas DOM elements."),
            
            ("Q13. What is Vite and why is it preferred over Create React App (Webpack)?",
             "Vite is a modern frontend build tool. Create React App bundles the entire application code using Webpack before starting the dev server, resulting in slow startup times. Vite leverages native browser ES Modules (ESM) and esbuild (written in Go), providing instant server start (<300 ms) and lightning-fast Hot Module Replacement (HMR)."),
            
            ("Q14. How is state shared between components in FloraScan AI?",
             "State is managed through Component Composition and Top-Down Props Drilling from `App.jsx`. Shared state such as the active prediction object, scan history, and user authentication tokens are stored in the root `App.jsx` and passed down to child modals (`ScanHistoryModal`, `AuthModal`, `DiseaseGuideModal`)."),
            
            ("Q15. What is the purpose of `.env` files in Vite?",
             "Vite uses `.env` files to configure environment variables. Variables exposed to the client must begin with the `VITE_` prefix (e.g., `VITE_API_BASE_URL`). This allows dynamic switching between development (`http://localhost:5000`) and production cloud backends without touching source code.")
        ]),

        ("Category 4: Python 3.14 & Flask Microservices", [
            ("Q16. Why did you choose Flask over Django for the backend?",
             "Django is a heavy, 'batteries-included' monolithic framework with an integrated ORM, admin panel, and template engine, which adds unnecessary overhead for a purely API-driven service. Flask is a minimalist, unopinionated microframework. It gives complete freedom to integrate PyTorch and OpenCV without database locks or architectural bloat."),
            
            ("Q17. How does Flask handle incoming image files from the frontend?",
             "The frontend transmits the image as a `multipart/form-data` payload. In Flask, `request.files['file']` retrieves the file stream. We read the raw byte stream into memory and decode it using `cv2.imdecode(np.frombuffer(file_bytes, np.uint8), cv2.IMREAD_COLOR)`—processing it entirely in RAM without writing temporary files to the disk."),
            
            ("Q18. What is WSGI and how does Flask run in production?",
             "WSGI stands for Web Server Gateway Interface—a standard calling convention for web servers to forward requests to Python web applications. For development, Flask uses its built-in development server. For production, Flask runs behind a production WSGI HTTP server like Gunicorn or uWSGI, handling concurrent requests using multiple worker processes."),
            
            ("Q19. How did you handle errors and exceptions in your Flask routes?",
             "All critical operations in `/predict` and `/api/chat` are wrapped in structured `try...except` blocks. If an unhandled error occurs, Flask returns a standard JSON object containing `{ 'error': 'Description', 'status': 500 }` accompanied by the proper HTTP status code, preventing backend server crashes."),
            
            ("Q20. Why do you use Python for machine learning instead of JavaScript?",
             "Python is the undisputed industry standard for scientific computing and machine learning. It provides optimized C/C++ backend bindings through libraries like PyTorch, NumPy, and OpenCV, offering multi-threaded SIMD CPU optimizations and GPU CUDA acceleration that JavaScript cannot match.")
        ]),

        ("Category 5: Machine Learning & Deep Neural Networks", [
            ("Q21. Which deep learning model architecture did you use and why?",
             "We selected MobileNetV3-Small. Standard models like ResNet-50 (98 MB) or VGG-16 (528 MB) have tens of millions of parameters, requiring massive RAM and GPU servers. MobileNetV3-Small requires only 9.15 MB, operates in <25 ms on an ordinary CPU, and uses inverted residual blocks, depthwise separable convolutions, and squeeze-and-excitation attention to achieve 97.8% accuracy."),
            
            ("Q22. What is Depthwise Separable Convolution?",
             "Standard 2D convolution applies an N-channel filter simultaneously across spatial dimensions and depth, which is computationally expensive. Depthwise Separable Convolution splits this into two steps: (1) Depthwise Convolution: applies a single spatial filter per input channel, and (2) Pointwise Convolution: applies a 1x1 convolution to mix channel outputs. This reduces computational FLOPs and parameter count by 80% to 90%."),
            
            ("Q23. What is Transfer Learning and how did you apply it?",
             "Transfer Learning is a technique where a model pretrained on a massive general dataset (such as ImageNet-1K with 1.2 million images) is repurposed for a specific domain. The convolutional backbone already knows how to detect edges, curves, color blobs, and textures. We froze the lower feature extractor and trained a custom classification head on plant pathology images."),
            
            ("Q24. Explain the custom classifier head in `model.py`.",
             "In `model.py`, torchvision's default 1000-class classifier was replaced with a customized 4-layer sequential block: `Linear(in_features=576, out_features=256) -> Hardswish() -> Dropout(p=0.3) -> Linear(in_features=256, out_features=17)`. The Dropout layer randomly deactivates 30% of neurons during training to prevent overfitting, and Hardswish provides non-linear activation with fast quantization support."),
            
            ("Q25. What is Softmax and why is it used?",
             "Softmax is an activation function that converts a vector of raw unnormalized model outputs (logits) into a probability distribution. It exponentiates each logit and normalizes by the sum of exponentials: `Softmax(z_i) = exp(z_i) / sum(exp(z_j))`. All output probabilities sum to 1.0 (100%), allowing probabilistic interpretation."),
            
            ("Q26. Explain the Two-Tier Hierarchical Inference mechanism.",
             "In `predictor.py`, rather than picking the global maximum of 17 classes, inference is split into two stages: Stage 1 sums probabilities belonging to each botanical host (Apple, Citrus, Pepper, Potato, Rose, Tomato, Cucumber). The host with the highest cumulative probability is selected. Stage 2 re-normalizes probabilities strictly within that winning host. This mathematically guarantees that cross-host misclassifications (e.g., Tomato diagnosed with Rose disease) are impossible.")
        ]),

        ("Category 6: Computer Vision & OpenCV Image Processing", [
            ("Q27. Why do you use OpenCV alongside Deep Learning?",
             "Deep neural networks are susceptible to poor input quality (e.g., blurry images or extreme shadow). OpenCV acts as a deterministic preprocessing and validation gatekeeper before the neural network runs. It validates image sharpness, balances illumination, and segments visible lesions to provide explainable visual feedback to the farmer."),
            
            ("Q28. How does blur detection work using the Laplacian operator?",
             "In `image_preprocessing.py`, we convert the image to grayscale and convolve it with a 3x3 Laplacian kernel [[0, 1, 0], [1, -4, 1], [0, 1, 0]]. The Laplacian computes the second spatial derivative, highlighting rapid intensity changes (edges). We calculate the statistical variance: `Var = sum((L - mean)^2) / N`. Sharp images have high edge variance, while blurry images have low variance. If variance is < 25, we reject the image as blurry."),
            
            ("Q29. What is CLAHE and why is it used?",
             "CLAHE stands for Contrast Limited Adaptive Histogram Equalization. Outdoor agricultural photography suffers from harsh shadows or glare. Standard histogram equalization enhances global contrast, which over-amplifies noise. CLAHE operates on localized 8x8 tile grids and clips the histogram at a limit of 2.0. We apply it specifically to the L (Lightness) channel in LAB color space, preserving natural plant green hues while evening out lighting."),
            
            ("Q30. How do you calculate the percentage of lesion surface damage?",
             "We convert the leaf image into HSV (Hue, Saturation, Value) color space. We create a binary mask of healthy green tissue (Hue 35 to 85) and a binary mask of necrotic diseased tissue (brown, yellow, black spots, Hue 10 to 30). We perform morphological closing with an elliptical structuring element to fill gaps. The damage percentage is calculated as: `(Lesion Pixels / Total Leaf Pixels) * 100`."),
            
            ("Q31. How does OpenCV generate the explainable contour overlay?",
             "Using `cv2.findContours()`, OpenCV traces the outer boundary of the leaf (drawn in bright green) and the boundaries of detected disease lesions (shaded in translucent red). This overlay is encoded into a Base64 JPEG string and returned to the frontend, proving to the user exactly where the algorithm identified the disease.")
        ]),

        ("Category 7: REST APIs, Endpoints & Network Communication", [
            ("Q32. What is a REST API and what HTTP methods did you use?",
             "REST (Representational State Transfer) is an architectural style for networked applications using standard HTTP methods and stateless communication. FloraScan AI uses: (1) `GET` for fetching server status, scan history (`/api/scans`), and disease guides, and (2) `POST` for submitting leaf images for analysis (`/predict`) and sending chat prompts (`/api/chat`)."),
            
            ("Q33. What payload format is returned by `/predict`?",
             "The `/predict` endpoint returns a structured JSON payload containing: `host` (plant species), `disease` (pathogen diagnosis), `confidence` (percentage), `severity` (Low/Medium/High), `lesion_percentage` (numerical float), `treatment` (organic and chemical remedies), `visual_overlay` (Base64 JPEG), and `is_blurry` (boolean flag)."),
            
            ("Q34. How did you integrate the Open-Meteo Weather API?",
             "In `src/components/WeatherAlert.jsx`, the browser retrieves the user's geographic coordinates via the HTML5 Geolocation API (`navigator.geolocation.getCurrentPosition`). It then calls the open REST endpoint `https://api.open-meteo.com/v1/forecast` with latitude, longitude, hourly precipitation probability, and wind speed. No proprietary API key is required."),
            
            ("Q35. Why did you route Google Gemini API calls through the Flask backend rather than calling it directly from React?",
             "Security best practices dictate that private API keys must never be exposed on the frontend client. If Gemini was called directly from React, anyone could open Chrome DevTools, view network headers, and steal our Google API key. By routing requests through `/api/chat`, the Flask backend acts as a secure reverse proxy, storing the `GEMINI_API_KEY` safely in server-side environment variables."),
            
            ("Q36. How does the frontend handle server timeouts on free cloud hosts (like Render)?",
             "Free cloud server instances sleep after inactivity and can take 20 to 40 seconds to wake up (cold start). We configured an `AbortController` in `api.js` with an extended timeout of 60 seconds (instead of failing after 3.5 seconds) and added user-facing loading indicators ('Waking up AI engine...') so the user knows the server is warming up.")
        ]),

        ("Category 8: Database & Authentication", [
            ("Q37. What database did you use and why?",
             "We integrated Neon Serverless PostgreSQL. Traditional relational databases (like local MySQL) require dedicated server provisioning, constant RAM allocation, and manual scaling. Neon decouples compute from storage, scaling compute to zero when idle to save costs while persisting structured scan logs reliably with automatic SSL encryption."),
            
            ("Q38. Why did you use Connection Pooling (`psycopg_pool`) instead of opening new database connections for every request?",
             "Establishing a new PostgreSQL TCP connection with SSL handshake takes 80 to 150 ms, creating severe latency and exhausting database server memory under concurrent user traffic. `psycopg_pool.ConnectionPool` maintains a reusable pool of 1 to 5 active connections, dropping request connection acquisition latency to under 2 milliseconds."),
            
            ("Q39. What is the schema of the `plant_scans` table?",
             "The `plant_scans` table consists of: `id` (Primary Key, Serial/Integer), `user_id` (Text, indexed foreign reference to user), `host_plant` (Varchar 100), `disease_name` (Varchar 150), `confidence` (Numeric/Float), `severity` (Varchar 50), `lesion_percentage` (Numeric/Float), `image_url` (Text), and `created_at` (Timestamp with Time Zone, defaults to CURRENT_TIMESTAMP)."),
            
            ("Q40. How does authentication work in FloraScan AI?",
             "FloraScan AI integrates Neon Auth (built on Better Auth). Rather than storing vulnerable cleartext passwords or managing session tables in memory, it uses modern token-based authentication. Users authenticate via email OTP or social providers, receiving a cryptographically signed JWT token."),
            
            ("Q41. How does the Flask backend verify user JWTs securely?",
             "In `auth.py`, the backend uses `jwt.PyJWKClient` to retrieve the public JSON Web Key Set (JWKS) from the authentication server. It verifies incoming Bearer tokens using asymmetric EdDSA (Ed25519) cryptography. The backend verifies authenticity statelessly without querying the database for user credentials on every request.")
        ]),

        ("Category 9: System Architecture & Data Flow", [
            ("Q42. Trace what happens from the moment a user clicks 'Analyze Leaf' to the final diagnosis.",
             "1. The React client packages the image file into a `FormData` object and fires an asynchronous POST request to `/predict`.\n"
             "2. Flask receives the multipart stream, decodes bytes into an OpenCV BGR matrix, and checks for blur via Laplacian variance.\n"
             "3. The image is color-balanced via LAB CLAHE, transformed to PyTorch tensor format (3x224x224), and normalized using ImageNet statistics.\n"
             "4. MobileNetV3-Small runs forward inference, producing 17 logits. Softmax generates class probabilities.\n"
             "5. Hierarchical inference identifies the host plant and filters pathogen probabilities within that host.\n"
             "6. OpenCV segments the lesion surface area in HSV space and renders an explainable contour overlay.\n"
             "7. If authenticated, the scan is logged asynchronously into the Neon PostgreSQL database.\n"
             "8. The frontend receives the JSON response, renders probability bars, speaks the diagnosis via speech synthesis, and opens the treatment advisory."),
            
            ("Q43. What is the difference between Synchronous and Asynchronous execution in your system?",
             "Synchronous execution blocks subsequent code until the current task completes. Asynchronous execution allows other tasks to continue while waiting for a background operation. In FloraScan AI, neural inference and image processing are synchronous on the worker thread, while network I/O (`fetch`), weather requests, database logging, and speech synthesis run asynchronously."),
            
            ("Q44. What happens if the backend server goes down?",
             "The React frontend includes graceful fallback error handling. If `fetch()` throws a network error, the UI catches the exception, clears loading spinners, and presents an informative alert: 'Backend service unavailable. Please check your connection or restart the local server.' The UI does not crash or display an unhandled white-screen error."),
            
            ("Q45. How does the Web Speech API work?",
             "The Web Speech API is built into modern browsers. It provides two interfaces: (1) `SpeechRecognition` processes microphone audio into text transcripts for hands-free queries, and (2) `SpeechSynthesis` converts text strings (disease diagnosis and treatment advice) into synthesized voice audio through the device speakers in multiple accents and languages.")
        ]),

        ("Category 10: Limitations & Edge Cases", [
            ("Q46. What are the key limitations of your current deep learning model?",
             "1. Limited Domain: The model is trained on 17 specific crop-pathogen combinations across 7 host plants; it cannot diagnose un-trained species like wheat, paddy, or sugarcane.\n"
             "2. Single Leaf Focus: It requires close-up single-leaf photography and cannot diagnose whole-tree wilt or root rot.\n"
             "3. Laboratory vs. Field Bias: Deep learning models trained on uniform laboratory backgrounds can experience reduced accuracy in cluttered outdoor fields with weeds."),
            
            ("Q47. How does the system handle an image that is NOT a plant leaf (e.g., a photo of a shoe or car)?",
             "In `predictor.py`, the model includes a confidence threshold filter. If the maximum host probability fails to exceed 50%, or if the top disease confidence is below 40%, the system flags the prediction as 'Uncertain / Out-of-Distribution Leaf' and prompts the user to provide a clear, close-up photograph of a recognized plant leaf."),
            
            ("Q48. What happens when a leaf has two different diseases simultaneously?",
             "Currently, the classification head uses Softmax, which is mutually exclusive—it forces class probabilities to sum to 1.0, assuming single-label diagnosis. In real fields, a leaf may have both Early Blight and Bacterial Spot. Future iterations will replace Softmax with independent Sigmoid binary cross-entropy units for multi-label diagnosis.")
        ]),

        ("Category 11: Future Scope & Production Roadmap", [
            ("Q49. How would you deploy FloraScan AI for production use by thousands of real farmers?",
             "For production deployment: (1) Containerize the Flask backend into a Docker image, (2) Deploy it on a managed container service (AWS ECS, Google Cloud Run, or Render) with automatic horizontal autoscaling, (3) Host the React frontend on a global CDN (Vercel or Cloudflare Pages), and (4) Store uploaded leaf photos in AWS S3 or Google Cloud Storage."),
            
            ("Q50. How can this website be converted into a mobile app?",
             "FloraScan AI is already designed with responsive mobile principles. It can be converted into a Progressive Web App (PWA) by adding a `manifest.json` and a Service Worker for offline caching and home screen installation. Alternatively, it can be wrapped using Capacitor or React Native to distribute on Google Play Store with native camera access."),
            
            ("Q51. How would you implement fully offline diagnosis in rural areas without internet?",
             "We can convert the PyTorch `.pth` model to TensorFlow.js or ONNX Web Runtime (ONNX.js). This allows the neural network weights to be downloaded once into the browser's IndexedDB and executed directly on the mobile phone's WebGL or WebGPU hardware—enabling 100% offline inference in remote agricultural fields."),
            
            ("Q52. What hardware edge devices could run FloraScan AI directly on a farm?",
             "Due to MobileNetV3-Small's compact 9.15 MB size and low compute requirement (0.06 GFLOPs), it can easily run on a Raspberry Pi 4, NVIDIA Jetson Nano, or an ESP32-CAM microcontroller mounted on agricultural spraying drones or autonomous greenhouse tractors.")
        ])
    ]

    total_q_count = 0
    for cat_title, q_list in qa_sections:
        add_header(doc, cat_title, level=1)
        for q, a in q_list:
            total_q_count += 1
            p_q = doc.add_paragraph()
            p_q.paragraph_format.space_before = Pt(8)
            p_q.paragraph_format.space_after = Pt(2)
            r_q = p_q.add_run(q)
            r_q.font.bold = True
            r_q.font.size = Pt(10.5)
            r_q.font.color.rgb = C_DARK_GREEN

            p_a = doc.add_paragraph()
            p_a.paragraph_format.left_indent = Inches(0.2)
            p_a.paragraph_format.space_after = Pt(6)
            p_a.paragraph_format.line_spacing = 1.15
            r_ans_tag = p_a.add_run("Answer: ")
            r_ans_tag.font.bold = True
            r_ans_tag.font.size = Pt(10)
            r_ans_tag.font.color.rgb = C_SLATE_MUTED
            r_a = p_a.add_run(a)
            r_a.font.size = Pt(10)
            r_a.font.color.rgb = C_SLATE_DARK

    doc.add_paragraph().paragraph_format.space_after = Pt(12)
    add_callout(doc, f"SUMMARY OF VIVA PREPARATION GUIDE",
                f"Total Questions Compiled: {total_q_count} Questions.\n"
                "All answers are aligned with the actual implementation of FloraScan AI in your repository. "
                "Review these questions thoroughly, practice speaking the answers out loud, and keep your tone polite, confident, and technically precise during the viva examination.",
                border_color="059669", bg_color="ECFDF5")

    doc.save(VIVA_DOCX_PATH)
    print(f"[OK] Successfully saved: {VIVA_DOCX_PATH} ({total_q_count} questions)")

if __name__ == "__main__":
    build_viva_questions()
