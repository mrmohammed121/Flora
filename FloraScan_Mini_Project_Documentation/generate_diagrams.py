import os
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.patches as patches

DOCS_DIR = r"c:\Users\abhis\Downloads\WDC\FloraScan_Mini_Project_Documentation"
os.makedirs(DOCS_DIR, exist_ok=True)

def draw_system_architecture():
    fig, ax = plt.subplots(figsize=(16, 11), dpi=300)
    ax.set_xlim(0, 16)
    ax.set_ylim(0, 11)
    ax.axis('off')

    # Background
    fig.patch.set_facecolor('#f8fafc')
    ax.set_facecolor('#f8fafc')

    # Main Title Header
    header_box = patches.FancyBboxPatch((0.5, 9.8), 15.0, 0.9, boxstyle="round,pad=0.1,rounding_size=0.15",
                                        facecolor="#064e3b", edgecolor="#047857", linewidth=2)
    ax.add_patch(header_box)
    ax.text(8.0, 10.35, "FLORASCAN AI — SYSTEM ARCHITECTURE & INTEGRATION PIPELINE", 
            ha='center', va='center', fontsize=18, fontweight='bold', color='white', fontfamily='sans-serif')
    ax.text(8.0, 9.98, "Deep Transfer Learning (MobileNetV3), OpenCV Preprocessing, Neon PostgreSQL & Google Gemini Integration", 
            ha='center', va='center', fontsize=11, color='#a7f3d0', fontfamily='sans-serif')

    def draw_card(x, y, w, h, title, subtitle, color_top, color_bg, items):
        # Card Background
        card = patches.FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.08,rounding_size=0.12",
                                      facecolor=color_bg, edgecolor=color_top, linewidth=1.8)
        ax.add_patch(card)
        # Header banner
        header = patches.FancyBboxPatch((x, y + h - 0.55), w, 0.55, boxstyle="round,pad=0.0,rounding_size=0.08",
                                        facecolor=color_top, edgecolor=color_top, linewidth=1)
        ax.add_patch(header)
        ax.text(x + w/2, y + h - 0.28, title, ha='center', va='center', fontsize=11, fontweight='bold', color='white')
        if subtitle:
            ax.text(x + w/2, y + h - 0.72, subtitle, ha='center', va='center', fontsize=8.5, fontstyle='italic', color='#475569')

        # List items
        start_y = y + h - 0.95
        line_height = (h - 1.05) / max(len(items), 1)
        for i, item in enumerate(items):
            item_y = start_y - (i * line_height)
            ax.text(x + 0.25, item_y, f"• {item}", ha='left', va='center', fontsize=8.5, color='#1e293b')

    # LAYER 1: CLIENT FRONTEND (Top Row)
    draw_card(0.6, 6.4, 4.4, 3.1, "1. USER INTERFACE & CAPTURE", "React 18, Vite 5, Tailwind CSS",
              "#059669", "#ecfdf5", [
                  "Foliar Camera Capture (WebRTC)",
                  "Client-side Image Optimization (<150KB)",
                  "Interactive Diagnostic Studio View",
                  "Real-time Multilingual (EN, KN, HI)",
                  "Prescription PDF Engine (jsPDF)",
                  "Nearby Agri-Shops Leaflet Map"
              ])

    draw_card(5.8, 6.4, 4.4, 3.1, "2. CONVERSATIONAL & VOICE ASSISTANT", "Voice-Glow, ElevenLabs & Gemini",
              "#0284c7", "#f0f9ff", [
                  "Web SpeechRecognition Audio Stream",
                  "VoiceBeam Dynamic Frequency Glow",
                  "Krishi Sakha Copilot Chat Interface",
                  "Hybrid ElevenLabs TTS + WebSpeech",
                  "Active Leaf Pathology Context Binding",
                  "Spray Tank Dosage Mixing Calculator"
              ])

    draw_card(11.0, 6.4, 4.4, 3.1, "3. SECURITY & AUTHENTICATION", "Neon Auth & Better Auth Client",
              "#7c3aed", "#faf5ff", [
                  "Neon Managed Better Auth Engine",
                  "Cryptographic EdDSA / Ed25519 JWT",
                  "Session & Token State Management",
                  "Cloud Scan History Storage Sync",
                  "Strict User-Level Access Control",
                  "Zero Secret Exposure on Frontend"
              ])

    # MIDDLE CONNECTOR: REST API GATEWAY
    gw_box = patches.FancyBboxPatch((0.6, 5.3), 14.8, 0.75, boxstyle="round,pad=0.05,rounding_size=0.1",
                                    facecolor="#0f172a", edgecolor="#334155", linewidth=2)
    ax.add_patch(gw_box)
    ax.text(8.0, 5.67, "SECURE REST API GATEWAY — FLASK PYTHON 3.14 BACKEND MICROSERVICE",
            ha='center', va='center', fontsize=12, fontweight='bold', color='white')
    ax.text(8.0, 5.42, "Endpoints: POST /predict  |  POST /api/chat  |  POST /api/verify  |  POST /api/vision  |  GET /api/scans  |  GET /api/db/health",
            ha='center', va='center', fontsize=8.5, color='#94a3b8')

    # Arrows from Layer 1 to Gateway
    for arrow_x in [2.8, 8.0, 13.2]:
        ax.annotate('', xy=(arrow_x, 6.05), xytext=(arrow_x, 6.4),
                    arrowprops=dict(facecolor='#0f172a', edgecolor='#0f172a', width=1.8, headwidth=6, shrink=0.05))

    # Arrows from Gateway to Layer 2
    for arrow_x in [2.8, 8.0, 13.2]:
        ax.annotate('', xy=(arrow_x, 4.5), xytext=(arrow_x, 5.3),
                    arrowprops=dict(facecolor='#0f172a', edgecolor='#0f172a', width=1.8, headwidth=6, shrink=0.05))

    # LAYER 2: BACKEND ENGINE & PROCESSING (Bottom Row)
    draw_card(0.6, 0.5, 4.4, 3.9, "4. OPENCV COMPUTER VISION ENGINE", "Preprocessing, CLAHE & Morphology",
              "#d97706", "#fffbeb", [
                  "Laplacian Variance Blur Filter (σ² < 35)",
                  "Resolution & Pigment Saturation Screening",
                  "CLAHE Illumination LAB Normalization",
                  "HSV Lamina Segmentation + Otsu Fallback",
                  "Morphological Closing & Foliar ROI",
                  "Lesion Surface Area % Calculation",
                  "Circularity, Roughness & Radial Rings",
                  "Base64 Explainable Red/Green Overlay"
              ])

    draw_card(5.8, 0.5, 4.4, 3.9, "5. TWO-TIER NEURAL INFERENCE", "PyTorch MobileNetV3-Small & Gating",
              "#dc2626", "#fef2f2", [
                  "Pretrained MobileNetV3-Small Backbone",
                  "Custom 4-layer Classification Head",
                  "Stage 1: Botanical Host Identification",
                  "Stage 2: Within-Host Pathogen Routing",
                  "Cross-Host Misclassification = 0.0%",
                  "Out-of-Distribution (OOD) Background Filter",
                  "Human-in-the-Loop Clarification Prompting",
                  "Category Agronomy (Food vs Ornamental)"
              ])

    draw_card(11.0, 0.5, 4.4, 3.9, "6. CLOUD AI & NEON POSTGRESQL", "Database, JWKS Auth & Gemini",
              "#4f46e5", "#eef2ff", [
                  "Neon Serverless PostgreSQL (SSL Require)",
                  "Psycopg3 Connection Pool (1-5 conns)",
                  "Neon PyJWKClient EdDSA Token Verification",
                  "User Data Isolation (Single Tenant SQL)",
                  "Google Gemini 2.5 Flash Multimodal Vision",
                  "Krishi Sakha Cloud LLM with x-goog-api-key",
                  "Agronomic Knowledge Base Offline Fallback",
                  "Strict Pre-Harvest Safety Enforcements"
              ])

    plt.tight_layout()
    out_path = os.path.join(DOCS_DIR, "FloraScan_System_Architecture.png")
    plt.savefig(out_path, dpi=300, bbox_inches='tight')
    plt.close()
    print(f"[OK] Generated: {out_path}")

def draw_data_flow_diagram():
    fig, ax = plt.subplots(figsize=(15, 9), dpi=300)
    ax.set_xlim(0, 15)
    ax.set_ylim(0, 9)
    ax.axis('off')
    fig.patch.set_facecolor('#ffffff')
    ax.set_facecolor('#ffffff')

    # Title
    ax.text(7.5, 8.5, "FLORASCAN AI — DATA FLOW DIAGRAM (DFD LEVEL 1)", ha='center', va='center',
            fontsize=16, fontweight='bold', color='#0f172a')
    ax.text(7.5, 8.1, "Detailed Path of Foliar Specimen Data from Image Acquisition to Diagnostic Prescription",
            ha='center', va='center', fontsize=10, color='#64748b')

    def entity_box(x, y, w, h, text, color):
        p = patches.Rectangle((x, y), w, h, facecolor=color, edgecolor='#0f172a', linewidth=2)
        ax.add_patch(p)
        ax.text(x + w/2, y + h/2, text, ha='center', va='center', fontsize=9.5, fontweight='bold', color='white')

    def process_circle(x, y, r, num, text):
        c = patches.Circle((x, y), r, facecolor='#ecfdf5', edgecolor='#059669', linewidth=2.2)
        ax.add_patch(c)
        ax.text(x, y + 0.35, f"[{num}]", ha='center', va='center', fontsize=9, fontweight='bold', color='#065f46')
        ax.text(x, y - 0.15, text, ha='center', va='center', fontsize=8, color='#064e3b', multialignment='center')

    def datastore_box(x, y, w, h, text):
        p = patches.Rectangle((x, y), w, h, facecolor='#f8fafc', edgecolor='#334155', linewidth=1.5)
        ax.add_patch(p)
        # Top and bottom line only for datastore
        ax.plot([x, x+w], [y, y], color='#334155', linewidth=2)
        ax.plot([x, x+w], [y+h, y+h], color='#334155', linewidth=2)
        ax.text(x + w/2, y + h/2, text, ha='center', va='center', fontsize=8.5, fontweight='bold', color='#1e293b')

    # Entities
    entity_box(0.5, 4.5, 2.0, 1.2, "Farmer / User\n(Web Browser)", "#059669")
    entity_box(12.5, 5.8, 2.2, 1.2, "Google Gemini\nCloud API", "#0284c7")
    entity_box(12.5, 2.8, 2.2, 1.2, "Neon PostgreSQL\nCloud Database", "#7c3aed")

    # Processes
    process_circle(3.8, 5.1, 1.0, "1.0", "Image\nCompression &\nUpload")
    process_circle(6.8, 6.2, 1.0, "2.0", "OpenCV CLAHE &\nLesion Masking")
    process_circle(6.8, 3.8, 1.0, "3.0", "MobileNetV3\nTwo-Tier Routing")
    process_circle(9.8, 5.1, 1.0, "4.0", "Prescription &\nReport Synthesis")

    # Connectors
    def arrow(x1, y1, x2, y2, label="", dy=0.15):
        ax.annotate('', xy=(x2, y2), xytext=(x1, y1),
                    arrowprops=dict(facecolor='#0f172a', edgecolor='#0f172a', width=1.5, headwidth=5))
        if label:
            mx, my = (x1 + x2)/2, (y1 + y2)/2 + dy
            ax.text(mx, my, label, ha='center', va='center', fontsize=7.5, color='#334155',
                    bbox=dict(boxstyle="square,pad=0.1", fc="white", ec="none", alpha=0.85))

    arrow(2.5, 5.1, 2.8, 5.1, "Leaf Photo")
    arrow(4.8, 5.5, 5.8, 6.2, "JPEG File")
    arrow(4.8, 4.7, 5.8, 3.8, "Tensor (224x224)")
    arrow(7.8, 6.2, 8.8, 5.5, "Lesion %, Overlay")
    arrow(7.8, 3.8, 8.8, 4.7, "Pathogen & Host")
    arrow(10.8, 5.5, 12.5, 6.2, "Verification Query")
    arrow(12.5, 6.0, 10.8, 5.3, "Gemini Consensus")
    arrow(10.8, 4.7, 12.5, 3.4, "Scan Payload & JWT")
    arrow(9.8, 4.1, 9.8, 1.8)
    arrow(9.8, 1.8, 1.5, 1.8)
    arrow(1.5, 1.8, 1.5, 4.5, "Prescription & PDF Report")

    # Data store
    datastore_box(8.3, 0.6, 3.0, 0.8, "D1: Agronomic Diseases DB\n(diseases.json)")

    plt.tight_layout()
    out_path = os.path.join(DOCS_DIR, "FloraScan_Data_Flow_Diagram.png")
    plt.savefig(out_path, dpi=300, bbox_inches='tight')
    plt.close()
    print(f"[OK] Generated: {out_path}")

def draw_use_case_diagram():
    fig, ax = plt.subplots(figsize=(14, 9), dpi=300)
    ax.set_xlim(0, 14)
    ax.set_ylim(0, 9)
    ax.axis('off')
    fig.patch.set_facecolor('#ffffff')
    ax.set_facecolor('#ffffff')

    ax.text(7.0, 8.5, "FLORASCAN AI — USE CASE DIAGRAM", ha='center', va='center',
            fontsize=16, fontweight='bold', color='#0f172a')
    ax.text(7.0, 8.1, "Actor Interactions across Core Modules and Agricultural Services",
            ha='center', va='center', fontsize=10, color='#64748b')

    # System boundary box
    sys_box = patches.FancyBboxPatch((3.2, 0.5), 7.6, 7.2, boxstyle="round,pad=0.1,rounding_size=0.1",
                                     facecolor="#f8fafc", edgecolor="#059669", linewidth=2.5, linestyle="--")
    ax.add_patch(sys_box)
    ax.text(7.0, 7.45, "FloraScan AI System Boundary", ha='center', va='center',
            fontsize=11, fontweight='bold', color='#065f46')

    # Actors
    def draw_actor(x, y, name):
        # Head
        head = patches.Circle((x, y + 0.6), 0.22, facecolor='#1e293b', edgecolor='#0f172a')
        ax.add_patch(head)
        # Body
        ax.plot([x, x], [y + 0.38, y - 0.1], color='#1e293b', linewidth=2.5)
        # Arms
        ax.plot([x - 0.35, x + 0.35], [y + 0.2, y + 0.2], color='#1e293b', linewidth=2.5)
        # Legs
        ax.plot([x, x - 0.25], [y - 0.1, y - 0.6], color='#1e293b', linewidth=2.5)
        ax.plot([x, x + 0.25], [y - 0.1, y - 0.6], color='#1e293b', linewidth=2.5)
        ax.text(x, y - 0.9, name, ha='center', va='center', fontsize=9.5, fontweight='bold', color='#0f172a')

    draw_actor(1.5, 4.5, "Farmer / User\n(Mobile / Desktop)")
    draw_actor(12.5, 5.5, "Google Gemini AI\n(Cloud Intelligence)")
    draw_actor(12.5, 2.5, "Neon PostgreSQL\n(Persistence & Auth)")

    # Use cases
    use_cases = [
        (7.0, 6.8, "UC-1: Capture / Upload Leaf Photo"),
        (7.0, 5.9, "UC-2: Two-Tier Hierarchical Disease Scan"),
        (7.0, 5.0, "UC-3: View Severity & Explainable Lesion Mask"),
        (7.0, 4.1, "UC-4: Consult Krishi Sakha Voice/Chat Copilot"),
        (7.0, 3.2, "UC-5: Calculate Spray Dilution & Knapsack Dose"),
        (7.0, 2.3, "UC-6: Check Agro-Weather & Spraying Safety"),
        (7.0, 1.4, "UC-7: Save & Retrieve Historical Scan Records"),
        (7.0, 0.8, "UC-8: Download Diagnostic Prescription PDF")
    ]

    for ux, uy, utext in use_cases:
        ellipse = patches.Ellipse((ux, uy), 5.4, 0.62, facecolor='#ecfdf5', edgecolor='#047857', linewidth=1.5)
        ax.add_patch(ellipse)
        ax.text(ux, uy, utext, ha='center', va='center', fontsize=8.5, color='#064e3b', fontweight='bold')
        # Line from Farmer
        ax.plot([2.0, ux - 2.7], [4.5, uy], color='#94a3b8', linestyle=':', linewidth=1.2)

    # Secondary actor lines
    ax.plot([9.7, 12.0], [5.0, 5.5], color='#38bdf8', linewidth=1.5) # Gemini to UC-3/4
    ax.plot([9.7, 12.0], [4.1, 5.5], color='#38bdf8', linewidth=1.5)
    ax.plot([9.7, 12.0], [1.4, 2.5], color='#a855f7', linewidth=1.5) # Neon to UC-7

    plt.tight_layout()
    out_path = os.path.join(DOCS_DIR, "FloraScan_Use_Case_Diagram.png")
    plt.savefig(out_path, dpi=300, bbox_inches='tight')
    plt.close()
    print(f"[OK] Generated: {out_path}")

if __name__ == "__main__":
    draw_system_architecture()
    draw_data_flow_diagram()
    draw_use_case_diagram()
