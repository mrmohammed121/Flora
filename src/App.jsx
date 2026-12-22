import React, { useState, useRef, useEffect } from 'react';
import Navbar from './components/Navbar';
import HomePage from './components/HomePage';
import AboutPage from './components/AboutPage';
import AboutModal from './components/AboutModal';
import TeamModal from './components/TeamModal';
import DiseaseGuideModal from './components/DiseaseGuideModal';
import Footer from './components/Footer';
import FloraCopilot from './components/FloraCopilot';
import HeroAnimation, { HeroParticles } from './components/HeroAnimation';
import WeatherAlert from './components/WeatherAlert';
import SprayCalculator from './components/SprayCalculator';
import ScanHistoryModal from './components/ScanHistoryModal';
import AuthModal from './components/AuthModal';
import DashboardModal from './components/DashboardModal';
import { useAuth } from './context/AuthContext';
import { saveUserScan } from './utils/neonScanApi';
import NearbyShopsCard from './components/NearbyShopsCard';
import DiseaseDetailModal from './components/DiseaseDetailModal';
import { getDiseaseBySlug } from './data/diseasesData';
import { generatePdfReport } from './utils/generatePdfReport';
import { addScanToHistory } from './utils/scanStorage';
import { Camera, Upload, Layers, Play, CheckCircle2, AlertTriangle, ShieldCheck, Printer, Copy, RotateCcw, Sparkles, FileDown, Calculator, Clock, ThumbsUp, ThumbsDown, Eye, RefreshCw, ArrowLeft, BookOpen } from 'lucide-react';
import { useLanguage } from './context/LanguageContext';
import { verifyDiagnosisWithGemini, diagnoseWithGeminiVision } from './utils/geminiChat';
import { API_BASE_URL, PREDICTION_TIMEOUT_MS, resolvePredictionBaseUrl, warmBackend } from './config/api';
import { 
  getLocalizedSample, 
  getLocalizedDiseaseName, 
  getLocalizedCropName, 
  getLocalizedSeverity, 
  getLocalizedStatus, 
  LOCALIZED_PRESETS 
} from './locales/sampleDatabase';

const SAMPLE_DATABASE = {
  Early_Blight: {
    disease: "Early Blight",
    scientific_name: "Alternaria solani",
    status: "Infected",
    severity: "Moderate",
    confidence: 94.8,
    affected_area_pct: 18.2,
    chemical_overview: "Requires a 2-tier rotation combining curative systemic fungicides with protective multi-site barriers to halt lesion growth, protect healthy foliage, and eradicate airborne conidia.",
    tank_mix: "Combine a systemic curative with a contact protectant (e.g., Difenoconazole 0.5 ml/L + Mancozeb 2.0 g/L). Always perform a jar compatibility test prior to tank filling.",
    active_ingredients: [
      {
        name: "Chlorothalonil (e.g., Bravo Weather Stik, Daconil 720)",
        type: "Multi-site Contact / Protectant",
        frac_group: "FRAC M05",
        dosage_knapsack: "2.0 – 2.5 g per 1 L of water",
        dosage_broadcast: "1.8 – 2.2 kg/ha",
        phi: "0 days",
        rei: "12 hours",
        role: "Forms a wash-resistant protective film on leaf surfaces; inhibits fungal spore germination."
      },
      {
        name: "Azoxystrobin (e.g., Quadris, Amistar 250 SC)",
        type: "Translaminar / Curative Systemic",
        frac_group: "FRAC 11 (QoI)",
        dosage_knapsack: "0.8 – 1.0 ml per 1 L of water",
        dosage_broadcast: "400 – 500 ml/ha",
        phi: "0 – 1 day",
        rei: "4 hours",
        role: "Penetrates leaf cuticle; halts fungal mitochondrial ATP synthesis inside expanding lesions."
      },
      {
        name: "Difenoconazole (e.g., Score 250 EC)",
        type: "Acropetal Systemic / Curative",
        frac_group: "FRAC 3 (DMI)",
        dosage_knapsack: "0.5 ml per 1 L of water",
        dosage_broadcast: "250 – 300 ml/ha",
        phi: "7 days",
        rei: "12 hours",
        role: "Inhibits ergosterol biosynthesis; arrests expanding fungal mycelium inside vascular tissue."
      }
    ],
    spraying_schedule: {
      frequency: "Spray every 7 to 10 days during warm/humid spells (>80% RH, 24–29°C); extend to 10–14 days in dry weather.",
      resistance_stewardship: "Maximum 2 consecutive single-site fungicide applications before rotating to multi-site contact protectant.",
      application_window: "Early morning (06:30 – 09:30) after dew dries, or late afternoon (16:30 – 18:30). Avoid spraying above 30°C.",
      rainfastness: "Requires 2 to 4 hours rain-free drying window. Use non-ionic spreader/sticker surfactant."
    },
    safety_ppe: {
      ppe: "Chemical-resistant nitrile gloves, NIOSH N95/P95 particulate respirator, tight splash goggles, and waterproof rubber boots.",
      rei_summary: "4 to 24 Hours",
      phi_summary: "0 to 7 Days"
    },
    organic_remedy: "Prune infected lower foliage immediately and incinerate. Apply Bacillus subtilis bio-fungicide or copper octanoate spray every 7–10 days.",
    cultural_remedy: "Avoid overhead sprinkler irrigation; stake vines; maintain 60cm row spacing for ventilation; sanitize pruning shears with 70% alcohol."
  },
  Late_Blight: {
    disease: "Late Blight",
    scientific_name: "Phytophthora infestans",
    status: "Infected",
    severity: "Critical",
    confidence: 96.2,
    affected_area_pct: 32.5,
    chemical_overview: "Fast-acting oomycete water-mold disease. Requires emergency systemic anti-oomycete chemistries to arrest rapid canopy rot, stem collapse, and spore dissemination.",
    tank_mix: "Combine Metalaxyl-M with Mancozeb (e.g., Ridomil Gold MZ 68 WG). Alternate immediately with Cymoxanil or Dimethomorph to manage resistance.",
    active_ingredients: [
      {
        name: "Metalaxyl-M + Mancozeb (e.g., Ridomil Gold MZ 68 WG)",
        type: "Acropetal Systemic + Contact",
        frac_group: "FRAC 4 + M03",
        dosage_knapsack: "2.5 g per 1 L of water",
        dosage_broadcast: "2.0 – 2.5 kg/ha",
        phi: "7 days",
        rei: "24 hours",
        role: "Dual systemic-contact anti-oomycete action; halts RNA polymerase fungal synthesis."
      },
      {
        name: "Cymoxanil + Famoxadone (e.g., Equation Pro)",
        type: "Translaminar Post-Infection Curative",
        frac_group: "FRAC 27 + 11",
        dosage_knapsack: "0.4 – 0.5 g per 1 L of water",
        dosage_broadcast: "400 g/ha",
        phi: "3 days",
        rei: "12 hours",
        role: "Rapid penetration arresting incubating mycelium up to 48 hours post-infection."
      }
    ],
    spraying_schedule: {
      frequency: "Emergency frequency: Apply every 5 to 7 days during cool, saturated overcast weather (15–20°C, >90% RH).",
      resistance_stewardship: "Limit phenylamide (Group 4) to 2 sprays per cropping season. Always alternate with non-cross-resistant modes.",
      application_window: "Calm mornings or late evenings. Do not delay when disease warning alerts are triggered in your region.",
      rainfastness: "Requires minimum 2 hours rain-free drying period."
    },
    safety_ppe: {
      ppe: "Full chemical coverall, vapor/particulate respirator, chemical face shield, and chemical-resistant nitrile gloves.",
      rei_summary: "12 to 24 Hours",
      phi_summary: "3 to 7 Days"
    },
    organic_remedy: "Quarantine and destroy infected plants immediately. Spray preventive Bordeaux mixture (copper sulfate + lime) on surrounding buffer zone.",
    cultural_remedy: "Destroy cull piles; practice 3-year crop rotation away from solanaceous species; plant certified pathogen-free certified seed potatoes/seedlings."
  },
  Bacterial_Spot: {
    disease: "Bacterial Spot",
    scientific_name: "Xanthomonas perforans",
    status: "Infected",
    severity: "Moderate",
    confidence: 91.5,
    affected_area_pct: 12.4,
    chemical_overview: "Bacterial pathogen not managed by synthetic fungal QoI/DMI inhibitors. Requires fixed copper bactericide formulations synergized with Mancozeb to release free cupric ions.",
    tank_mix: "Copper Hydroxide (Kocide 3000) 1.5–2.0 g/L tank-mixed with Mancozeb (Dithane M-45) 1.5 g/L.",
    active_ingredients: [
      {
        name: "Copper Hydroxide (e.g., Kocide 3000 / Champion 50 WP)",
        type: "Multi-site Inorganic Bactericide",
        frac_group: "FRAC M01",
        dosage_knapsack: "1.5 – 2.0 g per 1 L of water",
        dosage_broadcast: "1.2 – 1.8 kg/ha",
        phi: "0 days",
        rei: "24 hours",
        role: "Denatures bacterial structural enzymes and disrupts membrane transport upon direct surface contact."
      },
      {
        name: "Streptomycin Sulfate / Oxytetracycline (where labeled)",
        type: "Bactericidal Antibiotic",
        frac_group: "FRAC 25",
        dosage_knapsack: "0.5 – 1.0 g per 1 L of water",
        dosage_broadcast: "200 – 400 g/ha",
        phi: "Check Local Regs",
        rei: "12 hours",
        role: "Inhibits bacterial protein translation during initial greenhouse seedling emergence."
      }
    ],
    spraying_schedule: {
      frequency: "Apply every 5 to 7 days during warm rainy conditions; extend to 10 days in dry weather.",
      resistance_stewardship: "Rotate with systemic acquired resistance (SAR) inducers like Acibenzolar-S-methyl (Actigard).",
      application_window: "Spray only when foliage is dry to prevent bacterial water-droplet transmission.",
      rainfastness: "Requires 3 to 4 hours rain-free drying period."
    },
    safety_ppe: {
      ppe: "Splash goggles, protective apron, nitrile rubber gloves, and particulate respirator.",
      rei_summary: "24 Hours",
      phi_summary: "0 to 1 Day"
    },
    organic_remedy: "Apply bio-control bacteriophages or certified copper octanoate. Seed soak in 50°C hot water for 25 minutes prior to sowing.",
    cultural_remedy: "Eliminate solanaceous weeds (nightshade); avoid working in fields when plants are wet with morning dew; utilize drip irrigation."
  },
  Healthy: {
    disease: "Healthy Leaf",
    scientific_name: "Optimal Foliage (Healthy Specimen)",
    status: "Healthy",
    severity: "None",
    confidence: 99.1,
    affected_area_pct: 0.0,
    chemical_overview: "Optimal foliar health detected. No synthetic curative fungicide spray required. Maintain routine cultural scouting and prophylactic biological bio-protection.",
    tank_mix: "Maintain balanced micronutrient and bio-stimulant foliar nutrition.",
    active_ingredients: [
      {
        name: "Bacillus amyloliquefaciens / B. subtilis",
        type: "Microbial Biological Fungicide",
        frac_group: "FRAC 44 (Bio)",
        dosage_knapsack: "2.0 – 3.0 ml per 1 L of water",
        dosage_broadcast: "1.0 – 1.5 L/ha",
        phi: "0 days",
        rei: "4 hours",
        role: "Colonizes leaf lamina to block pathogen attachment sites; stimulates systemic acquired resistance (SAR)."
      }
    ],
    spraying_schedule: {
      frequency: "Scout weekly. Apply prophylactic biological bio-fungicide every 14 days during active vegetative growth.",
      resistance_stewardship: "No synthetic resistance concerns. Safe for beneficial pollinators and predatory mites.",
      application_window: "Early morning or overcast days to ensure live microbial spore viability.",
      rainfastness: "Allow 2 hours drying."
    },
    safety_ppe: {
      ppe: "Standard agricultural protective equipment: eye protection, long sleeves, and dust mask during mixing.",
      rei_summary: "4 Hours",
      phi_summary: "0 Days"
    },
    organic_remedy: "Maintain compost tea applications, neem cake soil amendments, and beneficial mycorrhizal root inoculants.",
    cultural_remedy: "Continue drip irrigation, mulch soil surface, ensure adequate staking, and test soil nutrient balance every season."
  },
  Rose_Black_Spot: {
    disease: "Black Spot",
    crop: "Rose",
    botanical_host: {
      host: "Rose",
      botanical_name: "Rosa spp.",
      category: "ORNAMENTAL",
      family: "Rosaceae",
      confidence: 0.94,
      confidence_percent: 94.0
    },
    scientific_name: "Diplocarpon rosae",
    status: "Infected",
    severity: "High",
    confidence: 95.8,
    affected_area_pct: 21.6,
    morphology: {
      pattern: "feathery_fringed",
      pattern_display: "Feathery / Fringed Spreading Margins",
      margin_roughness: 1.46,
      circularity: 0.52,
      concentric_score: 0.04,
      diagnostic_note: "Diagnostic for Diplocarpon rosae (Rose Black Spot). Fringed hyphal margins rule out smooth circular Alternaria bullseye rings."
    },
    ornamental_care: {
      has_phi: false,
      petal_safety: "CRITICAL: Do NOT spray directly onto open rose petals or colored buds. Chemical contact causes immediate petal scorch, bleaching, and unmarketable blooms.",
      winter_sanitation: "Overwintering ascocarps survive in fallen leaf litter. Complete winter ground clean-up is mandatory before spring bud break."
    },
    chemical_overview: "Ornamental foliar protocol. Apply systemic triazole with protective strobilurin. Do not apply Pre-Harvest Interval (non-edible garden shrub). Avoid spraying open blooms.",
    tank_mix: "Tebuconazole 1.0 ml/L + non-ionic surfactant. Never spray open flowers.",
    active_ingredients: [
      {
        name: "Tebuconazole (e.g., Folicur / Bayer Disease Control)",
        type: "Systemic DMI Triazole",
        frac_group: "FRAC 3",
        dosage_knapsack: "1.0 – 1.5 ml per 1 L water",
        dosage_broadcast: "N/A (Ornamental Shrub)",
        phi: "None (Non-edible ornamental)",
        rei: "12 hours (until dry)",
        role: "Inhibits sterol biosynthesis in expanding black spot hyphae."
      },
      {
        name: "Trifloxystrobin + Tebuconazole (e.g., Nativo)",
        type: "Translaminar + Systemic",
        frac_group: "FRAC 11 + FRAC 3",
        dosage_knapsack: "0.8 – 1.0 g per 1 L water",
        dosage_broadcast: "N/A (Ornamental Shrub)",
        phi: "None (Non-edible ornamental)",
        rei: "12 hours",
        role: "Dual protective barrier against spore germination with curative halt."
      }
    ],
    spraying_schedule: {
      frequency: "Apply every 7 to 10 days during humid periods.",
      application_window: "Early morning or late afternoon (avoid spraying under full sun).",
      rainfastness: "Requires 2 hours drying window.",
      special_warning: "CRITICAL: Do NOT spray open flower petals."
    },
    safety_ppe: {
      ppe: "Nitrile gloves, splash goggles, dust mask.",
      rei_summary: "12 hours",
      phi_summary: "Not Applicable (Non-Edible Ornamental)"
    },
    organic_remedy: "Potassium bicarbonate (3g/L) + horticultural oil (5ml/L) or Bacillus subtilis spray every 7 days.",
    cultural_remedy: "Water at the base using drip irrigation; prune center to open vase shape; rake and destroy all fallen leaves."
  }
};

export default function App() {
  const { language, setLanguage, t } = useLanguage();
  const [activeTab, setActiveTab] = useState('upload'); // 'upload' | 'camera' | 'presets'
  const [selectedFile, setSelectedFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState('');
  const [isCameraActive, setIsCameraActive] = useState(false);
  const [cameraFacingMode, setCameraFacingMode] = useState('environment'); // 'environment' | 'user'
  const [cameraError, setCameraError] = useState('');
  const [capturedShot, setCapturedShot] = useState(null); // { file, url, metrics, frameCount, rejectedCount }
  const [isBurstCapturing, setIsBurstCapturing] = useState(false);
  const [burstProgress, setBurstProgress] = useState(null); // { captured, total, rejected, stage }
  const [cameraQuality, setCameraQuality] = useState({
    ready: false,
    stage: 'cameraStageInit',
    hint: 'Initializing camera...',
    brightness: 0,
    sharpness: 0,
    leafDetected: false,
    leafBox: null,
    coveragePct: 0,
    resolution: '',
  });
  const [extraViews, setExtraViews] = useState([]); // optional additional specimen views [{ organ, file, url }]
  const [isLoading, setIsLoading] = useState(false);
  const [loadingElapsed, setLoadingElapsed] = useState(0);
  const [diagnosisData, setDiagnosisData] = useState(null);
  const [analysisError, setAnalysisError] = useState(null);
  const [activePresetKey, setActivePresetKey] = useState(null);
  const [toastMessage, setToastMessage] = useState('');
  const [selectedCrop, setSelectedCrop] = useState('All'); // 'All' | 'Tomato' | 'Potato' | 'Apple' | 'Rose' | 'Fruit Tree'
  const [activeImageMode, setActiveImageMode] = useState('original'); // 'original' | 'overlay'
  const [fieldFeedback, setFieldFeedback] = useState(null); // null | 'confirmed' | 'reported'
  const [isVerifyingWithGemini, setIsVerifyingWithGemini] = useState(false);
  const [geminiVerification, setGeminiVerification] = useState(null);

  // View routing state: 'home' | 'studio' | 'about'
  // Always defaults to 'home' on initial load or browser refresh
  const [currentView, setCurrentView] = useState('home');

  // Modals state
  const [isAboutOpen, setIsAboutOpen] = useState(false);
  const [isTeamOpen, setIsTeamOpen] = useState(false);
  const [isGuideOpen, setIsGuideOpen] = useState(false);
  const [isSprayCalcOpen, setIsSprayCalcOpen] = useState(false);
  const [isHistoryOpen, setIsHistoryOpen] = useState(false);
  const [isAuthOpen, setIsAuthOpen] = useState(false);
  const [isDashboardOpen, setIsDashboardOpen] = useState(false);
  const { user, token, isAuthenticated, getProfile, updateProfile } = useAuth();
  const [userProfile, setUserProfile] = useState(null);
  const [isGeneratingPdf, setIsGeneratingPdf] = useState(false);
  const [selectedDiseaseGuide, setSelectedDiseaseGuide] = useState(null);
  const [calculatorResult, setCalculatorResult] = useState(null);
  const [nearbyCenters, setNearbyCenters] = useState(null);

  useEffect(() => {
    if (isAuthenticated && getProfile) {
      getProfile().then((res) => {
        if (res?.profile) setUserProfile(res.profile);
      }).catch(() => {});
    }
  }, [isAuthenticated]);

  useEffect(() => {
    setCalculatorResult(null);
    setNearbyCenters(null);
  }, [diagnosisData?.report_id, diagnosisData?.scan_id]);

  // Navigation handlers
  const handleOpenStudio = () => {
    warmBackend();
    setCurrentView('studio');
    if (window.history.pushState) {
      window.history.pushState(null, '', '#studio');
    } else {
      window.location.hash = '#studio';
    }
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const handleOpenAbout = () => {
    setCurrentView('about');
    if (window.history.pushState) {
      window.history.pushState(null, '', '#about');
    } else {
      window.location.hash = '#about';
    }
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const handleBackToHome = () => {
    setCurrentView('home');
    if (window.location.hash === '#about' || window.location.hash === '#studio') {
      try {
        window.history.pushState(null, '', window.location.pathname + window.location.search);
      } catch (e) {
        window.location.hash = '#home';
      }
    }
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  // Deep-linking / Hash Routing listener for SEO & internal links
  useEffect(() => {
    // Reset scroll restoration and URL hash on page load/refresh to always show the home hero section
    if ('scrollRestoration' in window.history) {
      window.history.scrollRestoration = 'manual';
    }
    if (window.location.hash) {
      try {
        window.history.replaceState(null, '', window.location.pathname + window.location.search);
      } catch (e) {
        window.location.hash = '';
      }
    }
    window.scrollTo({ top: 0, left: 0, behavior: 'instant' });

    const handleHashCheck = () => {
      const hash = window.location.hash;
      if (hash === '#about') {
        setCurrentView('about');
      } else if (hash === '#studio') {
        setCurrentView('studio');
      } else if (hash.startsWith('#disease-')) {
        const slug = hash.replace('#disease-', '');
        const found = getDiseaseBySlug(slug);
        if (found) setSelectedDiseaseGuide(found);
      } else if (hash === '#home' || hash === '' || hash === '#') {
        setCurrentView('home');
      }
    };
    window.addEventListener('hashchange', handleHashCheck);
    return () => window.removeEventListener('hashchange', handleHashCheck);
  }, []);

  // Pre-warm active backend (localhost on dev, Render in production) on load and keep alive while tab is open
  useEffect(() => {
    const warm = () => resolvePredictionBaseUrl().then((base) => fetch(`${base}/health?quick=1`, { method: 'GET' })).catch(() => {});
    warm();
    const id = setInterval(warm, 10 * 60 * 1000);
    return () => clearInterval(id);
  }, []);

  useEffect(() => {
    if (!isLoading) {
      setLoadingElapsed(0);
      return;
    }
    const id = setInterval(() => setLoadingElapsed((s) => s + 1), 1000);
    return () => clearInterval(id);
  }, [isLoading]);

  const videoRef = useRef(null);
  const canvasRef = useRef(null);
  const streamRef = useRef(null);
  const fileInputRef = useRef(null);
  const resultsRef = useRef(null);
  const uploadSeqRef = useRef(0);
  const activeRequestIdRef = useRef(null);
  const analyzeAbortRef = useRef(null);
  const lastFileSignatureRef = useRef(null);
  const lastBurstFilesRef = useRef([]);
  const burstAbortRef = useRef(false);

  const appT = {
    brandBadge: t('heroBadge'),
    brandDesc: t('heroSubtitle'),
    heroTitle: t('heroTitle'),
    heroTagline: t('heroTagline'),
    scanNowBtn: t('scanNowBtn', 'Scan Now'),
    inputTitle: t('inputTitle'),
    inputSubtitle: t('inputSubtitle'),
    tabUpload: t('tabUpload'),
    tabCamera: t('tabCamera'),
    tabPresets: t('tabPresets'),
    dropTitle: t('dropTitle', 'Drag & drop leaf photo here'),
    dropSubtitle: t('dropSubtitle'),
    browseBtn: t('browseBtn'),
    snapBtn: t('takeSnapshot'),
    presetsTitle: t('presetsTitle'),
    presetEarlyBlight: t('presetEarlyBlight'),
    presetEarlyBlightSub: t('presetEarlyBlightSub'),
    presetRoseBlackSpot: t('presetRoseBlackSpot'),
    presetRoseBlackSpotSub: t('presetRoseBlackSpotSub'),
    presetLateBlight: t('presetLateBlight'),
    presetLateBlightSub: t('presetLateBlightSub'),
    presetBacterialSpot: t('presetBacterialSpot'),
    presetBacterialSpotSub: t('presetBacterialSpotSub'),
    presetHealthy: t('presetHealthy'),
    presetHealthySub: t('presetHealthySub'),
    cameraReticle: t('cameraReticle'),
    analyzeBtn: t('analyzeBtn'),
    analyzing: t('analyzing'),
    growerTips: t('growerTips'),
    tip1: t('tip1'),
    tip2: t('tip2'),
    tip3: t('tip3'),
    outputTitle: t('resultsHeading'),
    outputSubtitle: t('outputSubtitle'),
    printBtn: t('printBtn'),
    copyBtn: t('copyBtn'),
    emptyTitle: t('emptyTitle'),
    emptyDesc: t('resultsPlaceholder'),
    statLesion: t('metricSurfaceArea'),
    statSeverity: t('metricSeverity'),
    statConfidence: t('metricConfidence'),
    clearBtn: t('clearBtn', 'Clear')
  };

  const showToast = (msg) => {
    setToastMessage(msg);
    setTimeout(() => setToastMessage(''), 3000);
  };

  const handleLanguageChange = (newLang) => {
    setLanguage(newLang);
    const msgs = {
      en: 'Language set to English',
      kn: 'ಭಾಷೆಯನ್ನು ಕನ್ನಡಕ್ಕೆ ಬದಲಾಯಿಸಲಾಗಿದೆ',
      hi: 'भाषा बदलकर हिंदी कर दी गई है'
    };
    showToast(msgs[newLang] || 'Language updated');
  };

  useEffect(() => {
    warmBackend();
  }, []);

  // Re-localize active diagnosis data whenever language is changed
  useEffect(() => {
    if (activePresetKey) {
      const localized = getLocalizedSample(activePresetKey, language);
      if (localized) {
        setDiagnosisData(prev => ({
          ...prev,
          ...localized
        }));
      }
    } else if (diagnosisData) {
      setDiagnosisData(prev => {
        if (!prev) return null;
        const rawDisease = prev.raw_disease_key || prev.disease;
        const rawCrop = prev.raw_crop_key || prev.crop;
        const rawSeverity = prev.raw_severity_key || prev.severity;
        const rawStatus = prev.raw_status_key || prev.status;
        return {
          ...prev,
          raw_disease_key: rawDisease,
          raw_crop_key: rawCrop,
          raw_severity_key: rawSeverity,
          raw_status_key: rawStatus,
          disease: getLocalizedDiseaseName(rawDisease, language),
          crop: getLocalizedCropName(rawCrop, language),
          severity: getLocalizedSeverity(rawSeverity, language),
          status: getLocalizedStatus(rawStatus, language)
        };
      });
    }
  }, [language, activePresetKey]);

  // Client-side image compression aligned with live camera fidelity (1280px @ 0.90)
  const compressImage = (file, maxWidth = 1280, maxHeight = 1280, quality = 0.90) => {
    return new Promise((resolve) => {
      if (!file.type.startsWith('image/') || file.size < 300 * 1024) {
        resolve(file);
        return;
      }
      const img = new Image();
      const objectUrl = URL.createObjectURL(file);
      img.src = objectUrl;
      img.onload = () => {
        URL.revokeObjectURL(objectUrl);
        let width = img.width;
        let height = img.height;

        if (width > maxWidth || height > maxHeight) {
          if (width > height) {
            height = Math.round((height * maxWidth) / width);
            width = maxWidth;
          } else {
            width = Math.round((width * maxHeight) / height);
            height = maxHeight;
          }
        }

        const canvas = document.createElement('canvas');
        canvas.width = width;
        canvas.height = height;
        const ctx = canvas.getContext('2d');
        ctx.drawImage(img, 0, 0, width, height);

        canvas.toBlob(
          (blob) => {
            if (blob) {
              const compressedFile = new File([blob], file.name || 'specimen.jpg', {
                type: 'image/jpeg',
                lastModified: Date.now()
              });
              resolve(compressedFile);
            } else {
              resolve(file);
            }
          },
          'image/jpeg',
          quality
        );
      };
      img.onerror = () => {
        URL.revokeObjectURL(objectUrl);
        resolve(file);
      };
    });
  };

  // Computes visible crop rect matching <video class="object-cover"> so preview reticle matches capture
  const getVisibleVideoCrop = (video) => {
    const vw = video?.videoWidth || 640;
    const vh = video?.videoHeight || 480;
    const cw = video?.clientWidth || vw;
    const ch = video?.clientHeight || vh;
    if (!vw || !vh || !cw || !ch) return { sx: 0, sy: 0, sw: vw, sh: vh, vw, vh };
    const vidAspect = vw / vh;
    const boxAspect = cw / ch;
    let sw = vw;
    let sh = vh;
    let sx = 0;
    let sy = 0;
    if (Math.abs(vidAspect - boxAspect) > 0.03) {
      if (vidAspect > boxAspect) {
        sw = Math.round(vh * boxAspect);
        sx = Math.max(0, Math.round((vw - sw) / 2));
      } else {
        sh = Math.round(vw / boxAspect);
        sy = Math.max(0, Math.round((vh - sh) / 2));
      }
    }
    return { sx, sy, sw, sh, vw, vh };
  };

  // Local browser-only frame quality & foliar bbox heuristic (128x96 downsample; never spams backend)
  const evaluateVideoFrameQuality = (video) => {
    if (!video || !video.videoWidth || !video.videoHeight) return null;
    try {
      const { sx, sy, sw, sh, vw, vh } = getVisibleVideoCrop(video);
      const w = 128;
      const h = 96;
      const c = document.createElement('canvas');
      c.width = w;
      c.height = h;
      const ctx = c.getContext('2d', { willReadFrequently: true });
      ctx.drawImage(video, sx, sy, sw, sh, 0, 0, w, h);
      const data = ctx.getImageData(0, 0, w, h).data;
      const gray = new Float32Array(w * h);
      const hist = new Float32Array(16);
      let lumSum = 0;
      let clipCount = 0;
      let leafPixels = 0;
      let minX = w, minY = h, maxX = -1, maxY = -1;

      for (let y = 0; y < h; y++) {
        for (let x = 0; x < w; x++) {
          const p = y * w + x;
          const i = p * 4;
          const r = data[i], g = data[i + 1], b = data[i + 2];
          const lum = 0.299 * r + 0.587 * g + 0.114 * b;
          gray[p] = lum;
          lumSum += lum;
          if (lum > 244) clipCount++;

          const maxC = Math.max(r, g, b);
          const minC = Math.min(r, g, b);
          const diff = maxC - minC;
          const isGreenLeaf = g > 28 && g >= r * 1.03 && g >= b * 1.05 && diff >= 12;
          const isDiseasedTissue = r > 58 && g > 38 && (r - b) >= 18 && diff >= 18 && lum < 232;
          const isFoliar = isGreenLeaf || isDiseasedTissue;

          if (isFoliar) {
            leafPixels++;
            if (x >= 4 && x < w - 4 && y >= 4 && y < h - 4) {
              if (x < minX) minX = x;
              if (x > maxX) maxX = x;
              if (y < minY) minY = y;
              if (y > maxY) maxY = y;
            }
          }
          // Coarse 16-bin chromaticity signature for scene-change reset detection
          const rgBin = Math.min(3, Math.floor((r / Math.max(1, r + g + b)) * 8));
          const gbBin = Math.min(3, Math.floor((g / Math.max(1, r + g + b)) * 8));
          hist[rgBin * 4 + gbBin] += 1;
        }
      }
      const totalPx = w * h;
      for (let k = 0; k < 16; k++) hist[k] /= totalPx;
      const brightness = lumSum / totalPx;
      const clipRatio = clipCount / totalPx;
      const coveragePct = (leafPixels / totalPx) * 100;

      // Center ROI Laplacian sharpness
      let lapSum = 0;
      let lapSq = 0;
      let nCenter = 0;
      for (let y = 14; y < h - 14; y++) {
        for (let x = 18; x < w - 18; x++) {
          const idx = y * w + x;
          const lap = Math.abs(4 * gray[idx] - gray[idx - 1] - gray[idx + 1] - gray[idx - w] - gray[idx + w]);
          lapSum += lap;
          lapSq += lap * lap;
          nCenter++;
        }
      }
      const meanLap = lapSum / Math.max(1, nCenter);
      const sharpness = lapSq / Math.max(1, nCenter) - meanLap * meanLap;

      const hasBox = maxX > minX + 8 && maxY > minY + 8 && coveragePct >= 6.0;
      const leafBox = hasBox
        ? {
            x: Math.max(0.03, minX / w),
            y: Math.max(0.03, minY / h),
            w: Math.min(0.94, (maxX - minX) / w),
            h: Math.min(0.94, (maxY - minY) / h),
          }
        : null;

      let stage = 'cameraStageLeafFound';
      let hint = 'Leaf focused cleanly — tap Scan Leaf.';
      let ready = true;
      if (brightness < 42) {
        stage = 'cameraStageSearch';
        hint = 'Improve lighting — scene is too dark.';
        ready = false;
      } else if (brightness > 234 || clipRatio > 0.22) {
        stage = 'cameraStageSearch';
        hint = 'Reduce harsh glare or direct sunlight reflection.';
        ready = false;
      } else if (!hasBox || coveragePct < 6.0) {
        stage = 'cameraStageSearch';
        hint = 'Position the leaf inside the scanning box.';
        ready = false;
      } else if (sharpness < 55) {
        stage = 'cameraStageLeafFound';
        hint = 'Hold camera steady — wait for autofocus or move slightly back.';
        ready = false;
      } else if (coveragePct < 11.0) {
        stage = 'cameraStageLeafFound';
        hint = 'Move closer to the leaf for lesion detail.';
        ready = false;
      }

      return {
        ready,
        stage,
        hint,
        brightness: Math.round(brightness),
        sharpness: Math.round(sharpness),
        leafDetected: hasBox,
        leafBox,
        coveragePct: Math.round(coveragePct),
        resolution: `${vw}x${vh}`,
        hist,
      };
    } catch {
      return null;
    }
  };

  const cosineSimilarityHist = (a, b) => {
    if (!a || !b || a.length !== b.length) return 1;
    let dot = 0, na = 0, nb = 0;
    for (let i = 0; i < a.length; i++) {
      dot += a[i] * b[i];
      na += a[i] * a[i];
      nb += b[i] * b[i];
    }
    const denom = Math.sqrt(na) * Math.sqrt(nb);
    return denom > 0 ? dot / denom : 1;
  };

  const encodeVideoCropBlob = (video, maxDim = 1280, quality = 0.92) =>
    new Promise((resolve) => {
      try {
        const { sx, sy, sw, sh } = getVisibleVideoCrop(video);
        const scale = Math.max(sw, sh) > maxDim ? maxDim / Math.max(sw, sh) : 1;
        const tw = Math.max(1, Math.round(sw * scale));
        const th = Math.max(1, Math.round(sh * scale));
        const canvas = canvasRef.current || document.createElement('canvas');
        canvas.width = tw;
        canvas.height = th;
        const ctx = canvas.getContext('2d');
        ctx.drawImage(video, sx, sy, sw, sh, 0, 0, tw, th);
        canvas.toBlob((blob) => resolve(blob || null), 'image/jpeg', quality);
      } catch {
        resolve(null);
      }
    });

  // Start Webcam preferring 1080p rear lens + continuous autofocus/exposure when supported
  const startCamera = async (facing = cameraFacingMode) => {
    setCameraError('');
    setCapturedShot(null);
    setBurstProgress(null);
    setIsBurstCapturing(false);
    setCameraQuality((prev) => ({
      ...prev,
      ready: false,
      stage: 'cameraStageInit',
      hint: t('cameraStageInit', 'Initializing camera...'),
      leafDetected: false,
      leafBox: null,
    }));

    if (typeof window !== 'undefined' && !window.isSecureContext && !['localhost', '127.0.0.1'].includes(window.location.hostname)) {
      setCameraError('Live camera requires an HTTPS connection. Please open via HTTPS or upload an image file.');
      setIsCameraActive(false);
      return;
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      setCameraError('Camera API is unsupported in this browser. Please upload a photo instead.');
      setIsCameraActive(false);
      return;
    }
    try {
      if (streamRef.current) {
        stopCamera();
      }
      const stream = await navigator.mediaDevices.getUserMedia({
        video: {
          facingMode: { ideal: facing },
          width: { ideal: 1920, min: 640 },
          height: { ideal: 1080, min: 480 },
        },
        audio: false,
      });
      streamRef.current = stream;
      const track = stream.getVideoTracks?.()[0];
      let resLabel = '';
      if (track) {
        try {
          const caps = track.getCapabilities ? track.getCapabilities() : {};
          const adv = {};
          if (Array.isArray(caps.focusMode) && caps.focusMode.includes('continuous')) adv.focusMode = 'continuous';
          if (Array.isArray(caps.exposureMode) && caps.exposureMode.includes('continuous')) adv.exposureMode = 'continuous';
          if (Array.isArray(caps.whiteBalanceMode) && caps.whiteBalanceMode.includes('continuous')) adv.whiteBalanceMode = 'continuous';
          if (Object.keys(adv).length > 0 && track.applyConstraints) {
            await track.applyConstraints({ advanced: [adv] }).catch(() => {});
          }
          const settings = track.getSettings ? track.getSettings() : {};
          if (settings.width && settings.height) {
            resLabel = `${settings.width}x${settings.height}`;
          }
        } catch {
          // Hardware constraint tuning is best-effort across browsers
        }
      }
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
      }
      setIsCameraActive(true);
      setCameraQuality((prev) => ({
        ...prev,
        stage: 'cameraStageSearch',
        hint: t('cameraStageSearch', 'Searching for leaf...'),
        resolution: resLabel || prev.resolution,
      }));
    } catch (err) {
      console.error("Camera access failed", err);
      const name = err?.name || '';
      if (name === 'NotAllowedError' || name === 'PermissionDeniedError') {
        setCameraError('Camera permission denied. Allow camera access in your browser settings or upload a photo.');
      } else if (name === 'NotFoundError' || name === 'DevicesNotFoundError') {
        setCameraError('No camera device detected on this device. Use Upload Photo or attach from gallery.');
      } else {
        setCameraError(t('cameraPermError') || 'Unable to start camera stream. Retry or upload a photo.');
      }
      setIsCameraActive(false);
    }
  };

  // Toggle between front and rear cameras
  const toggleCameraFacing = () => {
    const nextMode = cameraFacingMode === 'environment' ? 'user' : 'environment';
    setCameraFacingMode(nextMode);
    startCamera(nextMode);
  };

  // Stop Webcam cleanly (cancels any active burst loop and releases hardware track)
  const stopCamera = () => {
    burstAbortRef.current = true;
    setIsBurstCapturing(false);
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
    setIsCameraActive(false);
  };

  useEffect(() => {
    if (activeTab === 'camera' && currentView === 'studio' && !capturedShot) {
      startCamera(cameraFacingMode);
    } else {
      stopCamera();
    }
    return () => stopCamera();
  }, [activeTab, currentView]);

  useEffect(() => {
    if (activeTab !== 'camera' || currentView !== 'studio' || !isCameraActive || capturedShot || isBurstCapturing) return undefined;
    const timer = setInterval(() => {
      const q = evaluateVideoFrameQuality(videoRef.current);
      if (q) setCameraQuality(q);
    }, 550);
    return () => clearInterval(timer);
  }, [activeTab, currentView, isCameraActive, capturedShot, isBurstCapturing]);

  const cancelPendingAnalysis = (reason) => {
    burstAbortRef.current = true;
    if (analyzeAbortRef.current) {
      analyzeAbortRef.current.abort();
      analyzeAbortRef.current = null;
    }
    if (activeRequestIdRef.current) {
      console.info(`[FloraScan State] Invalidated in-flight requestId=${activeRequestIdRef.current} (${reason})`);
      activeRequestIdRef.current = null;
    }
    setIsLoading(false);
  };

  // Smart Multi-Frame Burst Capture: collects 3-5 clearest consistent frames, rejects blur, submits immediately
  const captureSnapshot = async () => {
    if (!videoRef.current || isBurstCapturing || isLoading) return;
    const video = videoRef.current;
    setActivePresetKey(null);
    cancelPendingAnalysis('camera_burst_scan');
    burstAbortRef.current = false;
    setIsBurstCapturing(true);
    setBurstProgress({ captured: 0, total: 5, rejected: 0, stage: t('cameraStageQuality', 'Checking image quality...') });

    const candidates = [];
    let rejectedCount = 0;
    let anchorHist = null;

    for (let step = 0; step < 6; step++) {
      if (burstAbortRef.current || !videoRef.current || activeTab !== 'camera') break;
      const metrics = evaluateVideoFrameQuality(video);
      if (!metrics) break;

      const isTooBlurryOrBad = metrics.sharpness < 42 || metrics.brightness < 35 || metrics.brightness > 238;
      if (isTooBlurryOrBad) {
        rejectedCount++;
      } else {
        // Scene-change stabilization reset if camera swung to a new plant mid-burst
        if (anchorHist && cosineSimilarityHist(anchorHist, metrics.hist) < 0.72) {
          candidates.length = 0;
          anchorHist = metrics.hist;
        }
        if (!anchorHist) anchorHist = metrics.hist;
        const maxDim = candidates.length === 0 ? 1280 : 960;
        const blob = await encodeVideoCropBlob(video, maxDim, 0.92);
        if (blob) {
          candidates.push({ blob, metrics });
        }
      }

      setBurstProgress({
        captured: candidates.length,
        total: 5,
        rejected: rejectedCount,
        stage: t('cameraStageQuality', 'Checking image quality...'),
      });
      if (candidates.length >= 5) break;
      await new Promise((r) => setTimeout(r, 200));
    }

    if (burstAbortRef.current || activeTab !== 'camera') {
      setIsBurstCapturing(false);
      setBurstProgress(null);
      return;
    }

    // Fallback to single sharpest current frame if strict burst gate kept none
    if (candidates.length === 0 && videoRef.current) {
      const fallbackMetrics = evaluateVideoFrameQuality(video) || cameraQuality;
      const fallbackBlob = await encodeVideoCropBlob(video, 1280, 0.92);
      if (fallbackBlob) {
        candidates.push({ blob: fallbackBlob, metrics: fallbackMetrics });
      }
    }

    setIsBurstCapturing(false);
    setBurstProgress(null);

    if (candidates.length === 0) {
      showToast('Unable to capture a clear frame — hold steady under even lighting.');
      return;
    }

    candidates.sort((a, b) => {
      if ((b.metrics.ready ? 1 : 0) !== (a.metrics.ready ? 1 : 0)) {
        return (b.metrics.ready ? 1 : 0) - (a.metrics.ready ? 1 : 0);
      }
      return (b.metrics.sharpness || 0) - (a.metrics.sharpness || 0);
    });

    const ts = Date.now();
    const burstFiles = candidates.slice(0, 5).map(
      (c, i) =>
        new File([c.blob], `camera-burst-${ts}-${i}.jpg`, {
          type: 'image/jpeg',
          lastModified: ts + i,
        })
    );
    const primaryFile = burstFiles[0];
    const primaryUrl = URL.createObjectURL(primaryFile);
    const bestMetrics = candidates[0].metrics;

    stopCamera();
    lastBurstFilesRef.current = burstFiles;
    uploadSeqRef.current += 1;
    lastFileSignatureRef.current = `burst:${primaryFile.size}:${primaryFile.lastModified}`;
    setCapturedShot({
      file: primaryFile,
      url: primaryUrl,
      metrics: bestMetrics,
      frameCount: burstFiles.length,
      rejectedCount,
    });
    setSelectedFile(primaryFile);
    setPreviewUrl(primaryUrl);
    setDiagnosisData(null);
    setAnalysisError(null);
    setGeminiVerification(null);
    setFieldFeedback(null);
    setExtraViews([]);
    setSelectedCrop('All');
    showToast(t('snapshotSuccess'));
    handleAnalyze(primaryFile, null, burstFiles);
  };

  const handleRetakeSnapshot = () => {
    cancelPendingAnalysis('camera_rescan');
    lastBurstFilesRef.current = [];
    setCapturedShot(null);
    setDiagnosisData(null);
    setAnalysisError(null);
    startCamera(cameraFacingMode);
  };

  const handleSubmitCapturedShot = () => {
    if (!capturedShot?.file) return;
    handleAnalyze(capturedShot.file, null, lastBurstFilesRef.current);
  };

  // Handle Drag & Drop / Upload File and immediately trigger analysis
  const handleFile = async (file) => {
    cancelPendingAnalysis('new_file_selected');
    setActivePresetKey(null);
    setAnalysisError(null);
    setDiagnosisData(null);
    setGeminiVerification(null);
    setFieldFeedback(null);
    setExtraViews([]);
    setSelectedCrop('All');

    if (!file.type.startsWith('image/')) {
      alert(t('invalidImageAlert'));
      return;
    }

    const seq = ++uploadSeqRef.current;
    const signature = `${file.name}:${file.size}:${file.lastModified}`;
    const changed = signature !== lastFileSignatureRef.current;
    lastFileSignatureRef.current = signature;

    const optimized = await compressImage(file);
    if (seq !== uploadSeqRef.current) return;

    console.info('[FloraScan Upload]', {
      uploadSeq: seq,
      filename: file.name,
      mimeType: optimized.type || file.type,
      originalSizeBytes: file.size,
      uploadSizeBytes: optimized.size,
      changed,
      source: 'file_input'
    });
    setSelectedFile(optimized);
    setPreviewUrl(URL.createObjectURL(optimized));
    handleAnalyze(optimized);
  };

  // Load Authentic Photographic Sample Preset
  const handlePresetSelect = async (presetKey) => {
    cancelPendingAnalysis('preset_selected');
    lastFileSignatureRef.current = `preset:${presetKey}`;
    setActivePresetKey(presetKey);
    const presetMap = {
      Early_Blight: '/images/diseases/early-blight.jpg',
      Late_Blight: '/images/diseases/late-blight.jpg',
      Bacterial_Spot: '/images/diseases/bacterial-spot.jpg',
      Rose_Black_Spot: '/images/diseases/rose-black-spot.jpg',
      Healthy: '/images/diseases/healthy.jpg'
    };

    const imagePath = presetMap[presetKey] || '/images/diseases/early-blight.jpg';
    try {
      const response = await fetch(imagePath);
      const blob = await response.blob();
      const file = new File([blob], `${presetKey.toLowerCase()}.jpg`, { type: 'image/jpeg' });
      setSelectedFile(file);
      setPreviewUrl(imagePath);
      const presetData = getLocalizedSample(presetKey, language) || SAMPLE_DATABASE[presetKey] || SAMPLE_DATABASE.Early_Blight;
      setDiagnosisData(presetData);
      persistScan(presetData, imagePath);
      showToast(t('toastLoadedPreset', { preset: getLocalizedDiseaseName(presetKey, language) }));
    } catch (err) {
      console.warn('Failed to load preset photo directly, using URL:', err);
      setPreviewUrl(imagePath);
      const presetData = getLocalizedSample(presetKey, language) || SAMPLE_DATABASE[presetKey] || SAMPLE_DATABASE.Early_Blight;
      setDiagnosisData(presetData);
      persistScan(presetData, imagePath);
    }
  };

  const handleSelectPreset = handlePresetSelect;


  const isDiagnosticReportEligible = (data) => {
    if (!data) return false;
    if (data.diagnosis_performed === false || data.unsupported || data.is_leaf === false) return false;
    const blockedStatuses = [
      'insufficient_quality',
      'unrecognized_species',
      'unsupported_species',
      'uncertain',
      'non_plant',
      'leaf_required',
      'identification_only'
    ];
    return !blockedStatuses.includes(data.status) && !blockedStatuses.includes(data.status_code);
  };

  // Persist scan record to local scan history storage and Neon PostgreSQL cloud database
  const persistScan = (resultData, thumb = previewUrl) => {
    if (!isDiagnosticReportEligible(resultData) || !resultData.disease) return;
    const scanRecord = {
      id: `scan_${Date.now()}`,
      timestamp: new Date().toISOString(),
      crop: resultData.crop || 'Foliar Specimen',
      diseaseName: resultData.disease,
      scientificName: resultData.scientific_name,
      confidence: resultData.confidence,
      lesionArea: resultData.affected_area_pct,
      severity: resultData.severity,
      status: resultData.status,
      thumbnail: thumb,
      chemicalOverview: resultData.chemical_overview,
      tankMix: resultData.tank_mix,
      diagnosis: resultData
    };
    // Keep local storage for offline / guest experience
    addScanToHistory(scanRecord);

    // When authenticated, securely sync to Neon PostgreSQL backend
    if (isAuthenticated) {
      saveUserScan(scanRecord).then((res) => {
        if (res && res.success) {
          console.log('[Neon] Scan persisted to Neon PostgreSQL cloud database:', res.scan?.id);
        }
      }).catch((err) => {
        console.warn('[Neon] Failed to persist scan to Neon backend:', err);
      });
    }
  };

  // Client-Side Fast Canvas Image Compressor (Prevents 4K camera upload stalls)
  const compressImageForAnalysis = (file, maxDim = 800, quality = 0.82) => {
    return new Promise((resolve) => {
      if (!file || !file.type?.startsWith('image/')) {
        return resolve(file);
      }
      const reader = new FileReader();
      reader.onload = (e) => {
        const img = new Image();
        img.onload = () => {
          let w = img.width;
          let h = img.height;
          if (w <= maxDim && h <= maxDim && file.size < 350 * 1024) {
            return resolve(file);
          }
          if (w > maxDim || h > maxDim) {
            if (w > h) {
              h = Math.round((h * maxDim) / w);
              w = maxDim;
            } else {
              w = Math.round((w * maxDim) / h);
              h = maxDim;
            }
          }
          const canvas = document.createElement('canvas');
          canvas.width = w;
          canvas.height = h;
          const ctx = canvas.getContext('2d');
          ctx.drawImage(img, 0, 0, w, h);
          canvas.toBlob(
            (blob) => {
              if (!blob) return resolve(file);
              const compressedFile = new File([blob], file.name.replace(/\.[^/.]+$/, "") + ".jpg", {
                type: "image/jpeg",
                lastModified: Date.now()
              });
              resolve(compressedFile);
            },
            'image/jpeg',
            quality
          );
        };
        img.onerror = () => resolve(file);
        img.src = e.target.result;
      };
      reader.onerror = () => resolve(file);
      reader.readAsDataURL(file);
    });
  };

  // Convert File / Blob to Base64 String
  const fileToBase64 = (file) => {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = reject;
      reader.readAsDataURL(file);
    });
  };

  const handleAddExtraView = async (organ, e) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file || !file.type.startsWith('image/')) return;
    const optimized = await compressImage(file);
    const url = URL.createObjectURL(optimized);
    setExtraViews((prev) => [...prev.filter((v) => v.organ !== organ).slice(0, 2), { organ, file: optimized, url }]);
  };

  const handleClearScan = () => {
    cancelPendingAnalysis('user_cleared');
    lastFileSignatureRef.current = null;
    if (fileInputRef.current) fileInputRef.current.value = '';
    setSelectedFile(null);
    setPreviewUrl('');
    setCapturedShot(null);
    setExtraViews([]);
    setDiagnosisData(null);
    setAnalysisError(null);
    setActivePresetKey(null);
    setGeminiVerification(null);
    setFieldFeedback(null);
    setSelectedCrop('All');
  };

  // Run AI Analysis with Low Latency Routing & Unified Multi-Frame Support
  const handleAnalyze = async (fileOverride = null, leafIdOverride = null, burstOverride = null) => {
    const targetFile = fileOverride instanceof Blob ? fileOverride : selectedFile;
    if (!targetFile) return;

    const activeBurst = Array.isArray(burstOverride)
      ? burstOverride
      : (lastBurstFilesRef.current?.length && targetFile === lastBurstFilesRef.current[0] ? lastBurstFilesRef.current : []);
    if (activeBurst.length === 0) {
      lastBurstFilesRef.current = [];
    }

    cancelPendingAnalysis('new_analyze_clicked');
    const requestId = `req_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
    activeRequestIdRef.current = requestId;

    const tStart = performance.now();
    console.time('FloraScan: End-to-End Analysis Pipeline');

    setIsLoading(true);
    setDiagnosisData(null);
    setAnalysisError(null);
    setGeminiVerification(null);
    setFieldFeedback(null);
    setActiveImageMode('original');

    // Auto-scroll on mobile
    if (window.innerWidth < 1024) {
      setTimeout(() => {
        const el = document.getElementById('diagnosticResultsSection');
        if (el) el.scrollIntoView({ behavior: 'smooth' });
      }, 100);
    }

    const activeApiBase = await resolvePredictionBaseUrl();
    if (activeRequestIdRef.current !== requestId) return;

    console.info('[FloraScan Analyze] Starting request', {
      requestId,
      uploadSeq: uploadSeqRef.current,
      filename: targetFile.name || 'leaf.jpg',
      mimeType: targetFile.type || 'image/jpeg',
      sizeBytes: targetFile.size,
      endpoint: `${activeApiBase}/predict`,
      selectedCrop
    });

    // Prepare multipart form data with primary image, optional camera burst frames, and request_id
    const formData = new FormData();
    formData.append('file', targetFile, targetFile.name || 'leaf.jpg');
    if (activeBurst.length > 0) {
      formData.append('capture_mode', 'live_camera');
      activeBurst.forEach((bf, idx) => {
        if (bf instanceof Blob) {
          formData.append('frames', bf, bf.name || `camera-burst-${idx}.jpg`);
        }
      });
    } else {
      formData.append('capture_mode', 'upload');
    }
    extraViews.forEach((ev) => {
      if (ev.file) {
        formData.append('extra_files', ev.file, ev.file.name || `${ev.organ}.jpg`);
        formData.append('extra_organs', ev.organ);
      }
    });
    formData.append('request_id', requestId);
    if (leafIdOverride != null) {
      formData.append('selected_leaf_id', String(leafIdOverride));
    }
    if (selectedCrop && selectedCrop !== 'All') {
      formData.append('crop', selectedCrop);
    }

    const controller = new AbortController();
    analyzeAbortRef.current = controller;
    const timeoutId = setTimeout(() => controller.abort(), PREDICTION_TIMEOUT_MS);

    let lastHttpStatus = null;
    try {
      console.time('FloraScan: Backend API /predict');
      const retryDelaysMs = [3000, 6000, 10000];
      let res;
      for (let attempt = 0; attempt <= retryDelaysMs.length; attempt++) {
        try {
          res = await fetch(`${activeApiBase}/predict`, {
            method: 'POST',
            body: formData,
            signal: controller.signal
          });
          if (![502, 503, 504].includes(res.status) || attempt === retryDelaysMs.length || controller.signal.aborted) {
            break;
          }
        } catch (netErr) {
          if (controller.signal.aborted || activeRequestIdRef.current !== requestId || !(netErr instanceof TypeError) || attempt === retryDelaysMs.length) {
            throw netErr;
          }
        }
        await new Promise((r) => setTimeout(r, retryDelaysMs[attempt]));
        if (activeRequestIdRef.current !== requestId || controller.signal.aborted) return;
      }
      clearTimeout(timeoutId);
      console.timeEnd('FloraScan: Backend API /predict');
      lastHttpStatus = res.status;

      if (controller.signal.aborted || activeRequestIdRef.current !== requestId) {
        console.info(`[FloraScan Analyze] Discarded stale response for requestId=${requestId}`);
        return;
      }

      if (res.ok) {
        const data = await res.json();
        if (controller.signal.aborted || activeRequestIdRef.current !== requestId) {
          console.info(`[FloraScan Analyze] Discarded stale JSON response for requestId=${requestId}`);
          return;
        }
        if (!data || typeof data !== 'object' || data.status === 'error' || (!data.disease && !data.prediction)) {
          throw new Error(data?.error || 'Prediction failed. Incomplete diagnostic payload from server.');
        }

        const tTotal = (performance.now() - tStart).toFixed(1);
        console.timeEnd('FloraScan: End-to-End Analysis Pipeline');
        console.info('[FloraScan Analyze Result]', {
          requestId,
          backendRequestId: data.request_id,
          imageSha256: data.debug_trace?.image_sha256,
          changedFromPrev: data.debug_trace?.changed_from_previous,
          plant: data.crop,
          disease: data.disease,
          confidence: data.confidence,
          visionStatus: data.vision_status,
          status: data.status
        });
        if (data.vision_status && data.vision_status !== 'gemini_ok') {
          console.warn(`[FloraScan Vision Notice] status=${data.vision_status}; closed-set 17-class CNN fallback was used.`);
        }

        if (data.status === 'insufficient_quality') {
          showToast(t('toastQualityInsufficient'));
        } else if (data.status === 'non_plant' || data.status === 'unrecognized_species' || data.is_leaf === false && data.visual_analysis?.plant_detected === 'no') {
          showToast('No identifiable plant detected');
        } else if (data.status === 'leaf_required' || data.status === 'identification_only') {
          showToast('Plant identified — upload a leaf close-up for disease diagnosis');
        } else if (data.status === 'uncertain' || data.status === 'unsupported_species') {
          showToast(data.status === 'unsupported_species' ? 'Plant identified — disease diagnosis unavailable' : t('toastLowConfidence'));
        } else {
          showToast(t('toastDiagnosisComplete', { ms: tTotal }));
        }

        setDiagnosisData(data);
        if (isDiagnosticReportEligible(data)) {
          persistScan(data);
        }
        setIsLoading(false);
        if (window.innerWidth < 1024) {
          const el = document.getElementById('diagnosticResultsSection');
          if (el) el.scrollIntoView({ behavior: 'smooth' });
        }
        return;
      } else {
        const errJson = await res.json().catch(() => ({}));
        throw new Error(errJson.error || `Server responded with status ${res.status}`);
      }
    } catch (err) {
      clearTimeout(timeoutId);
      if (err.name === 'AbortError' && activeRequestIdRef.current !== requestId) {
        console.info(`[FloraScan Analyze] Request aborted due to newer upload (${requestId})`);
        return;
      }
      console.warn("FloraScan API request failed:", err);
      // Do not stack a second wait on the same host if /predict timed out or failed network fetch.
      const skipSameHostFallback =
        err.name === 'AbortError' ||
        err instanceof TypeError ||
        /failed to fetch|network|timeout/i.test(err.message || '');

      // Fast fallback to /api/vision only when /predict returned a fast HTTP error response
      try {
        if (skipSameHostFallback) throw new Error('skipped: same host timed out or unreachable');
        console.time('FloraScan: Gemini Vision Fallback Query');
        const compressed = await compressImageForAnalysis(targetFile, 640, 0.78);
        const base64Data = await fileToBase64(compressed);
        const geminiResult = await diagnoseWithGeminiVision({
          imageBase64: base64Data,
          imageMimeType: targetFile.type || 'image/jpeg',
          selectedCrop,
          language
        });
        console.timeEnd('FloraScan: Gemini Vision Fallback Query');

        if (activeRequestIdRef.current !== requestId) {
          console.info(`[FloraScan Analyze] Discarded stale Gemini fallback result (${requestId})`);
          return;
        }

        if (geminiResult) {
          const tTotal = (performance.now() - tStart).toFixed(1);
          console.timeEnd('FloraScan: End-to-End Analysis Pipeline');
          setDiagnosisData(geminiResult);
          persistScan(geminiResult);
          setIsLoading(false);
          showToast(t('toastGeminiDiagnosed', { crop: geminiResult.crop, disease: geminiResult.disease, ms: tTotal }));
          if (window.innerWidth < 1024) {
            const el = document.getElementById('diagnosticResultsSection');
            if (el) el.scrollIntoView({ behavior: 'smooth' });
          }
          return;
        }
      } catch (geminiErr) {
        console.warn("Direct Gemini Vision fallback also unavailable:", geminiErr);
      }

      if (activeRequestIdRef.current !== requestId) return;

      // Never fall back silently to "Awaiting Leaf Specimen" — show an actionable error message.
      console.timeEnd('FloraScan: End-to-End Analysis Pipeline');
      setIsLoading(false);
      const rawMsg = err.message || '';
      let friendlyError;
      if (lastHttpStatus === 503 || /initializing|not ready/i.test(rawMsg)) {
        friendlyError = 'The AI model is still initializing. Please try again.';
      } else if (lastHttpStatus === 400 || /invalid image|could not decode|empty/i.test(rawMsg)) {
        friendlyError = 'The uploaded image could not be processed. Please upload a valid JPG, PNG, or WebP leaf photo.';
      } else if (skipSameHostFallback || err.name === 'AbortError' || /failed to fetch|network/i.test(rawMsg)) {
        friendlyError = `Unable to connect to the prediction server (${activeApiBase}). Please retry in a few seconds if the cloud server is waking up.`;
      } else {
        friendlyError = `Prediction failed. Please try another image. (${rawMsg || `HTTP ${lastHttpStatus || 'error'}`})`;
      }
      setAnalysisError(friendlyError);
      showToast('⚠️ Prediction failed');
      if (window.innerWidth < 1024) {
        const el = document.getElementById('diagnosticResultsSection');
        if (el) el.scrollIntoView({ behavior: 'smooth' });
      }
    }
  };

  // Hybrid Verification Layer: Query Gemini 2.5 Flash Multimodal Vision
  const handleRunGeminiVerification = async () => {
    if (!selectedFile || !diagnosisData) return;
    setIsVerifyingWithGemini(true);
    try {
      const compressed = await compressImageForAnalysis(selectedFile, 800, 0.82);
      const base64Data = await fileToBase64(compressed);
      const result = await verifyDiagnosisWithGemini({
        imageBase64: base64Data,
        imageMimeType: 'image/jpeg',
        diagnosisData,
        selectedCrop,
        language
      });
      if (!result || !result.success) {
        showToast(result?.message || t('toastGeminiUnavailable'));
        return;
      }
      setGeminiVerification(result);
      if (result.agrees) {
        showToast(t('toastGeminiConfirmed'));
      } else {
        showToast(t('toastGeminiMismatch'));
      }
    } catch (err) {
      console.error('Gemini verification failed:', err);
      showToast(t('toastGeminiUnavailable'));
    } finally {
      setIsVerifyingWithGemini(false);
    }
  };

  // Apply Gemini Corrected Diagnosis when botanical mismatch is detected
  const handleApplyGeminiCorrection = () => {
    if (!geminiVerification || !diagnosisData) return;
    const corrected = {
      ...diagnosisData,
      disease: geminiVerification.verified_disease || diagnosisData.disease,
      crop: geminiVerification.verified_species || diagnosisData.crop,
      scientific_name: geminiVerification.verified_species || diagnosisData.scientific_name,
      confidence: geminiVerification.confidence || diagnosisData.confidence,
      status: 'confirmed',
      status_display: 'Gemini Verified Diagnosis',
      chemical_overview: geminiVerification.recommended_action || diagnosisData.chemical_overview
    };
    setDiagnosisData(corrected);
    persistScan(corrected);
    showToast(t('toastAppliedCorrection', { crop: corrected.crop, disease: corrected.disease }));
  };

  // User Field Feedback: Report Incorrect / Different Plant
  const handleReportDifferentPlant = () => {
    setFieldFeedback('reported');
    showToast(t('toastLaunchingKrishiSakha'));
    window.dispatchEvent(new CustomEvent('open-krishi-sakha', {
      detail: {
        image: previewUrl,
        prompt: `I inspected this leaf in the field, and the automated diagnosis (${diagnosisData?.disease || 'detected condition'} on ${diagnosisData?.crop || selectedCrop || 'plant'}) seems incorrect or from a different plant. Can you visually inspect this photo, identify the true plant species and disease symptoms, and suggest the proper care?`
      }
    }));
  };

  // Human-in-the-Loop Clarification Handler (Requirement 6)
  const handleClarification = async (answerValue) => {
    setIsLoading(true);
    setSelectedCrop(answerValue);
    
    // Auto-scroll on mobile
    if (window.innerWidth < 1024) {
      setTimeout(() => {
        const el = document.getElementById('diagnosticResultsSection');
        if (el) el.scrollIntoView({ behavior: 'smooth' });
      }, 100);
    }

    if (selectedFile) {
      const formData = new FormData();
      formData.append('file', selectedFile, 'leaf.jpg');
      formData.append('clarification_answer', answerValue);
      formData.append('crop', answerValue);

      try {
        const activeApiBase = await resolvePredictionBaseUrl();
        const controller = new AbortController();
        const timeoutId = setTimeout(() => controller.abort(), PREDICTION_TIMEOUT_MS);

        const res = await fetch(`${activeApiBase}/predict`, {
          method: 'POST',
          body: formData,
          signal: controller.signal
        });
        clearTimeout(timeoutId);
        if (res.ok) {
          const data = await res.json();
          setDiagnosisData(data);
          persistScan(data);
          setIsLoading(false);
          showToast(t('toastBiologicalGating', { host: answerValue }));
          return;
        }
      } catch (err) {
        console.warn("Backend clarification request failed:", err);
      }
    }

    setIsLoading(false);
    showToast('⚠️ Backend server unreachable for species clarification');
  };

  // Generate & Download PDF Diagnostic Report
  const handleDownloadPdf = async () => {
    if (!diagnosisData) return;
    setIsGeneratingPdf(true);
    try {
      const filename = await generatePdfReport(diagnosisData, previewUrl, {
        scanId: diagnosisData.report_id || diagnosisData.id || `FS-${Date.now().toString().slice(-6)}`,
        timestamp: new Date().toLocaleString(),
        calculatorResult,
        nearbyCenters,
      });
      showToast(t('toastPdfExported', { filename }));
    } catch (err) {
      console.error('PDF export failed:', err);
      showToast(t('pdfError') || 'Failed to generate PDF prescription.');
    } finally {
      setIsGeneratingPdf(false);
    }
  };

  // Load a historic scan into the studio
  const handleSelectPastScan = (scan) => {
    if (scan.diagnosis && typeof scan.diagnosis === 'object') {
      setDiagnosisData(scan.diagnosis);
    } else {
      const key = scan.diseaseName ? scan.diseaseName.replace(/\s+/g, '_') : '';
      const fallbackDb = SAMPLE_DATABASE[key] || {};
      setDiagnosisData({
        ...fallbackDb,
        disease: scan.diseaseName || scan.disease || 'Unknown Pathology',
        scientific_name: scan.scientificName || fallbackDb.scientific_name || 'N/A',
        confidence: scan.confidence ?? fallbackDb.confidence ?? 0,
        affected_area_pct: scan.lesionArea ?? fallbackDb.affected_area_pct ?? 0,
        severity: scan.severity || fallbackDb.severity || 'Moderate',
        status: scan.status || fallbackDb.status || 'Infected',
        chemical_overview: scan.chemicalOverview || fallbackDb.chemical_overview || '',
        tank_mix: scan.tankMix || fallbackDb.tank_mix || '',
        crop: scan.crop || fallbackDb.crop || 'Plant'
      });
    }
    if (scan.thumbnail) {
      setPreviewUrl(scan.thumbnail);
    }
    showToast(t('toastLoadedHistory', { disease: scan.diseaseName || scan.disease }));
    setTimeout(() => {
      document.getElementById('diagnosticResultsSection')?.scrollIntoView({ behavior: 'smooth' });
    }, 100);
  };

  const handleCopySummary = () => {
    if (!diagnosisData) return;
    const d = diagnosisData;
    const plantName = d.crop || d.plant?.name || 'Uncertain Plant';
    const plantSci = d.plant?.scientific_name && !['Unconfirmed', 'N/A'].includes(d.plant.scientific_name)
      ? d.plant.scientific_name
      : null;
    const diagPerformed = d.diagnosis_performed !== false && d.status !== 'unsupported_species' && d.status !== 'uncertain';
    const confStr = d.confidence != null
      ? `${d.confidence}%`
      : (d.botanical_host?.confidence_percent != null ? `${d.botanical_host.confidence_percent}% (Species ID)` : 'N/A (Diagnosis Unconfirmed)');
    const areaStr = d.affected_area_pct != null ? `${d.affected_area_pct}%` : 'N/A';

    if (!diagPerformed || ['uncertain','invalid_image'].includes(d.identification_status) ||
        ['uncertain','unconfirmed','unsupported'].includes(d.disease_status) || !d.disease || d.manualPlantName) {
      const name = d.manualPlantName?.trim() ? d.manualPlantName.trim() + ' (entered by user)' : plantName;
      const lines = ['FLORASCAN AI LEAF OBSERVATION', 'Plant: ' + name + (plantSci ? ` (${plantSci})` : ''),
        'Diagnosis: Unconfirmed (Pathogen Classification Unavailable)'];
      const obsText = d.visual_analysis?.visible_characteristics || d.description;
      if (obsText && !diagPerformed) lines.push('Visual Observation: ' + obsText);
      lines.push('Estimated visible damage: ' + areaStr);
      if (d.unsupported && d.capabilities?.disease_identification === false && plantName !== 'Uncertain Plant') {
        lines.push(`Scope Note: Offline disease model has species-only coverage for ${plantName} (no disease-labelled training images yet).`);
      } else if (/^mango$/i.test(d.manualPlantName?.trim() || plantName)) {
        lines.push('Scope Note: The local model has no disease-labelled Mango training images.');
      }
      lines.push('Next Step: Photograph both sides of the leaf and branch, and consult an agronomist before applying pesticides.');
      return navigator.clipboard.writeText(lines.join('\n')).then(() => showToast(t('toastCopiedToClipboard')))
        .catch(() => showToast('Could not copy the scan summary.'));
    }

    let text = `FLORASCAN AI AGRONOMIC PRESCRIPTION\n`;
    text += `Plant: ${plantName}${plantSci ? ` (${plantSci})` : ''}\n`;
    text += `Diagnosis: ${d.disease}${d.scientific_name && d.scientific_name !== 'Unconfirmed' ? ` (${d.scientific_name})` : ''}\n`;
    text += `Confidence: ${confStr} | Lesion Area: ${areaStr}\n`;
    text += `Chemical Strategy: ${d.chemical_overview || 'Consult a local agronomist before chemical spraying.'}\n\n`;
    if (d.chemical_treatments_allowed && Array.isArray(d.active_ingredients)) {
      d.active_ingredients.forEach((c) => {
        text += `- ${c.name} [${c.type} / ${c.frac_group}]: Dilution: ${c.dosage_knapsack} | Broadcast: ${c.dosage_broadcast} | PHI: ${c.phi} | REI: ${c.rei}\n`;
      });
    }
    text += `\nTank Mix: ${d.tank_mix || 'N/A'}\n`;
    navigator.clipboard.writeText(text);
    showToast(t('toastCopiedToClipboard'));
  };

  return (
    <div className="min-h-screen flex flex-col bg-[#f8fafc] dark:bg-slate-950 text-slate-900 dark:text-slate-100 selection:bg-emerald-500 selection:text-slate-950 transition-colors duration-300 relative">
      
      {/* Modern Agriculture & AI Scanner Entrance Animation */}
      <HeroAnimation />

      {/* Sticky Top Horizontal Navigation Bar */}
      <Navbar
        language={language}
        onLanguageChange={handleLanguageChange}
        onOpenAbout={handleOpenAbout}
        onOpenTeam={() => setIsTeamOpen(true)}
        onOpenGuide={() => setIsGuideOpen(true)}
        onOpenHistory={() => setIsHistoryOpen(true)}
        onOpenAuth={() => setIsAuthOpen(true)}
        onOpenDashboard={() => setIsDashboardOpen(true)}
        currentView={currentView}
        onGoHome={handleBackToHome}
        onOpenStudio={handleOpenStudio}
      />

      {/* Main Content Area */}
      {currentView === 'about' ? (
        <AboutPage
          onBackToHome={handleBackToHome}
          onOpenGuide={() => setIsGuideOpen(true)}
          onOpenAssistant={() => {
            const fab = document.querySelector('[aria-label="Open Krishi Sakha AI Assistant"]');
            if (fab) fab.click();
          }}
        />
      ) : currentView === 'studio' ? (
        <div className="flex-1 max-w-[1260px] w-full mx-auto px-4 sm:px-6 md:px-8 lg:px-12 xl:px-14 pt-4 sm:pt-6 pb-16 sm:pb-20 lg:pb-24">
          {/* Main Grid: Input Specimen & Pathology Output */}
          <main id="diagnosticStudio" className="grid grid-cols-1 md:grid-cols-8 lg:grid-cols-12 gap-5 lg:gap-6 items-start">
          
          {/* Left Column: Specimen Input Card */}
          <section id="inputSpecimenSection" className="scroll-mt-6 md:col-span-8 lg:col-span-5 bg-white dark:bg-[#071f14] border border-emerald-900/10 dark:border-emerald-800/30 rounded-3xl p-6 sm:p-7 shadow-sm dark:shadow-xl space-y-6 transition-all duration-300">
            <div className="border-b border-slate-200 dark:border-slate-800 pb-3">
              <h2 className="text-lg font-bold text-slate-900 dark:text-white flex items-center gap-2">
                <span>🍃</span> {appT.inputTitle}
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">{appT.inputSubtitle}</p>
            </div>

            {/* Specimen Input Tabs - Ergonomic 44px Touch Targets */}
            <div className="grid grid-cols-3 gap-2 p-1.5 bg-slate-100 dark:bg-slate-850 rounded-xl border border-slate-200 dark:border-slate-750">
              <button
                type="button"
                onClick={() => setActiveTab('upload')}
                className={`min-h-[44px] flex items-center justify-center gap-1.5 py-2.5 px-3 rounded-lg text-xs font-bold transition-all active:scale-95 cursor-pointer ${
                  activeTab === 'upload' ? 'bg-emerald-600 text-white shadow-sm' : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
                }`}
              >
                <Upload className="w-4 h-4" />
                <span>{appT.tabUpload}</span>
              </button>
              <button
                type="button"
                onClick={() => setActiveTab('camera')}
                className={`min-h-[44px] flex items-center justify-center gap-1.5 py-2.5 px-3 rounded-lg text-xs font-bold transition-all active:scale-95 cursor-pointer ${
                  activeTab === 'camera' ? 'bg-emerald-600 text-white shadow-sm' : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
                }`}
              >
                <Camera className="w-4 h-4" />
                <span>{appT.tabCamera}</span>
              </button>
              <button
                type="button"
                onClick={() => setActiveTab('presets')}
                className={`min-h-[44px] flex items-center justify-center gap-1.5 py-2.5 px-3 rounded-lg text-xs font-bold transition-all active:scale-95 cursor-pointer ${
                  activeTab === 'presets' ? 'bg-emerald-600 text-white shadow-sm' : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
                }`}
              >
                <Layers className="w-4 h-4" />
                <span>{appT.tabPresets}</span>
              </button>
            </div>

            {/* Upload Pane - Native File Upload with tea plantation background */}
            {activeTab === 'upload' && (
              <div 
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault();
                  if (e.dataTransfer.files?.[0]) {
                    handleFile(e.dataTransfer.files[0]);
                  }
                }}
                className="relative overflow-hidden flex flex-col items-center justify-center p-6 sm:p-8 border-2 border-dashed border-emerald-500/50 dark:border-emerald-500/40 hover:border-emerald-500 rounded-2xl text-center group transition-all shadow-sm"
              >
                {/* Plantation Background Layer with Ambient Backdrop Tint */}
                <div 
                  className="absolute inset-0 bg-cover bg-center transition-transform duration-700 group-hover:scale-105"
                  style={{ backgroundImage: `url('/images/plantation-bg.jpg')` }}
                />
                <div className="absolute inset-0 bg-slate-900/75 dark:bg-slate-950/80 backdrop-blur-[2px] transition-colors group-hover:bg-slate-900/70" />

                <div className="relative z-10 flex flex-col items-center">
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept="image/*,image/jpeg,image/png,image/webp,image/jpg"
                    className="sr-only"
                    id="leafFileInput"
                    onClick={(e) => { e.target.value = null; }}
                    onChange={(e) => {
                      if (e.target.files?.[0]) {
                        handleFile(e.target.files[0]);
                      }
                      e.target.value = '';
                    }}
                  />
                  <div className="w-14 h-14 rounded-2xl bg-emerald-500/20 border border-emerald-400/40 flex items-center justify-center text-3xl mb-3 shadow-lg shadow-emerald-950/40 backdrop-blur-md group-hover:scale-110 transition-transform">
                    🌿
                  </div>
                  <span className="text-base font-bold text-white drop-shadow-md">{appT.dropTitle}</span>
                  <span className="text-xs text-emerald-200/90 mt-1 drop-shadow-sm">{appT.dropSubtitle}</span>

                  <label
                    htmlFor="leafFileInput"
                    className="mt-4 min-h-[44px] px-6 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white font-bold text-xs sm:text-sm shadow-lg shadow-emerald-600/40 active:scale-95 transition-all inline-flex items-center gap-2 cursor-pointer border border-emerald-400/30 select-none"
                  >
                    <Upload className="w-4 h-4" />
                    <span>{appT.browseBtn}</span>
                  </label>
                </div>
              </div>
            )}

            {/* Camera Pane - Live Guidance, Error Recovery & Retake Flow */}
            {activeTab === 'camera' && (
              <div className="space-y-3">
                {capturedShot ? (
                  <>
                    <div className="relative aspect-[3/4] sm:aspect-video rounded-2xl bg-black overflow-hidden border-2 border-emerald-500/70 flex items-center justify-center max-h-[60vh] sm:max-h-none shadow-inner">
                      <img src={capturedShot.url} alt="Captured plant specimen preview" className="w-full h-full object-contain" />
                      <div className="absolute top-3 left-3 flex flex-wrap gap-1.5">
                        <span className="text-[10px] font-bold px-2.5 py-1 rounded-full bg-slate-900/85 text-emerald-300 border border-emerald-500/40 backdrop-blur-md">
                          {isLoading
                            ? (loadingElapsed < 2
                                ? t('cameraStageSpecies', 'Identifying plant species...')
                                : loadingElapsed < 5
                                  ? t('cameraStageDisease', 'Analyzing foliar disease...')
                                  : t('cameraStageSeverity', 'Calculating lesion severity...'))
                            : (diagnosisData
                                ? t('cameraStageComplete', 'Analysis completed')
                                : `${capturedShot.frameCount || 1} crisp frame${(capturedShot.frameCount || 1) > 1 ? 's' : ''} locked`)}
                        </span>
                        {capturedShot.metrics?.resolution && (
                          <span className="text-[10px] font-mono px-2 py-1 rounded-full bg-black/70 text-slate-200 border border-white/15">
                            {capturedShot.metrics.resolution}
                          </span>
                        )}
                      </div>
                      <span className={`absolute bottom-3 left-3 right-3 text-center text-[11px] font-bold px-3 py-1.5 rounded-lg backdrop-blur-md ${
                        capturedShot.metrics?.ready
                          ? 'bg-emerald-950/85 text-emerald-300 border border-emerald-500/40'
                          : 'bg-amber-950/90 text-amber-200 border border-amber-500/40'
                      }`}>
                        {capturedShot.metrics?.ready
                          ? `Best sharp frame selected (${capturedShot.frameCount || 1} captured${capturedShot.rejectedCount ? `, ${capturedShot.rejectedCount} blurry skipped` : ''}).`
                          : `Quality hint: ${capturedShot.metrics?.hint}`}
                      </span>
                    </div>
                    <div className="grid grid-cols-2 gap-2.5">
                      <button
                        type="button"
                        onClick={handleRetakeSnapshot}
                        disabled={isLoading}
                        className="min-h-[48px] py-2.5 rounded-xl bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700 disabled:opacity-50 text-slate-800 dark:text-slate-100 font-bold text-sm flex items-center justify-center gap-2 border border-slate-300 dark:border-slate-600 cursor-pointer"
                      >
                        <RotateCcw className="w-4 h-4" />
                        <span>{t('cameraRescanBtn', 'Rescan Leaf')}</span>
                      </button>
                      <button
                        type="button"
                        onClick={handleSubmitCapturedShot}
                        disabled={isLoading}
                        className="min-h-[48px] py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white font-extrabold text-sm flex items-center justify-center gap-2 shadow-lg shadow-emerald-600/30 cursor-pointer"
                      >
                        <Play className="w-4 h-4 fill-current" />
                        <span>{isLoading ? appT.analyzing : 'Re-Analyze Burst'}</span>
                      </button>
                    </div>
                  </>
                ) : (
                  <>
                    <div className="relative aspect-[3/4] sm:aspect-video rounded-2xl bg-black overflow-hidden border border-slate-300 dark:border-slate-700 flex items-center justify-center max-h-[60vh] sm:max-h-none shadow-inner">
                      <video
                        ref={videoRef}
                        autoPlay
                        playsInline
                        muted
                        className="w-full h-full object-cover"
                      />

                      {/* Real-time Leaf Bounding Box Visualizer */}
                      {isCameraActive && cameraQuality.leafBox && (
                        <div
                          className={`absolute pointer-events-none rounded-lg border-2 transition-all duration-200 ${
                            cameraQuality.ready
                              ? 'border-emerald-400 shadow-[0_0_16px_rgba(52,211,153,0.45)]'
                              : 'border-amber-400 shadow-[0_0_12px_rgba(251,191,36,0.35)]'
                          }`}
                          style={{
                            left: `${(cameraQuality.leafBox.x * 100).toFixed(1)}%`,
                            top: `${(cameraQuality.leafBox.y * 100).toFixed(1)}%`,
                            width: `${(cameraQuality.leafBox.w * 100).toFixed(1)}%`,
                            height: `${(cameraQuality.leafBox.h * 100).toFixed(1)}%`,
                          }}
                        >
                          <span className={`absolute -top-5 left-0 text-[10px] font-bold px-1.5 py-0.5 rounded ${
                            cameraQuality.ready ? 'bg-emerald-500 text-slate-950' : 'bg-amber-400 text-slate-950'
                          }`}>
                            {t('cameraStageLeafFound', 'Leaf detected')} · {cameraQuality.coveragePct}%
                          </span>
                        </div>
                      )}

                      {/* Camera Reticle Target Overlay & Genuine Stage Guidance */}
                      <div className="absolute inset-0 pointer-events-none border-2 border-dashed border-emerald-400/50 m-4 sm:m-6 rounded-xl flex flex-col items-center justify-between py-2.5 px-2">
                        <div className="flex items-center gap-1.5 flex-wrap justify-center">
                          <span className="text-[10px] font-mono uppercase tracking-widest text-emerald-400/95 bg-black/65 px-2 py-0.5 rounded backdrop-blur-xs">
                            {isBurstCapturing
                              ? (burstProgress?.stage || t('cameraStageQuality', 'Checking image quality...'))
                              : (isCameraActive ? t(cameraQuality.stage || 'cameraStageSearch', appT.cameraReticle) : t('cameraStageInit', 'Initializing camera...'))}
                          </span>
                          {cameraQuality.resolution && (
                            <span className="text-[9px] font-mono text-slate-200 bg-black/65 px-1.5 py-0.5 rounded">
                              {cameraQuality.resolution}
                            </span>
                          )}
                        </div>
                        {isCameraActive && (
                          <div className="flex flex-col items-center gap-1.5">
                            {isBurstCapturing && burstProgress && (
                              <span className="text-[11px] font-bold px-3 py-1 rounded-full bg-emerald-600/90 text-white border border-emerald-300/60 shadow">
                                Smart Burst: {burstProgress.captured}/{burstProgress.total} verified frames
                              </span>
                            )}
                            <span className={`text-[11px] font-bold px-3 py-1 rounded-full backdrop-blur-md shadow ${
                              cameraQuality.ready
                                ? 'bg-emerald-950/85 text-emerald-300 border border-emerald-500/40'
                                : 'bg-amber-950/90 text-amber-200 border border-amber-500/40'
                            }`}>
                              {cameraQuality.hint}
                            </span>
                          </div>
                        )}
                      </div>

                      {/* Camera Flip Button (Front / Rear Toggle) */}
                      <button
                        type="button"
                        onClick={toggleCameraFacing}
                        disabled={isBurstCapturing}
                        className="absolute top-3 right-3 min-w-[44px] min-h-[44px] p-2.5 rounded-full bg-slate-900/80 hover:bg-slate-900 disabled:opacity-50 text-white border border-white/20 shadow-xl backdrop-blur-md active:scale-95 transition-transform flex items-center justify-center gap-1.5 cursor-pointer z-10"
                        title={t('cameraFlip')}
                        aria-label={t('cameraFlip')}
                      >
                        <RotateCcw className="w-4 h-4 text-emerald-400" />
                        <span className="text-[11px] font-bold text-emerald-300 pr-1">
                          {cameraFacingMode === 'environment' ? t('cameraRear') : t('cameraFront')}
                        </span>
                      </button>
                    </div>

                    {cameraError && (
                      <div className="p-3 rounded-xl bg-rose-50 dark:bg-rose-950/40 border border-rose-300 dark:border-rose-700 text-xs text-rose-800 dark:text-rose-200 space-y-2">
                        <p className="font-semibold">{cameraError}</p>
                        <div className="flex gap-2">
                          <button
                            type="button"
                            onClick={() => startCamera(cameraFacingMode)}
                            className="px-3 py-1.5 rounded-lg bg-rose-600 text-white font-bold cursor-pointer"
                          >
                            Retry Camera
                          </button>
                          <button
                            type="button"
                            onClick={() => setActiveTab('upload')}
                            className="px-3 py-1.5 rounded-lg bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-200 font-bold cursor-pointer"
                          >
                            Use Upload Instead
                          </button>
                        </div>
                      </div>
                    )}

                    {/* Primary Multi-Frame Smart Burst Scan Button */}
                    <button
                      type="button"
                      disabled={!isCameraActive || isBurstCapturing || isLoading}
                      onClick={captureSnapshot}
                      className="w-full min-h-[48px] py-3 rounded-xl bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white font-extrabold text-sm sm:text-base flex items-center justify-center gap-2 shadow-lg shadow-emerald-600/30 active:scale-95 transition-all cursor-pointer"
                    >
                      <Camera className="w-5 h-5" />
                      <span>{isBurstCapturing ? t('cameraStageQuality', 'Checking image quality...') : t('cameraScanBurstBtn', appT.snapBtn)}</span>
                    </button>
                  </>
                )}
              </div>
            )}

            {/* Presets Pane */}
            {activeTab === 'presets' && (
              <div className="space-y-2">
                <p className="text-xs text-slate-500 dark:text-slate-400 font-medium">{appT.presetsTitle}</p>
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                  {[
                    { key: 'Early_Blight', label: appT.presetEarlyBlight, sub: appT.presetEarlyBlightSub, icon: '🎯' },
                    { key: 'Rose_Black_Spot', label: appT.presetRoseBlackSpot, sub: appT.presetRoseBlackSpotSub, icon: '🌹' },
                    { key: 'Late_Blight', label: appT.presetLateBlight, sub: appT.presetLateBlightSub, icon: '🥀' },
                    { key: 'Bacterial_Spot', label: appT.presetBacterialSpot, sub: appT.presetBacterialSpotSub, icon: '🍂' },
                    { key: 'Healthy', label: appT.presetHealthy, sub: appT.presetHealthySub, icon: '🌿' }
                  ].map((item) => (
                    <button
                      key={item.key}
                      type="button"
                      onClick={() => handlePresetSelect(item.key)}
                      className="min-h-[48px] p-2.5 rounded-xl bg-slate-50 hover:bg-slate-100 dark:bg-slate-800/60 dark:hover:bg-slate-800 border border-slate-200 dark:border-slate-700 hover:border-emerald-500/50 text-left transition-all active:scale-95 group cursor-pointer"
                    >
                      <span className="text-xl block mb-1">{item.icon}</span>
                      <strong className="text-xs font-bold text-slate-900 dark:text-white block group-hover:text-emerald-600 dark:group-hover:text-emerald-400">{item.label}</strong>
                      <span className="text-[10px] text-slate-500 dark:text-slate-400 block">{item.sub}</span>
                    </button>
                  ))}
                </div>
              </div>
            )}

            {/* Specimen Preview Area with Optional AI Vision Mask Overlay Toggle */}
            {previewUrl && (
              <div className="space-y-2 p-3 bg-slate-50 dark:bg-slate-850 rounded-xl border border-slate-200 dark:border-slate-700">
                <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400 flex-wrap gap-1.5">
                  <span className="font-bold text-slate-700 dark:text-slate-300">{t('specimenVisual')}</span>
                  <div className="flex items-center gap-1 flex-wrap">
                    {(diagnosisData?.contour_overlay || diagnosisData?.images?.detection_overlay || diagnosisData?.images?.isolated_leaf_png) && (
                      <div className="inline-flex rounded-lg border border-slate-200 dark:border-slate-700 p-0.5 bg-slate-200/60 dark:bg-slate-800 flex-wrap">
                        <button
                          type="button"
                          onClick={() => setActiveImageMode('original')}
                          className={`px-2 py-0.5 rounded text-[10px] font-bold transition-all cursor-pointer ${
                            activeImageMode === 'original'
                              ? 'bg-white dark:bg-slate-900 text-emerald-600 dark:text-emerald-400 shadow-xs'
                              : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
                          }`}
                        >
                          {t('photoBtn')}
                        </button>
                        {diagnosisData?.images?.detection_overlay && (
                          <button
                            type="button"
                            onClick={() => setActiveImageMode('detection')}
                            className={`px-2 py-0.5 rounded text-[10px] font-bold transition-all cursor-pointer ${
                              activeImageMode === 'detection'
                                ? 'bg-amber-500 text-slate-950 shadow-xs'
                                : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
                            }`}
                          >
                            Leaf Box
                          </button>
                        )}
                        {diagnosisData?.images?.isolated_leaf_png && (
                          <button
                            type="button"
                            onClick={() => setActiveImageMode('isolated')}
                            className={`px-2 py-0.5 rounded text-[10px] font-bold transition-all cursor-pointer ${
                              activeImageMode === 'isolated'
                                ? 'bg-sky-600 text-white shadow-xs'
                                : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
                            }`}
                          >
                            BG Removed
                          </button>
                        )}
                        {diagnosisData?.contour_overlay && (
                          <button
                            type="button"
                            onClick={() => setActiveImageMode('overlay')}
                            className={`px-2 py-0.5 rounded text-[10px] font-bold transition-all flex items-center gap-1 cursor-pointer ${
                              activeImageMode === 'overlay'
                                ? 'bg-emerald-600 text-white shadow-xs'
                                : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
                            }`}
                          >
                            <span>{t('visionMaskBtn')}</span>
                            <span className="w-1.5 h-1.5 rounded-full bg-emerald-300 animate-pulse" />
                          </button>
                        )}
                      </div>
                    )}
                    <button
                      type="button"
                      onClick={handleClearScan}
                      className="min-h-[30px] px-2 flex items-center text-rose-500 dark:text-rose-400 hover:underline active:scale-95 font-semibold cursor-pointer text-xs"
                    >
                      {appT.clearBtn}
                    </button>
                  </div>
                </div>

                {/* Multi-Leaf Selection Bar (Part 7) */}
                {diagnosisData?.leaf_count > 1 && Array.isArray(diagnosisData.leaf_candidates) && (
                  <div className="p-2 rounded-lg bg-amber-50 dark:bg-amber-950/40 border border-amber-300 dark:border-amber-700/60 text-[11px] flex items-center justify-between flex-wrap gap-1.5">
                    <span className="font-bold text-amber-900 dark:text-amber-200">
                      {diagnosisData.leaf_count} leaves detected — select leaf:
                    </span>
                    <div className="flex gap-1 flex-wrap">
                      {diagnosisData.leaf_candidates.map((cand) => (
                        <button
                          key={cand.leaf_id}
                          type="button"
                          onClick={() => handleAnalyze(null, cand.leaf_id)}
                          className={`px-2 py-0.5 rounded font-bold cursor-pointer border ${
                            cand.selected || diagnosisData.selected_leaf_id === cand.leaf_id
                              ? 'bg-emerald-600 text-white border-emerald-500'
                              : 'bg-white dark:bg-slate-900 text-slate-700 dark:text-slate-300 border-slate-300 dark:border-slate-700 hover:border-emerald-500'
                          }`}
                        >
                          Leaf #{cand.leaf_id}
                        </button>
                      ))}
                    </div>
                  </div>
                )}

                <div 
                  className="relative rounded-xl overflow-hidden border border-slate-200 dark:border-slate-800 bg-cover bg-center shadow-inner"
                  style={
                    activeImageMode === 'isolated'
                      ? { backgroundImage: 'repeating-conic-gradient(#cbd5e1 0% 25%, #f1f5f9 0% 50%)', backgroundSize: '16px 16px' }
                      : { backgroundImage: `url('/images/plantation-bg.jpg')` }
                  }
                >
                  {activeImageMode !== 'isolated' && <div className="absolute inset-0 bg-slate-950/65 backdrop-blur-[2px]" />}
                  <div className="relative z-10 flex items-center justify-center p-2">
                    {activeImageMode === 'detection' && diagnosisData?.images?.detection_overlay ? (
                      <img
                        src={diagnosisData.images.detection_overlay}
                        alt="Detected leaf candidates with bounding box selection"
                        className="w-full max-h-56 object-contain rounded-lg shadow-xl"
                      />
                    ) : activeImageMode === 'isolated' && diagnosisData?.images?.isolated_leaf_png ? (
                      <img
                        src={diagnosisData.images.isolated_leaf_png}
                        alt="Background-removed isolated leaf specimen"
                        className="w-full max-h-56 object-contain rounded-lg shadow-xl"
                      />
                    ) : activeImageMode === 'overlay' && diagnosisData?.contour_overlay ? (
                      <img
                        src={diagnosisData.contour_overlay.startsWith('data:') ? diagnosisData.contour_overlay : `data:image/jpeg;base64,${diagnosisData.contour_overlay}`}
                        alt={diagnosisData?.disease ? `OpenCV lesion segmentation overlay showing ${diagnosisData.disease} on ${diagnosisData.crop || 'crop'} leaf` : "OpenCV lesion segmentation overlay"}
                        className="w-full max-h-56 object-contain rounded-lg shadow-xl"
                      />
                    ) : (
                      <img
                        src={previewUrl}
                        alt={diagnosisData?.disease ? `${diagnosisData.crop || 'Plant'} leaf specimen exhibiting symptoms of ${diagnosisData.disease}` : "Plant leaf specimen awaiting pathology diagnosis"}
                        className="w-full max-h-56 object-contain rounded-lg shadow-xl"
                      />
                    )}
                  </div>
                </div>

                {/* Explainability Feedback Banner when Vision Mask Active */}
                {activeImageMode === 'overlay' && diagnosisData?.contour_overlay && (
                  <div className="p-2.5 rounded-lg bg-slate-900/90 text-slate-300 border border-emerald-500/30 text-[11px] space-y-1">
                    <div className="flex items-center gap-3 font-semibold text-[10px] flex-wrap">
                      <span className="flex items-center gap-1 text-emerald-400">
                        <span className="w-2 h-2 rounded-full bg-emerald-500 inline-block" /> {t('leafBoundaryRoi')}
                      </span>
                      <span className="flex items-center gap-1 text-rose-400">
                        <span className="w-2 h-2 rounded-full bg-rose-500 inline-block" /> {t('detectedNecrosis', { pct: diagnosisData.affected_area_pct ?? 'Unreliable' })}
                      </span>
                    </div>
                    <p className="text-[10px] text-slate-400 italic">
                      {t('claheTip')}
                    </p>
                  </div>
                )}

                {/* Optional Multi-Image Views for the Same Specimen (Section 14) */}
                {selectedFile && !activePresetKey && (
                  <div className="pt-2 border-t border-slate-200 dark:border-slate-700 space-y-1.5">
                    <div className="flex items-center justify-between text-[11px] text-slate-600 dark:text-slate-400">
                      <span className="font-semibold">Optional Same-Plant Views ({extraViews.length}/3):</span>
                      {extraViews.length > 0 && (
                        <button
                          type="button"
                          onClick={() => handleAnalyze()}
                          className="text-emerald-600 dark:text-emerald-400 font-bold hover:underline cursor-pointer"
                        >
                          Re-Analyze With Views
                        </button>
                      )}
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {[
                        { organ: 'whole_plant', label: '+ Whole Plant' },
                        { organ: 'flower', label: '+ Flower' },
                        { organ: 'fruit', label: '+ Fruit' }
                      ].map((slot) => {
                        const attached = extraViews.find((v) => v.organ === slot.organ);
                        return (
                          <label key={slot.organ} className={`px-2 py-1 rounded-lg text-[11px] font-semibold border cursor-pointer inline-flex items-center gap-1 ${
                            attached
                              ? 'bg-emerald-50 dark:bg-emerald-950/60 border-emerald-400 text-emerald-700 dark:text-emerald-300'
                              : 'bg-white dark:bg-slate-900 border-slate-300 dark:border-slate-700 text-slate-600 dark:text-slate-300 hover:border-emerald-400'
                          }`}>
                            <input
                              type="file"
                              accept="image/*"
                              capture="environment"
                              className="sr-only"
                              onChange={(e) => handleAddExtraView(slot.organ, e)}
                            />
                            <span>{attached ? `✓ ${slot.organ.replace('_', ' ')}` : slot.label}</span>
                          </label>
                        );
                      })}
                    </div>
                  </div>
                )}
              </div>
            )}

            {/* Primary Analyze Button */}
            <button
              type="button"
              id="analyzeBtn"
              disabled={!selectedFile || isLoading}
              onClick={() => handleAnalyze()}
              className={`w-full min-h-[52px] py-3.5 px-6 rounded-2xl font-extrabold text-sm sm:text-base flex items-center justify-center gap-2.5 transition-all active:scale-95 ${
                selectedFile && !isLoading
                  ? 'bg-emerald-700 hover:bg-emerald-600 text-white shadow-xl shadow-emerald-700/25 cursor-pointer hover:-translate-y-0.5'
                  : 'bg-slate-200 dark:bg-slate-800 text-slate-400 dark:text-slate-500 cursor-not-allowed opacity-75'
              }`}
            >
              <Play className="w-4 h-4 fill-current flex-shrink-0" />
              <span>{isLoading ? appT.analyzing : appT.analyzeBtn}</span>
            </button>

            {/* Grower Tip */}
            <div className="alert alert-success/10 border border-success/30 rounded-xl p-3.5 text-xs text-slate-700 dark:text-slate-300 space-y-1">
              <strong className="text-slate-900 dark:text-emerald-300 flex items-center gap-1.5 font-bold">
                <span>🌱</span> {appT.growerTips}
              </strong>
              <p className="text-[11px] leading-relaxed">• {appT.tip1}</p>
              <p className="text-[11px] leading-relaxed">• {appT.tip2}</p>
              <p className="text-[11px] leading-relaxed">• {appT.tip3}</p>
            </div>
          </section>

          {/* Right Column: Pathology & Agronomic Chemical Prescription */}
          <section
            id="diagnosticResultsSection"
            ref={resultsRef}
            className="md:col-span-8 lg:col-span-7 bg-white dark:bg-[#071f14] border border-emerald-900/10 dark:border-emerald-800/30 rounded-3xl p-6 sm:p-7 shadow-sm dark:shadow-xl min-h-[520px] transition-all duration-300 scroll-mt-20"
          >
            <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 pb-3 mb-6 flex-wrap gap-2">
              <div>
                <h2 className="text-lg font-bold text-slate-900 dark:text-white flex items-center gap-2">
                  <span>🔬</span> {appT.outputTitle}
                </h2>
                <p className="text-xs text-slate-500 dark:text-slate-400">{appT.outputSubtitle}</p>
              </div>

              <div className="flex items-center gap-2 flex-wrap">
                {/* Scan History Button (Always Available) */}
                <button
                  type="button"
                  onClick={() => setIsHistoryOpen(true)}
                  className="min-h-[40px] px-3.5 py-2 rounded-xl bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700 text-xs font-bold text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700 inline-flex items-center gap-1.5 active:scale-95 transition-all cursor-pointer shadow-xs"
                  title="View Foliar Scan History & Recovery Tracker"
                >
                  <Clock className="w-3.5 h-3.5 text-emerald-500" />
                  <span>{t('historyOpenBtn') || 'Scan History'}</span>
                </button>

                {diagnosisData && (
                  <>
                    {/* Start Another Scan without page refresh */}
                    <button
                      type="button"
                      onClick={handleClearScan}
                      className="min-h-[40px] px-3.5 py-2 rounded-xl bg-emerald-50 hover:bg-emerald-100 dark:bg-emerald-950/50 dark:hover:bg-emerald-900/60 text-xs font-bold text-emerald-700 dark:text-emerald-300 border border-emerald-300 dark:border-emerald-700/60 inline-flex items-center gap-1.5 active:scale-95 transition-all cursor-pointer shadow-xs"
                      title="Clear current report and scan another leaf"
                    >
                      <RotateCcw className="w-3.5 h-3.5" />
                      <span>New Scan</span>
                    </button>

                    {/* Gemini Multimodal Vision Cross-Verification Button */}
                    <button
                      type="button"
                      onClick={handleRunGeminiVerification}
                      disabled={isVerifyingWithGemini}
                      className="min-h-[40px] px-3.5 py-2 rounded-xl bg-indigo-50 hover:bg-indigo-100 dark:bg-indigo-950/70 dark:hover:bg-indigo-900/70 text-xs font-bold text-indigo-700 dark:text-indigo-300 border border-indigo-200 dark:border-indigo-800 inline-flex items-center gap-1.5 active:scale-95 transition-all cursor-pointer shadow-xs disabled:opacity-50"
                      title="Verify with vision only"
                    >
                      <Sparkles className="w-3.5 h-3.5 text-indigo-500 flex-shrink-0" />
                      <span>{isVerifyingWithGemini ? t('verifyingGemini') : (t('verifyGeminiBtn') || 'Verify with vision only')}</span>
                    </button>

                    {/* Download Complete PDF Report (available for all valid plant scans) */}
                    {diagnosisData.status !== 'non_plant' && diagnosisData.visual_analysis?.plant_detected !== 'no' && (
                      <button
                        type="button"
                        onClick={handleDownloadPdf}
                        disabled={isGeneratingPdf}
                        className="min-h-[40px] px-3.5 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-bold shadow-sm inline-flex items-center gap-1.5 active:scale-95 transition-all cursor-pointer disabled:opacity-50"
                        title="Download Complete PDF Report"
                      >
                        <FileDown className="w-3.5 h-3.5 text-white" />
                        <span>{isGeneratingPdf ? t('pdfGenerating') : t('downloadPdfBtn')}</span>
                      </button>
                    )}

                    {/* Smart Chemical Calculator Trigger */}
                    {diagnosisData.status !== 'non_plant' && diagnosisData.status !== 'Healthy' && !diagnosisData.is_healthy && (
                      <button
                        type="button"
                        onClick={() => setIsSprayCalcOpen(true)}
                        className="min-h-[40px] px-3.5 py-2 rounded-xl bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700 text-xs font-bold text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700 inline-flex items-center gap-1.5 active:scale-95 transition-all cursor-pointer shadow-xs"
                        title="Open Smart Agricultural Chemical Calculator"
                      >
                        <Calculator className="w-3.5 h-3.5 text-emerald-500" />
                        <span>{t('openSprayCalc')}</span>
                      </button>
                    )}

                    {/* Print Treatment Plan */}
                    <button
                      type="button"
                      onClick={() => window.print()}
                      className="min-h-[40px] px-3 py-2 rounded-xl bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700 text-xs font-bold text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700 inline-flex items-center gap-1.5 active:scale-95 transition-all cursor-pointer shadow-xs"
                      title="Print Treatment Plan"
                    >
                      <Printer className="w-3.5 h-3.5 text-emerald-500" />
                      <span className="hidden sm:inline">{appT.printBtn}</span>
                    </button>

                    {/* Copy Summary */}
                    <button
                      type="button"
                      onClick={handleCopySummary}
                      className="min-h-[40px] px-3.5 py-2 rounded-xl bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700 text-xs font-bold text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700 inline-flex items-center gap-1.5 active:scale-95 transition-all cursor-pointer shadow-xs"
                      title="Copy Treatment Summary"
                    >
                      <Copy className="w-3.5 h-3.5 text-emerald-500" />
                      <span className="hidden sm:inline">{appT.copyBtn}</span>
                    </button>
                  </>
                )}
              </div>
            </div>

            {/* Backend Error State */}
            {analysisError && !isLoading && (
              <div className="p-5 rounded-2xl bg-rose-50 dark:bg-rose-950/40 border-2 border-rose-300 dark:border-rose-700/60 text-rose-950 dark:text-rose-100 space-y-3 shadow-md animate-fade-in my-6">
                <div className="flex items-center gap-2 font-extrabold text-sm sm:text-base">
                  <span className="text-xl">⚠️</span>
                  <span>Inference Backend Server Unreachable</span>
                </div>
                <p className="text-xs sm:text-sm leading-relaxed text-rose-800 dark:text-rose-200">
                  {analysisError}
                </p>
                <div className="flex items-center gap-3 pt-1 flex-wrap">
                  <button
                    type="button"
                    onClick={() => handleAnalyze()}
                    className="px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-500 text-white font-bold text-xs shadow-md active:scale-95 transition-all cursor-pointer flex items-center gap-1.5"
                  >
                    <RotateCcw className="w-3.5 h-3.5" />
                    <span>Retry Analysis</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => handlePresetSelect('Early_Blight')}
                    className="px-4 py-2 rounded-xl bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-300 font-bold text-xs hover:bg-slate-50 dark:hover:bg-slate-800 cursor-pointer"
                  >
                    View Offline Sample Preset
                  </button>
                </div>
              </div>
            )}

            {/* Empty State */}
            {!diagnosisData && !isLoading && !analysisError && (
              <div className="py-20 text-center space-y-3">
                <span className="text-5xl block opacity-60">🔬</span>
                <h3 className="text-base font-bold text-slate-900 dark:text-white">{appT.emptyTitle}</h3>
                <p className="text-xs text-slate-600 dark:text-slate-400 max-w-md mx-auto">
                  {appT.emptyDesc}
                </p>
              </div>
            )}

            {/* Loading State — UIverse 4-Square Rotating Loader */}
            {isLoading && (
              <div className="py-16 flex flex-col items-center justify-center gap-8">
                <style>{`
                  @keyframes loading-rotate {
                    0%   { transform: scale(1)   rotate(0deg);   }
                    20%  { transform: scale(1)   rotate(72deg);  }
                    40%  { transform: scale(0.5) rotate(144deg); }
                    60%  { transform: scale(0.5) rotate(216deg); }
                    80%  { transform: scale(1)   rotate(288deg); }
                    100% { transform: scale(1)   rotate(360deg); }
                  }
                  .fs-loader {
                    width: 85px; height: 85px;
                    display: flex;
                    flex-wrap: wrap;
                    justify-content: space-between;
                    align-content: space-between;
                    animation: loading-rotate 3s linear infinite;
                  }
                  .fs-item {
                    width: 40px; height: 40px;
                    display: block;
                    box-sizing: border-box;
                  }
                  .fs-item:nth-of-type(1) {
                    background-color: #50DE68;
                    border-radius: 20px 20px 0 20px;
                    border-left: #ffffff 4px solid;
                    border-top: #f7f7f7 4px solid;
                  }
                  .fs-item:nth-of-type(2) {
                    background-color: rgb(32, 80, 46);
                    border-radius: 20px 20px 20px 0;
                    border-right: #ffffff 4px solid;
                    border-top: #f7f7f7 4px solid;
                  }
                  .fs-item:nth-of-type(3) {
                    background-color: rgb(0, 255, 55);
                    border-radius: 20px 0 20px 20px;
                    border-left: #ffffff 4px solid;
                    border-bottom: #f7f7f7 4px solid;
                  }
                  .fs-item:nth-of-type(4) {
                    background-color: rgb(32, 182, 32);
                    border-radius: 0 20px 20px 20px;
                    border-right: #ffffff 4px solid;
                    border-bottom: #f7f7f7 4px solid;
                  }
                `}</style>

                <div className="fs-loader">
                  <span className="fs-item" />
                  <span className="fs-item" />
                  <span className="fs-item" />
                  <span className="fs-item" />
                </div>

                <div className="text-center space-y-1">
                  <h3 className="text-base font-bold text-slate-900 dark:text-white">
                    {loadingElapsed < 2
                      ? t('cameraStageSpecies', t('loadingAnalyzingFoliar'))
                      : loadingElapsed < 5
                        ? t('cameraStageDisease', t('loadingAnalyzingFoliar'))
                        : t('cameraStageSeverity', t('loadingAnalyzingFoliar'))}
                  </h3>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    {t('loadingEvaluatingHSV')}
                  </p>
                  {loadingElapsed >= 20 && (
                    <p className="text-xs text-amber-600 dark:text-amber-400 font-semibold">
                      {t('loadingServerHint')}
                    </p>
                  )}
                  <button
                    type="button"
                    onClick={() => cancelPendingAnalysis('user_cancelled')}
                    className="min-h-[36px] px-3 mt-2 text-xs font-semibold text-rose-500 hover:underline active:scale-95 cursor-pointer"
                  >
                    {t('loadingCancel')} ({loadingElapsed}s)
                  </button>
                </div>
              </div>
            )}

            {/* Results Presentation */}
            {diagnosisData && !isLoading && (
              <div className="space-y-6 animate-fade-in text-sm">

                {/* Gemini Hybrid Verification Results Card (Only appears if user clicks Verify) */}
                {geminiVerification && (
                  <div className={`p-4 sm:p-5 rounded-2xl border-2 text-xs space-y-2.5 shadow-md ${
                    geminiVerification.agrees && isDiagnosticReportEligible(diagnosisData)
                      ? 'bg-emerald-50/80 dark:bg-emerald-950/40 border-emerald-400 dark:border-emerald-500/60 text-emerald-950 dark:text-emerald-100'
                      : 'bg-indigo-50/80 dark:bg-indigo-950/40 border-indigo-400 dark:border-indigo-500/60 text-indigo-950 dark:text-indigo-100'
                  }`}>
                    <div className="flex items-center justify-between flex-wrap gap-2">
                      <div className="flex items-center gap-2 font-extrabold text-xs sm:text-sm">
                        <span className="text-base">{geminiVerification.agrees && isDiagnosticReportEligible(diagnosisData) ? '✅' : '🔍'}</span>
                        <span>
                          {geminiVerification.agrees && isDiagnosticReportEligible(diagnosisData)
                            ? (geminiVerification.confidence != null
                              ? t('geminiVerifiedConfirmed', { confidence: geminiVerification.confidence })
                              : `Visual Verification Confirmed (${geminiVerification.uncertainty || 'low'} uncertainty)`)
                            : !isDiagnosticReportEligible(diagnosisData)
                            ? `Visual Observation Summary (${diagnosisData.visual_analysis?.identification_uncertainty || geminiVerification.uncertainty || 'moderate'} uncertainty — Disease Classification Unavailable)`
                            : (geminiVerification.confidence != null
                              ? t('geminiVerifiedSuggested', { confidence: geminiVerification.confidence })
                              : `Visual Inspection Updated (${geminiVerification.image_content_type || 'specimen'})`)}
                        </span>
                      </div>
                      <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700">
                        {t('hybridVerificationLayer')}
                      </span>
                    </div>
                    <p className="leading-relaxed font-semibold text-xs sm:text-sm">
                      {geminiVerification.explanation}
                    </p>
                    {!geminiVerification.agrees && isDiagnosticReportEligible(diagnosisData) && (
                      <div className="p-3 bg-white dark:bg-slate-900 rounded-xl border border-indigo-200 dark:border-indigo-800 space-y-2">
                        <div className="flex items-center justify-between flex-wrap gap-2 text-xs">
                          <div>
                            <span className="text-slate-500 dark:text-slate-400 font-semibold">{t('geminiIdentified')} </span>
                            <strong className="text-slate-900 dark:text-white">{geminiVerification.verified_species}</strong> — <strong className="text-indigo-600 dark:text-indigo-400">{geminiVerification.verified_disease}</strong>
                          </div>
                          <button
                            type="button"
                            onClick={handleApplyGeminiCorrection}
                            className="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-bold text-xs shadow-xs cursor-pointer active:scale-95 transition-all"
                          >
                            {t('applyCorrectedDiagnosis')}
                          </button>
                        </div>
                        {geminiVerification.recommended_action && (
                          <p className="text-[11px] text-slate-600 dark:text-slate-300 italic">
                            💡 <strong>{t('suggestedProtocol')}</strong> {geminiVerification.recommended_action}
                          </p>
                        )}
                      </div>
                    )}
                  </div>
                )}
                
                {/* Multi-Frame Live Camera Stabilization Summary Banner */}
                {diagnosisData?.multi_frame?.enabled && (
                  <div className="px-3.5 py-2 rounded-xl bg-emerald-50/90 dark:bg-emerald-950/35 border border-emerald-300 dark:border-emerald-700/70 flex items-center justify-between flex-wrap gap-2 text-xs text-emerald-900 dark:text-emerald-200">
                    <span className="font-bold flex items-center gap-1.5">
                      <Camera className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />
                      <span>
                        Live Camera Multi-Frame Stabilized ({diagnosisData.multi_frame.scene_consistent_frames}/{diagnosisData.multi_frame.frames_received} frames aggregated)
                      </span>
                    </span>
                    <span className="text-[11px] font-medium text-emerald-700 dark:text-emerald-300">
                      {diagnosisData.multi_frame.frames_rejected_blur_or_exposure > 0
                        ? `${diagnosisData.multi_frame.frames_rejected_blur_or_exposure} blurry dropped`
                        : `Peak sharpness ${diagnosisData.multi_frame.best_frame_laplacian ?? ''}`}
                    </span>
                  </div>
                )}

                {/* Non-Plant Warning */}
                {(diagnosisData.status === 'non_plant' || diagnosisData.visual_analysis?.plant_detected === 'no') && (
                  <div className="p-4 sm:p-5 rounded-2xl bg-amber-50/90 dark:bg-amber-950/40 border-2 border-amber-400 dark:border-amber-600 text-amber-950 dark:text-amber-100 space-y-3 shadow-md">
                    <div className="flex items-center gap-2 font-black text-sm sm:text-base">
                      <span className="text-2xl">🚫</span>
                      <span>No identifiable plant detected. Please upload a clear plant image.</span>
                    </div>
                    {diagnosisData.visual_analysis?.visible_characteristics && (
                      <p className="text-xs sm:text-sm leading-relaxed font-medium">
                        <strong>Visible Content:</strong> {diagnosisData.visual_analysis.visible_characteristics}
                      </p>
                    )}
                    <div className="p-3 bg-white dark:bg-slate-900 rounded-xl border border-amber-200 dark:border-amber-800 text-xs text-slate-700 dark:text-slate-300">
                      <strong className="block font-bold mb-1">📸 Photo Guidelines:</strong>
                      <ul className="list-disc list-inside space-y-1 text-[11px]">
                        <li>Upload a clear photograph of a plant, tree, flower, fruit, or leaf.</li>
                        <li>For leaf disease diagnosis, capture a well-lit close-up of a single affected leaf.</li>
                        <li>Avoid capturing cars, buildings, documents, or non-plant objects.</li>
                      </ul>
                    </div>
                  </div>
                )}

                {/* Offline Model Capability / Real Disagreement Notice (only show on genuinely unsupported species or minor splits, never duplicate uncertain banner) */}
                {((diagnosisData.offline_model && !diagnosisData.offline_model.supported && (diagnosisData.status === 'unsupported_species' || diagnosisData.status === 'identification_only')) ||
                  (diagnosisData.visual_analysis?.offline_vision_disagreement?.detected &&
                    diagnosisData.visual_analysis?.offline_vision_disagreement?.type !== 'unsupported_species' &&
                    diagnosisData.status !== 'uncertain')) && (
                  <div className="p-3.5 sm:p-4 rounded-xl bg-amber-50 dark:bg-amber-950/40 border border-amber-300 dark:border-amber-700 text-amber-950 dark:text-amber-100 text-xs space-y-1">
                    <div className="font-bold flex items-center gap-1.5">
                      <span>⚖️</span>
                      <span>
                        {diagnosisData.offline_model && !diagnosisData.offline_model.supported
                          ? 'Offline Classifier Scope & Limitations'
                          : 'Vision & Offline Model Comparison Notice'}
                      </span>
                    </div>
                    <p className="leading-relaxed opacity-90">
                      {diagnosisData.offline_model && !diagnosisData.offline_model.supported
                        ? (diagnosisData.offline_model.message || 'Species not supported by the current offline classification model.')
                        : diagnosisData.visual_analysis?.offline_vision_disagreement?.message}
                    </p>
                  </div>
                )}

                {/* Mode 1 Only / Leaf-Required / Unsupported / Uncertain Warning */}
                {diagnosisData.status !== 'non_plant' && diagnosisData.visual_analysis?.plant_detected !== 'no' && !isDiagnosticReportEligible(diagnosisData) && (
                  <div className={`p-4 sm:p-5 rounded-2xl border-2 space-y-2 shadow-md ${
                    diagnosisData.status === 'leaf_required' || diagnosisData.status === 'identification_only'
                      ? 'bg-sky-50/90 dark:bg-sky-950/40 border-sky-400 dark:border-sky-600 text-sky-950 dark:text-sky-100'
                      : 'bg-amber-50/90 dark:bg-amber-950/40 border-amber-400 dark:border-amber-600 text-amber-950 dark:text-amber-100'
                  }`}>
                    <div className="flex items-center gap-2 font-black text-xs sm:text-sm">
                      <span className="text-lg">{diagnosisData.status === 'leaf_required' || diagnosisData.status === 'identification_only' ? '📷' : '🔬'}</span>
                      <span>
                        {diagnosisData.status === 'leaf_required'
                          ? 'Plant identified — upload a close-up leaf image to run disease diagnosis.'
                          : diagnosisData.status === 'identification_only' || diagnosisData.status === 'unsupported_species'
                          ? 'Visible symptoms were analyzed, but a reliable disease classification is not available for this plant species.'
                          : diagnosisData.identification_status && !['uncertain', 'invalid_image'].includes(diagnosisData.identification_status)
                          ? `${getLocalizedCropName(diagnosisData.plant?.name || diagnosisData.crop, language)} identified — disease diagnosis could not be confirmed reliably.`
                          : 'Plant identification is uncertain — partial visual & symptom report generated below.'}
                      </span>
                    </div>
                    <p className="text-xs leading-relaxed font-medium opacity-90">
                      {(diagnosisData.safety_message &&
                        diagnosisData.safety_message !== 'Unable to identify this plant reliably. Please upload a clearer plant image.'
                          ? diagnosisData.safety_message
                          : diagnosisData.visual_analysis?.uncertainty_reason ||
                            diagnosisData.visual_analysis?.visible_characteristics ||
                            diagnosisData.visual_analysis?.suitability_reason) ||
                        'Upload a sharper close-up leaf photograph in natural daylight showing veins and leaf margins cleanly.'}
                    </p>
                  </div>
                )}

                {/* Diagnosis / Plant Identification High-Contrast Banner */}
                {(() => {
                  const srProf = (diagnosisData.resolved_species && typeof diagnosisData.resolved_species === 'object')
                    ? diagnosisData.resolved_species
                    : (diagnosisData.species_resolution?.resolved_species_profile || null);
                  const idStat = diagnosisData.identification_status || diagnosisData.species_resolution?.status || diagnosisData.status;
                  const knownPlantName = srProf?.common_name || (
                    diagnosisData.plant?.name && !['Uncertain Plant', 'No Plant Detected', 'Unknown'].includes(diagnosisData.plant.name)
                      ? diagnosisData.plant.name
                      : null
                  );
                  const isUncertainSpecies = (
                    (idStat === 'uncertain' || (!knownPlantName && diagnosisData.status === 'uncertain') || (diagnosisData.requires_manual_verification && !knownPlantName))
                    && diagnosisData.status !== 'non_plant'
                    && idStat !== 'invalid_image'
                  );
                  const altCandidates = Array.isArray(diagnosisData.alternative_predictions) && diagnosisData.alternative_predictions.length > 0
                    ? diagnosisData.alternative_predictions
                    : (Array.isArray(diagnosisData.species_resolution?.alternative_predictions) ? diagnosisData.species_resolution.alternative_predictions : []);
                  const rankedSpeciesCands = Array.isArray(diagnosisData.species_candidates) && diagnosisData.species_candidates.length > 0
                    ? diagnosisData.species_candidates
                    : altCandidates;
                  const diffDiseases = Array.isArray(diagnosisData.disease_candidates) ? diagnosisData.disease_candidates : [];
                  const spStatBadge = diagnosisData.species_status;
                  const disStatBadge = diagnosisData.disease_status;

                  if (isUncertainSpecies) {
                    return (
                      <div className="p-4 sm:p-5 rounded-2xl bg-gradient-to-r from-amber-50 via-white to-slate-50 dark:from-amber-950/30 dark:via-slate-900 dark:to-slate-850 border-2 border-amber-300 dark:border-amber-700/70 space-y-4 shadow-xs">
                        <label className="block font-semibold">
                          {diagnosisData.manualPlantName ? 'Plant (entered by you)' : 'Know the plant? Enter it for the copied summary'}
                          <input className="mt-2 block w-full rounded-lg border p-2 text-slate-900 bg-white"
                            placeholder="Plant name" maxLength={60} value={diagnosisData.manualPlantName || ''}
                            onChange={e => {
                              const name = e.target.value;
                              setDiagnosisData(prev => prev ? {...prev, manualPlantName: name} : prev);
                            }} />
                        </label>
                        {diagnosisData.manualPlantName?.trim().toLowerCase() === 'mango' &&
                          <p>The local model has no disease-labelled Mango images. The cause of the spots remains unconfirmed.</p>}
                        <div className="flex items-start justify-between flex-wrap gap-3">
                          <div className="space-y-1">
                            <div className="flex items-center gap-2 flex-wrap">
                              <span className="text-xs font-extrabold px-3 py-1 rounded-full bg-amber-100 dark:bg-amber-950 text-amber-800 dark:text-amber-300 border border-amber-300 dark:border-amber-600">
                                Plant Identification Uncertain
                              </span>
                              {diagnosisData.visual_analysis?.image_content_type && (
                                <span className="text-[11px] font-bold px-2.5 py-0.5 rounded-full bg-indigo-100 dark:bg-indigo-950/70 text-indigo-800 dark:text-indigo-300 border border-indigo-200 dark:border-indigo-700 uppercase tracking-wide">
                                  {diagnosisData.visual_analysis.image_content_type.replace('_', ' ')}
                                </span>
                              )}
                            </div>
                            <h3 className="text-2xl sm:text-3xl font-extrabold text-slate-900 dark:text-white tracking-tight">
                              Plant Identification Uncertain
                            </h3>
                            <p className="text-xs sm:text-sm font-medium text-slate-600 dark:text-slate-300">
                              Unable to confirm plant species. Upload a clear photo showing distinct leaf venation, margins, or fruit/flower context.
                            </p>
                          </div>
                          <div className="text-left sm:text-right bg-white dark:bg-slate-900/80 px-4 py-2.5 rounded-xl border border-amber-200 dark:border-amber-800">
                            <span className="text-sm sm:text-base font-black uppercase text-amber-700 dark:text-amber-400 block leading-tight">
                              Manual Verification Required
                            </span>
                            <span className="text-[10px] sm:text-[11px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                              Species Not Confirmed
                            </span>
                          </div>
                        </div>

                        {rankedSpeciesCands.length > 0 && (
                          <div className="p-3 rounded-xl bg-white/90 dark:bg-slate-900/70 border border-slate-200 dark:border-slate-700 space-y-2 text-xs">
                            <span className="text-[10px] font-extrabold uppercase tracking-wider text-slate-500 dark:text-slate-400 block">
                              Candidate Predictions Considered (Not Merged)
                            </span>
                            <div className="flex flex-wrap gap-2">
                              {rankedSpeciesCands.map((cand, cIdx) => (
                                <span
                                  key={cIdx}
                                  className="px-2.5 py-1 rounded-lg bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 font-semibold"
                                >
                                  {cand.source && <span className="text-slate-500 dark:text-slate-400 mr-1">{cand.source}:</span>}
                                  {cand.common_name}
                                  {cand.scientific_name && cand.scientific_name !== 'Unconfirmed' && (
                                    <span className="italic opacity-75 ml-1">({cand.scientific_name})</span>
                                  )}
                                  {cand.fused_score != null ? (
                                    <span className="ml-1 text-[10px] font-bold text-amber-700 dark:text-amber-400">
                                      · Fusion {Math.round(cand.fused_score * 100)}%
                                    </span>
                                  ) : cand.confidence != null && (
                                    <span className="ml-1 text-[10px] font-bold text-amber-700 dark:text-amber-400">
                                      · {Math.round(cand.confidence * 1000) / 10}%
                                    </span>
                                  )}
                                </span>
                              ))}
                            </div>
                          </div>
                        )}

                        {diffDiseases.length > 0 && (
                          <div className="p-3 rounded-xl bg-white/80 dark:bg-slate-900/60 border border-slate-200 dark:border-slate-700 space-y-1.5 text-xs">
                            <span className="text-[10px] font-extrabold uppercase tracking-wider text-slate-500 dark:text-slate-400 block">
                              Differential Disease Signals ({disStatBadge || 'UNCERTAIN'})
                            </span>
                            <div className="flex flex-wrap gap-1.5">
                              {diffDiseases.slice(0, 4).map((dc, dIdx) => (
                                <span key={dIdx} className="px-2 py-0.5 rounded bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800 text-[11px] font-medium text-amber-900 dark:text-amber-200">
                                  {dc.disease}{dc.species ? ` (${dc.species})` : ''}{dc.confidence != null ? ` · ${Math.round(dc.confidence * 100)}%` : ''}
                                </span>
                              ))}
                            </div>
                          </div>
                        )}

                        <div className="flex flex-wrap gap-2">
                          <button
                            type="button"
                            onClick={() => {
                              setActiveTab('camera');
                              startCamera(cameraFacingMode);
                              fileInputRef.current?.closest('section')?.scrollIntoView({ behavior: 'smooth' });
                            }}
                            className="px-3.5 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-bold shadow-xs cursor-pointer active:scale-95 transition-all"
                          >
                            📷 Scan Again
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              handleClearScan();
                              setActiveTab('upload');
                              setTimeout(() => fileInputRef.current?.click(), 80);
                            }}
                            className="px-3.5 py-2 rounded-xl bg-white dark:bg-slate-800 hover:bg-slate-100 dark:hover:bg-slate-750 text-slate-800 dark:text-slate-100 text-xs font-bold border border-slate-300 dark:border-slate-600 shadow-xs cursor-pointer active:scale-95 transition-all"
                          >
                            📁 Upload Another Image
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              if (selectedFile && !isVerifyingWithGemini) {
                                handleRunGeminiVerification();
                              } else {
                                document.getElementById('nearbyCentersAnchor')?.scrollIntoView({ behavior: 'smooth' });
                              }
                            }}
                            className="px-3.5 py-2 rounded-xl bg-indigo-50 hover:bg-indigo-100 dark:bg-indigo-950/60 dark:hover:bg-indigo-900/60 text-indigo-700 dark:text-indigo-300 text-xs font-bold border border-indigo-200 dark:border-indigo-700 shadow-xs cursor-pointer active:scale-95 transition-all"
                          >
                            🧑‍🌾 Request Expert Verification
                          </button>
                        </div>
                      </div>
                    );
                  }

                  const canonicalCommon = srProf?.common_name || diagnosisData.plant?.name || diagnosisData.crop || 'Identification Summary';
                  const canonicalSci = srProf?.scientific_name || diagnosisData.botanical_host?.botanical_name || diagnosisData.plant?.scientific_name;
                  const canonicalMeta = srProf
                    ? `${srProf.family} · ${srProf.category}`
                    : (diagnosisData.visual_analysis?.plant_category || diagnosisData.botanical_host?.category || '');

                  return (
                    <div className="p-4 sm:p-5 rounded-2xl bg-gradient-to-r from-slate-100 via-slate-50 to-emerald-50/50 dark:from-slate-850 dark:to-slate-800 border border-slate-200 dark:border-slate-700 flex items-center justify-between flex-wrap gap-4 shadow-xs">
                      <div>
                        <div className="flex items-center gap-2 mb-1.5 flex-wrap">
                          <span className={`text-xs font-extrabold px-3 py-1 rounded-full ${
                            diagnosisData.status === 'Healthy'
                              ? 'bg-emerald-100 dark:bg-emerald-950 text-emerald-700 dark:text-emerald-400 border border-emerald-300 dark:border-emerald-500/30'
                              : isDiagnosticReportEligible(diagnosisData) && (diagnosisData.status === 'confirmed' || (diagnosisData.confidence ?? 0) >= 80)
                              ? 'bg-purple-100 dark:bg-purple-950 text-purple-700 dark:text-purple-300 border border-purple-300 dark:border-purple-500/30'
                              : diagnosisData.status === 'leaf_required' || diagnosisData.status === 'identification_only' || diagnosisData.status === 'unsupported_species'
                              ? 'bg-sky-100 dark:bg-sky-950 text-sky-700 dark:text-sky-300 border border-sky-300 dark:border-sky-500/30'
                              : diagnosisData.status === 'likely'
                              ? 'bg-amber-100 dark:bg-amber-950 text-amber-700 dark:text-amber-400 border border-amber-300 dark:border-amber-500/30'
                              : 'bg-rose-100 dark:bg-rose-950 text-rose-700 dark:text-rose-400 border border-rose-300 dark:border-rose-500/30'
                          }`}>
                            {diagnosisData.status_display || (diagnosisData.confidence >= 80 ? t('statusConfirmedDiagnosis') : diagnosisData.confidence >= 65 ? t('statusLikelyDiagnosis') : t('statusLowConfidenceAssessment'))}
                          </span>
                          {diagnosisData.visual_analysis?.image_content_type && (
                            <span className="text-[11px] font-bold px-2.5 py-0.5 rounded-full bg-indigo-100 dark:bg-indigo-950/70 text-indigo-800 dark:text-indigo-300 border border-indigo-200 dark:border-indigo-700 uppercase tracking-wide">
                              {diagnosisData.visual_analysis.image_content_type.replace('_', ' ')}
                            </span>
                          )}
                          {canonicalCommon && diagnosisData.status !== 'non_plant' && (
                            <span className="text-xs font-semibold px-2.5 py-0.5 rounded-full bg-slate-200/80 dark:bg-slate-750 text-slate-700 dark:text-slate-300">
                              🌱 {getLocalizedCropName(canonicalCommon, language)}
                              {canonicalSci && canonicalSci !== 'N/A' && canonicalSci !== 'Unconfirmed' && (
                                <span className="italic opacity-80 ml-1">
                                  ({canonicalSci})
                                </span>
                              )}
                              {spStatBadge && (
                                <span className="ml-1.5 text-[10px] font-bold text-sky-700 dark:text-sky-400 uppercase">
                                  · {spStatBadge}
                                </span>
                              )}
                              {diagnosisData.plant?.confidence != null && (
                                <span className="ml-1.5 text-[10px] font-bold text-emerald-700 dark:text-emerald-400">
                                  {Math.round(diagnosisData.plant.confidence * 1000) / 10}% Host
                                </span>
                              )}
                            </span>
                          )}
                        </div>
                        <h3 className="text-2xl sm:text-3xl font-extrabold text-slate-900 dark:text-white tracking-tight">
                          {isDiagnosticReportEligible(diagnosisData)
                            ? getLocalizedDiseaseName(diagnosisData.disease, language)
                            : getLocalizedCropName(canonicalCommon, language)}
                        </h3>
                        {!isDiagnosticReportEligible(diagnosisData) && diagnosisData.status === 'uncertain' && (
                          <p className="text-xs sm:text-sm font-bold text-amber-700 dark:text-amber-400 mt-0.5">
                            Diagnosis: Unconfirmed (Visual Observations Listed Separately Below)
                          </p>
                        )}
                        <p className="text-xs sm:text-sm italic font-medium text-slate-500 dark:text-slate-400 mt-0.5">
                          {isDiagnosticReportEligible(diagnosisData)
                            ? (diagnosisData.scientific_name || canonicalSci)
                            : (canonicalSci && canonicalSci !== 'N/A' && canonicalSci !== 'Unconfirmed' ? `${canonicalSci}${canonicalMeta ? ` · ${canonicalMeta}` : ''}` : canonicalMeta)}
                        </p>
                      </div>

                      <div className="text-left sm:text-right bg-white dark:bg-slate-900/80 px-4 py-2.5 rounded-xl border border-slate-200 dark:border-slate-750">
                        {diagnosisData.confidence != null ? (
                          <>
                            <span className="text-2xl sm:text-3xl font-black font-mono text-emerald-600 dark:text-emerald-400 block leading-tight">{diagnosisData.confidence}%</span>
                            <span className="text-[10px] sm:text-[11px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                              PyTorch CNN Score
                            </span>
                          </>
                        ) : (
                          <>
                            <span className="text-base sm:text-lg font-black uppercase text-slate-800 dark:text-slate-100 block leading-tight">
                              {diagnosisData.visual_analysis?.identification_uncertainty
                                ? `${diagnosisData.visual_analysis.identification_uncertainty} Uncertainty`
                                : 'Mode 1 ID'}
                            </span>
                            <span className="text-[10px] sm:text-[11px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                              {diagnosisData.visual_analysis?.identification_source || 'Gemini Vision'}
                            </span>
                          </>
                        )}
                      </div>
                    </div>
                  );
                })()}

                {/* Mode 1: Visual Content & Plant Identification Summary */}
                {diagnosisData.visual_analysis && (
                  <div className="p-4 rounded-xl bg-slate-50 dark:bg-slate-850 border border-slate-200 dark:border-slate-800 space-y-2 text-xs">
                    <div className="flex items-center justify-between flex-wrap gap-2">
                      <h4 className="font-bold uppercase tracking-wider text-slate-700 dark:text-slate-300 flex items-center gap-1.5">
                        <span>👁️</span> Visual Content & Plant Identification
                      </h4>
                      <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400">
                        Source: {diagnosisData.visual_analysis.identification_source || 'Vision'}
                      </span>
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-1">
                      <div className="p-2.5 rounded-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800">
                        <span className="text-[10px] uppercase text-slate-400 block font-bold">Content Type</span>
                        <strong className="text-slate-800 dark:text-slate-100 capitalize">
                          {String(diagnosisData.visual_analysis.image_content_type || 'unknown').replace('_', ' ')}
                        </strong>
                      </div>
                      <div className="p-2.5 rounded-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800">
                        <span className="text-[10px] uppercase text-slate-400 block font-bold">Leaf &amp; Segmentation</span>
                        <strong className={
                          diagnosisData.leaf_detected
                            ? 'text-emerald-600 dark:text-emerald-400'
                            : (diagnosisData.visual_analysis?.image_content_type === 'leaf' || diagnosisData.is_leaf)
                            ? 'text-amber-600 dark:text-amber-400'
                            : 'text-rose-600 dark:text-rose-400'
                        }>
                          {diagnosisData.leaf_detected
                            ? `${diagnosisData.leaf_count || 1} Leaf · Seg: ${diagnosisData.segmentation_quality || diagnosisData.segmentation_status || 'ok'}`
                            : (diagnosisData.visual_analysis?.image_content_type === 'leaf' || diagnosisData.is_leaf)
                            ? 'Leaf visible, but automated segmentation was unsuccessful.'
                            : 'No Leaf Detected'}
                        </strong>
                      </div>
                      <div className="p-2.5 rounded-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800">
                        <span className="text-[10px] uppercase text-slate-400 block font-bold">Disease Support</span>
                        <strong className={diagnosisData.visual_analysis.suitable_for_disease_diagnosis ? 'text-emerald-600 dark:text-emerald-400' : 'text-amber-600 dark:text-amber-400'}>
                          {diagnosisData.visual_analysis.suitable_for_disease_diagnosis ? 'Supported (Close-Up Leaf)' : 'Identification Only'}
                        </strong>
                      </div>
                    </div>
                    {Array.isArray(diagnosisData.warnings) && diagnosisData.warnings.length > 0 && (
                      <div className="p-2.5 rounded-lg bg-amber-50 dark:bg-amber-950/30 border border-amber-300 dark:border-amber-700/60 text-[11px] text-amber-900 dark:text-amber-200 space-y-0.5">
                        {diagnosisData.warnings.map((w, wi) => (
                          <p key={wi}>• {w}</p>
                        ))}
                      </div>
                    )}
                    {(diagnosisData.image_observations?.leaf_color || diagnosisData.image_observations?.leaf_shape) && (
                      <div className="flex flex-wrap gap-2 text-[11px] text-slate-600 dark:text-slate-300 pt-1">
                        {diagnosisData.image_observations?.leaf_color && (
                          <span className="px-2 py-0.5 rounded bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700">
                            <strong>Leaf Color:</strong> {diagnosisData.image_observations.leaf_color}
                          </span>
                        )}
                        {diagnosisData.image_observations?.leaf_shape && (
                          <span className="px-2 py-0.5 rounded bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700">
                            <strong>Leaf Shape:</strong> {diagnosisData.image_observations.leaf_shape}
                          </span>
                        )}
                      </div>
                    )}
                    {diagnosisData.visual_analysis.visible_characteristics && (
                      <p className="text-slate-700 dark:text-slate-300 leading-relaxed pt-1">
                        <strong>Observed Features:</strong> {diagnosisData.visual_analysis.visible_characteristics}
                      </p>
                    )}
                    {diagnosisData.visual_analysis.uncertainty_reason && (
                      <p className="text-[11px] text-slate-500 dark:text-slate-400">
                        <strong>Uncertainty Note:</strong> {diagnosisData.visual_analysis.uncertainty_reason}
                      </p>
                    )}
                    {diagnosisData.species_resolution && (
                      <div className="mt-2 p-2.5 rounded-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 space-y-1">
                        <div className="flex items-center justify-between gap-2 flex-wrap">
                          <span className="text-[10px] font-bold uppercase tracking-wider text-slate-500">
                            Species Resolution &amp; Multi-Model Signals
                          </span>
                          <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
                            {diagnosisData.species_resolution.status} · {diagnosisData.species_resolution.agreement ? 'Agreed' : 'Disagreed'}
                          </span>
                        </div>
                        <div className="flex flex-wrap gap-3 text-[11px] text-slate-600 dark:text-slate-300">
                          {diagnosisData.species_resolution.gemini_prediction?.species && (
                            <span><strong>Gemini Vision:</strong> {diagnosisData.species_resolution.gemini_prediction.species} ({diagnosisData.species_resolution.gemini_prediction.uncertainty || 'moderate'} uncertainty)</span>
                          )}
                          {diagnosisData.species_resolution.cnn_prediction?.species && (
                            <span><strong>Offline v1 CNN:</strong> {diagnosisData.species_resolution.cnn_prediction.species} ({Math.round((diagnosisData.species_resolution.cnn_prediction.confidence || 0) * 1000) / 10}%)</span>
                          )}
                          {diagnosisData.species_resolution.v2_prediction?.species && (
                            <span><strong>Multi-Domain v2 CNN:</strong> {diagnosisData.species_resolution.v2_prediction.species} ({Math.round((diagnosisData.species_resolution.v2_prediction.confidence || 0) * 1000) / 10}%)</span>
                          )}
                        </div>
                        {diagnosisData.species_resolution.reason && (
                          <p className="text-[11px] text-slate-500 dark:text-slate-400">{diagnosisData.species_resolution.reason}</p>
                        )}
                      </div>
                    )}
                  </div>
                )}

                {(isDiagnosticReportEligible(diagnosisData) || ['unsupported_species', 'identification_only', 'uncertain', 'leaf_required', 'unrecognized_species', 'insufficient_quality'].includes(diagnosisData.status)) && diagnosisData.status !== 'non_plant' && (<>

                {/* Standardized Plant Health & Diagnostic Report Card */}
                {diagnosisData.diagnostic_report_markdown && (
                  <div className="p-4 sm:p-5 rounded-2xl bg-gradient-to-br from-emerald-950/40 via-slate-900 to-slate-900 border-2 border-emerald-500/40 shadow-xl space-y-3">
                    <div className="flex items-center justify-between border-b border-emerald-500/20 pb-2">
                      <div className="flex items-center gap-2">
                        <span className="text-xl">📋</span>
                        <h4 className="text-xs sm:text-sm font-extrabold uppercase tracking-wider text-emerald-400">
                          {t('standardizedReportTitle')}
                        </h4>
                      </div>
                      <span className="text-[10px] font-bold px-2.5 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 border border-emerald-500/30">
                        {t('aiPathologistEngine')}
                      </span>
                    </div>
                    <div className="text-xs sm:text-sm text-slate-200 leading-relaxed font-sans whitespace-pre-line space-y-1 bg-black/40 p-3.5 sm:p-4 rounded-xl border border-slate-800">
                      {diagnosisData.diagnostic_report_markdown}
                    </div>
                  </div>
                )}

                {/* Step 4 Safeguard: Grower Field Confirmation & Discrepancy Escalation */}
                <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-slate-850 border border-slate-200 dark:border-slate-800 flex items-center justify-between flex-wrap gap-3 text-xs">
                  <div className="flex items-center gap-2">
                    <span className="text-base">🌾</span>
                    <span className="font-bold text-slate-800 dark:text-slate-200">
                      {t('fieldMatchQuestion')}
                    </span>
                  </div>
                  {fieldFeedback === 'confirmed' ? (
                    <div className="flex items-center gap-1.5 text-emerald-600 dark:text-emerald-400 font-bold bg-emerald-50 dark:bg-emerald-950/50 px-3 py-1 rounded-lg border border-emerald-300 dark:border-emerald-700">
                      <CheckCircle2 className="w-4 h-4" />
                      <span>{t('fieldConfirmedByGrower')}</span>
                    </div>
                  ) : fieldFeedback === 'reported' ? (
                    <div className="flex items-center gap-1.5 text-indigo-600 dark:text-indigo-400 font-bold bg-indigo-50 dark:bg-indigo-950/50 px-3 py-1 rounded-lg border border-indigo-300 dark:border-indigo-700">
                      <span>🤖 {t('escalatedToKrishiSakha')}</span>
                    </div>
                  ) : (
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => {
                          setFieldFeedback('confirmed');
                          showToast(t('toastFieldConfirmationRecorded'));
                        }}
                        className="px-3 py-1.5 rounded-lg bg-emerald-50 hover:bg-emerald-100 dark:bg-emerald-950/60 dark:hover:bg-emerald-900 border border-emerald-300 dark:border-emerald-700 text-emerald-800 dark:text-emerald-300 font-bold transition-all active:scale-95 cursor-pointer flex items-center gap-1.5"
                      >
                        <ThumbsUp className="w-3.5 h-3.5" />
                        <span>{t('btnYesMatches')}</span>
                      </button>
                      <button
                        type="button"
                        onClick={handleReportDifferentPlant}
                        className="px-3 py-1.5 rounded-lg bg-rose-50 hover:bg-rose-100 dark:bg-rose-950/60 dark:hover:bg-rose-900 border border-rose-300 dark:border-rose-700 text-rose-800 dark:text-rose-300 font-bold transition-all active:scale-95 cursor-pointer flex items-center gap-1.5"
                      >
                        <ThumbsDown className="w-3.5 h-3.5" />
                        <span>{t('btnNoDifferent')}</span>
                      </button>
                    </div>
                  )}
                </div>



                {/* Compact 2x2 Responsive Metric Grid Cards (Direct Sunlight / Mobile Field View) */}
                <div className="grid grid-cols-2 gap-3 sm:gap-4">
                  {/* Card 1: AI Confidence / Limitations Metric */}
                  <div className="p-3.5 sm:p-4 rounded-xl bg-slate-50 dark:bg-slate-850 border border-slate-200 dark:border-slate-800 flex flex-col justify-between shadow-xs">
                    <div className="flex items-center justify-between">
                      <span className="text-xs text-slate-500 dark:text-slate-400 font-semibold">{t('statConfidence')}</span>
                      <span className="text-xs">🎯</span>
                    </div>
                    <div className="my-2">
                      {diagnosisData.confidence != null ? (
                        <strong className="text-2xl font-black font-mono text-emerald-600 dark:text-emerald-400 tracking-tight">
                          {diagnosisData.confidence}%
                        </strong>
                      ) : (
                        <strong className="text-sm font-black uppercase text-amber-700 dark:text-amber-400 tracking-tight">
                          {diagnosisData.botanical_host?.confidence_percent != null
                            ? `${diagnosisData.botanical_host.confidence_percent}% Species ID`
                            : 'Classification Unavailable'}
                        </strong>
                      )}
                    </div>
                    <span className="text-[10px] text-slate-400 dark:text-slate-500">
                      {diagnosisData.confidence != null
                        ? t('softmaxProb')
                        : diagnosisData.status === 'uncertain'
                        ? 'Disease diagnosis withheld pending species verification'
                        : 'Disease classifier unsupported for this species'}
                    </span>
                  </div>

                  {/* Card 2: Lesion Surface Area */}
                  <div className="p-3.5 sm:p-4 rounded-xl bg-slate-50 dark:bg-slate-850 border border-slate-200 dark:border-slate-800 flex flex-col justify-between shadow-xs">
                    <div className="flex items-center justify-between">
                      <span className="text-xs text-slate-500 dark:text-slate-400 font-semibold">{t('statLesion')}</span>
                      <span className="text-xs">🍂</span>
                    </div>
                    <div className="my-2">
                      {diagnosisData.affected_area_pct !== null && diagnosisData.affected_area_pct !== undefined ? (
                        <>
                          <strong className="text-2xl font-black font-mono text-slate-900 dark:text-white tracking-tight">
                            {diagnosisData.affected_area_pct}%
                          </strong>
                          <div className="w-full bg-slate-200 dark:bg-slate-800 h-1.5 rounded-full overflow-hidden mt-1.5">
                            <div
                              className="bg-emerald-500 h-full rounded-full transition-all duration-500"
                              style={{ width: `${Math.max(4, diagnosisData.affected_area_pct)}%` }}
                            />
                          </div>
                        </>
                      ) : (
                        <p className="text-xs font-semibold text-amber-700 dark:text-amber-400">
                          {diagnosisData.lesion_metrics?.affected_area_note || 'Affected area could not be estimated reliably.'}
                        </p>
                      )}
                    </div>
                    <span className="text-[10px] text-slate-400 dark:text-slate-500">{t('hsvNecrosisArea')}</span>
                  </div>

                  {/* Card 3: Condition Severity Badge */}
                  <div className="p-3.5 sm:p-4 rounded-xl bg-slate-50 dark:bg-slate-850 border border-slate-200 dark:border-slate-800 flex flex-col justify-between shadow-xs">
                    <div className="flex items-center justify-between">
                      <span className="text-xs text-slate-500 dark:text-slate-400 font-semibold">{t('statSeverity')}</span>
                      <span className="text-xs">⚠️</span>
                    </div>
                    <div className="my-2">
                      <span className={`inline-block px-2.5 py-1 rounded-md text-xs sm:text-sm font-extrabold uppercase tracking-wider ${
                        diagnosisData.severity === 'Critical'
                          ? 'bg-rose-100 dark:bg-rose-950/80 text-rose-700 dark:text-rose-400 border border-rose-300 dark:border-rose-500/40'
                          : diagnosisData.severity === 'Moderate'
                          ? 'bg-amber-100 dark:bg-amber-950/80 text-amber-700 dark:text-amber-400 border border-amber-300 dark:border-amber-500/40'
                          : 'bg-emerald-100 dark:bg-emerald-950/80 text-emerald-700 dark:text-emerald-400 border border-emerald-300 dark:border-emerald-500/40'
                      }`}>
                        {getLocalizedSeverity(diagnosisData.severity, language)}
                      </span>
                    </div>
                    <span className="text-[10px] text-slate-400 dark:text-slate-500">{t('interventionUrgency')}</span>
                  </div>

                  {/* Card 4: Pathology Status */}
                  <div className="p-3.5 sm:p-4 rounded-xl bg-slate-50 dark:bg-slate-850 border border-slate-200 dark:border-slate-800 flex flex-col justify-between shadow-xs">
                    <div className="flex items-center justify-between">
                      <span className="text-xs text-slate-500 dark:text-slate-400 font-semibold">{t('tissueHealth')}</span>
                      <span className="text-xs">🍃</span>
                    </div>
                    <div className="my-2">
                      <span className={`inline-block px-2.5 py-1 rounded-md text-xs sm:text-sm font-extrabold ${
                        diagnosisData.status === 'Healthy'
                          ? 'bg-emerald-100 dark:bg-emerald-950/80 text-emerald-700 dark:text-emerald-400 border border-emerald-300 dark:border-emerald-500/40'
                          : 'bg-rose-100 dark:bg-rose-950/80 text-rose-700 dark:text-rose-400 border border-rose-300 dark:border-rose-500/40'
                      }`}>
                        {getLocalizedStatus(diagnosisData.status, language)}
                      </span>
                    </div>
                    <span className="text-[10px] text-slate-400 dark:text-slate-500 truncate">
                      {diagnosisData.status === 'Healthy' ? t('optimalCondition') : t('treatmentAdvised')}
                    </span>
                  </div>
                </div>

                {/* Disease Description vs Visual Observation (strictly separated) */}
                <div className="p-4 rounded-xl bg-slate-50 dark:bg-slate-850 border border-slate-200 dark:border-slate-800 space-y-1.5">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-slate-700 dark:text-slate-300 flex items-center gap-1.5">
                    <span>{isDiagnosticReportEligible(diagnosisData) ? '📖' : '👁️'}</span>{' '}
                    {isDiagnosticReportEligible(diagnosisData) ? 'Disease Description' : 'Visual Leaf & Symptom Observation (Not a Confirmed Diagnosis)'}
                  </h4>
                  <p className="text-xs sm:text-sm text-slate-700 dark:text-slate-300 leading-relaxed font-medium">
                    {isDiagnosticReportEligible(diagnosisData)
                      ? (diagnosisData.diagnosis_description || diagnosisData.description || 'Information unavailable')
                      : (diagnosisData.visual_analysis?.visible_characteristics || diagnosisData.description || 'Visual observation unavailable')}
                  </p>
                  {Array.isArray(diagnosisData.disease_candidates) && diagnosisData.disease_candidates.length > 1 && (
                    <div className="pt-1.5 flex flex-wrap gap-1.5 text-[11px]">
                      <span className="font-bold text-slate-500 dark:text-slate-400 mr-1">Differential Candidates:</span>
                      {diagnosisData.disease_candidates.slice(0, 4).map((dc, idx) => (
                        <span key={idx} className="px-2 py-0.5 rounded bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300">
                          {dc.disease}{dc.confidence != null ? ` (${Math.round(dc.confidence * 100)}%)` : ''}
                        </span>
                      ))}
                    </div>
                  )}
                </div>

                {/* Disease Region Visualizations (Leaf Mask, Lesion Mask, Contour Overlay) */}
                {(diagnosisData.contour_overlay || diagnosisData.images?.leaf_mask || diagnosisData.images?.lesion_mask) && (
                  <div className="p-4 rounded-xl bg-slate-50 dark:bg-slate-850 border border-slate-200 dark:border-slate-800 space-y-2.5">
                    <h4 className="text-xs font-bold uppercase tracking-wider text-slate-700 dark:text-slate-300 flex items-center gap-1.5">
                      <span>🖼️</span> Disease Region Visualization
                    </h4>
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-center text-[11px]">
                      {diagnosisData.images?.leaf_mask && (
                        <div className="p-2 rounded-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 space-y-1">
                          <img src={diagnosisData.images.leaf_mask} alt="Segmented leaf mask" className="w-full h-32 object-contain rounded" />
                          <span className="text-slate-500 dark:text-slate-400 font-semibold block">Leaf Mask</span>
                        </div>
                      )}
                      {diagnosisData.images?.lesion_mask && (
                        <div className="p-2 rounded-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 space-y-1">
                          <img src={diagnosisData.images.lesion_mask} alt="Suspected lesion mask" className="w-full h-32 object-contain rounded" />
                          <span className="text-slate-500 dark:text-slate-400 font-semibold block">Suspected Lesion Mask</span>
                        </div>
                      )}
                      {diagnosisData.contour_overlay && (
                        <div className="p-2 rounded-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 space-y-1">
                          <img
                            src={diagnosisData.contour_overlay.startsWith('data:') ? diagnosisData.contour_overlay : `data:image/jpeg;base64,${diagnosisData.contour_overlay}`}
                            alt="Lesion contour overlay"
                            className="w-full h-32 object-contain rounded"
                          />
                          <span className="text-slate-500 dark:text-slate-400 font-semibold block">Overlay Visualization</span>
                        </div>
                      )}
                    </div>
                  </div>
                )}

                {/* Visual Symptoms Observed (AI + OpenCV) */}
                <div className="p-4 rounded-xl bg-slate-50 dark:bg-slate-850 border border-slate-200 dark:border-slate-800 space-y-2">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-slate-700 dark:text-slate-300 flex items-center gap-1.5">
                    <span>🔍</span> {t('visualSymptomsTitle') || 'Visible Symptoms'}
                  </h4>
                  {diagnosisData.visual_symptoms?.description && (
                    <p className="text-xs sm:text-sm text-slate-700 dark:text-slate-300 leading-relaxed font-medium">
                      {diagnosisData.visual_symptoms.description}
                    </p>
                  )}
                  {(diagnosisData.visual_symptoms?.spot_color || diagnosisData.visual_symptoms?.distribution) && (
                    <div className="flex flex-wrap gap-2 text-[11px] text-slate-600 dark:text-slate-300">
                      {diagnosisData.visual_symptoms?.spot_color && diagnosisData.visual_symptoms.spot_color !== 'unspecified' && (
                        <span className="px-2 py-0.5 rounded bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700">
                          <strong>Color:</strong> {diagnosisData.visual_symptoms.spot_color}
                        </span>
                      )}
                      {diagnosisData.visual_symptoms?.distribution && diagnosisData.visual_symptoms.distribution !== 'unspecified' && (
                        <span className="px-2 py-0.5 rounded bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700">
                          <strong>Distribution:</strong> {diagnosisData.visual_symptoms.distribution}
                        </span>
                      )}
                    </div>
                  )}
                  {Array.isArray(diagnosisData.symptoms) && diagnosisData.symptoms.length > 0 ? (
                    <ul className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs text-slate-700 dark:text-slate-300">
                      {diagnosisData.symptoms.map((symp, sIdx) => (
                        <li key={sIdx} className="flex items-start gap-1.5">
                          <span className="text-emerald-500 font-bold">•</span>
                          <span>{symp}</span>
                        </li>
                      ))}
                    </ul>
                  ) : !diagnosisData.visual_symptoms?.description ? (
                    <p className="text-xs sm:text-sm text-slate-500 dark:text-slate-400">No prominent spot abnormalities detected.</p>
                  ) : null}
                </div>

                {/* Detailed Disease Description Summary & Supporting Evidence */}
                {(diagnosisData.final_description?.summary || (Array.isArray(diagnosisData.disease_analysis?.supporting_evidence) && diagnosisData.disease_analysis.supporting_evidence.length > 0)) && (
                  <div className="p-4 rounded-xl bg-slate-50 dark:bg-slate-850 border border-slate-200 dark:border-slate-800 space-y-2">
                    <h4 className="text-xs font-bold uppercase tracking-wider text-slate-700 dark:text-slate-300 flex items-center gap-1.5">
                      <span>📖</span> Detailed Disease Description &amp; Supporting Evidence
                    </h4>
                    {diagnosisData.final_description?.summary && (
                      <p className="text-xs sm:text-sm text-slate-700 dark:text-slate-300 leading-relaxed font-medium">
                        {diagnosisData.final_description.summary}
                      </p>
                    )}
                    {Array.isArray(diagnosisData.disease_analysis?.supporting_evidence) && diagnosisData.disease_analysis.supporting_evidence.length > 0 && (
                      <ul className="space-y-1 text-xs text-slate-600 dark:text-slate-300 pt-1">
                        {diagnosisData.disease_analysis.supporting_evidence.map((ev, eIdx) => (
                          <li key={eIdx} className="flex items-start gap-1.5">
                            <span className="text-emerald-500 font-bold">•</span>
                            <span>{ev}</span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                )}

                {/* Possible Conditions & Alternative Explanations */}
                <div className="p-4 rounded-xl bg-slate-50 dark:bg-slate-850 border border-slate-200 dark:border-slate-800 space-y-2">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-slate-700 dark:text-slate-300 flex items-center gap-1.5">
                    <span>🔬</span> Possible Disease Classification &amp; Differentials
                  </h4>
                  <p className="text-xs sm:text-sm text-slate-700 dark:text-slate-300 leading-relaxed font-medium">
                    {Array.isArray(diagnosisData.possible_conditions) && diagnosisData.possible_conditions.length > 0
                      ? diagnosisData.possible_conditions.join('; ')
                      : (diagnosisData.causes || 'Trained disease classification unavailable; verify symptoms with a plant pathologist.')}
                  </p>
                  {Array.isArray(diagnosisData.alternative_explanations) && diagnosisData.alternative_explanations.length > 0 && (
                    <p className="text-[11px] text-slate-500 dark:text-slate-400">
                      <strong>Alternative explanations:</strong> {diagnosisData.alternative_explanations.join('; ')}
                    </p>
                  )}
                  {Array.isArray(diagnosisData.final_description?.recommended_next_steps) && diagnosisData.final_description.recommended_next_steps.length > 0 && (
                    <div className="pt-2 border-t border-slate-200 dark:border-slate-800 space-y-1">
                      <span className="text-[11px] font-bold uppercase tracking-wider text-slate-600 dark:text-slate-300 block">
                        Recommended Next Steps
                      </span>
                      <ul className="space-y-1 text-xs text-slate-700 dark:text-slate-300">
                        {diagnosisData.final_description.recommended_next_steps.map((step, stIdx) => (
                          <li key={stIdx} className="flex items-start gap-1.5">
                            <span className="text-blue-500 font-bold">→</span>
                            <span>{step}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>

                {/* Disease Category, Transmission & Progression Details */}
                {diagnosisData.disease_info && (
                  <div className="p-4 rounded-xl bg-slate-50 dark:bg-slate-850 border border-slate-200 dark:border-slate-800 space-y-2 text-xs">
                    <h4 className="font-bold uppercase tracking-wider text-slate-700 dark:text-slate-300 flex items-center gap-1.5">
                      <span>🧬</span> Disease Profile, Transmission &amp; Progression
                    </h4>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-slate-700 dark:text-slate-300">
                      <p><strong>Category:</strong> {diagnosisData.disease_info.category || diagnosisData.disease_category || 'Unknown'}</p>
                      <p><strong>Plant Family:</strong> {diagnosisData.plant_family || 'Not available'}</p>
                      <p><strong>Environmental Conditions:</strong> {diagnosisData.disease_info.environmental_conditions}</p>
                      <p><strong>Transmission:</strong> {diagnosisData.disease_info.transmission}</p>
                      <p><strong>Disease Progression:</strong> {diagnosisData.disease_info.progression}</p>
                      <p><strong>Potential Crop Impact:</strong> {diagnosisData.disease_info.crop_impact}</p>
                    </div>
                  </div>
                )}

                {/* Immediate Actions (Disease-Specific) */}
                {Array.isArray(diagnosisData.treatment?.immediate_actions) && diagnosisData.treatment.immediate_actions.length > 0 && (
                  <div className="p-4 rounded-xl bg-amber-50/60 dark:bg-amber-950/20 border border-amber-200 dark:border-amber-800/40 space-y-2">
                    <h4 className="text-xs font-bold uppercase tracking-wider text-amber-800 dark:text-amber-300 flex items-center gap-1.5">
                      <span>⚡</span> Immediate Actions
                    </h4>
                    <ul className="space-y-1 text-xs text-slate-700 dark:text-slate-300">
                      {diagnosisData.treatment.immediate_actions.map((act, aIdx) => (
                        <li key={aIdx} className="flex items-start gap-1.5">
                          <span className="text-amber-600 font-bold">•</span>
                          <span>{act}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {/* Prevention Methods & Cultural Practices (all plant scans) */}
                <div className="p-4 rounded-xl bg-slate-50 dark:bg-slate-850 border border-slate-200 dark:border-slate-800 space-y-2">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-slate-700 dark:text-slate-300 flex items-center gap-1.5">
                    <span>🛡️</span> Prevention &amp; Cultural Management
                  </h4>
                  {Array.isArray(diagnosisData.treatment?.prevention || diagnosisData.prevention) && (diagnosisData.treatment?.prevention || diagnosisData.prevention).length > 0 ? (
                    <ul className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs text-slate-700 dark:text-slate-300">
                      {(diagnosisData.treatment?.prevention || diagnosisData.prevention).map((prev, pIdx) => (
                        <li key={pIdx} className="flex items-start gap-1.5">
                          <span className="text-blue-500 font-bold">•</span>
                          <span>{prev}</span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="text-xs sm:text-sm text-slate-700 dark:text-slate-300 leading-relaxed font-medium">
                      {diagnosisData.cultural_remedy || (Array.isArray(diagnosisData.cultural_management) && diagnosisData.cultural_management.length > 0 ? diagnosisData.cultural_management.join('; ') : 'Maintain root-zone watering and clean canopy ventilation.')}
                    </p>
                  )}
                </div>

                {/* Chemical Fungicides & Dilution Rates Table (Strictly Safety Gated on Verified Diagnosis) */}
                {isDiagnosticReportEligible(diagnosisData) && diagnosisData.chemical_treatments_allowed !== false && diagnosisData.status !== 'Healthy' && diagnosisData.status !== 'uncertain' && !diagnosisData.unsupported && diagnosisData.confidence >= 65 && (diagnosisData.active_ingredients?.length > 0 || diagnosisData.chemical_remedies?.length > 0) ? (
                  <div className="space-y-3">
                    <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                      {t('treatmentChemical')}
                    </h4>
                    <p className="text-xs sm:text-sm text-slate-700 dark:text-slate-300 leading-relaxed font-medium">{diagnosisData.chemical_overview}</p>

                    <div className="overflow-x-auto rounded-xl border border-slate-200 dark:border-slate-800 shadow-xs">
                      <table className="w-full text-left text-xs min-w-[520px]">
                        <thead className="bg-slate-100 dark:bg-slate-850 text-slate-600 dark:text-slate-400 uppercase text-[10px] border-b border-slate-200 dark:border-slate-800">
                          <tr>
                            <th className="p-3 font-bold">{t('thActiveIngredient')}</th>
                            <th className="p-3 font-bold">{t('thModeFrac')}</th>
                            <th className="p-3 font-bold">{t('dosageKnapsack')}</th>
                            <th className="p-3 font-bold">{t('thPhi')}</th>
                            <th className="p-3 font-bold">{t('thRei')}</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-200 dark:divide-slate-800/80 bg-white dark:bg-slate-900/60">
                          {(diagnosisData.active_ingredients?.length ? diagnosisData.active_ingredients : diagnosisData.chemical_remedies)?.map((chem, idx) => (
                            <tr key={idx} className="hover:bg-slate-50 dark:hover:bg-slate-850/50">
                              <td className="p-3">
                                <strong className="text-slate-900 dark:text-white block font-bold">{chem.name}</strong>
                                <span className="text-[11px] text-slate-500 dark:text-slate-400">{chem.role}</span>
                              </td>
                              <td className="p-3 font-semibold text-emerald-600 dark:text-emerald-400">{chem.frac_group}</td>
                              <td className="p-3 text-slate-800 dark:text-slate-200 font-bold">{chem.dosage_knapsack}</td>
                              <td className="p-3 text-slate-600 dark:text-slate-300 font-medium">{chem.phi}</td>
                              <td className="p-3 text-slate-600 dark:text-slate-300 font-medium">{chem.rei}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>

                    {/* Tank Mix Recommendation with Smart Chemical Calculator Button */}
                    <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-slate-850 border border-slate-200 dark:border-slate-750 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs sm:text-sm">
                      <div className="flex items-start gap-2.5">
                        <span className="text-xl">🧪</span>
                        <div>
                          <strong className="text-slate-900 dark:text-white block font-bold mb-0.5">{t('tankMixTitle')}:</strong>
                          <span className="text-slate-700 dark:text-slate-300 leading-relaxed">{diagnosisData.tank_mix}</span>
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => setIsSprayCalcOpen(true)}
                        className="min-h-[44px] px-3.5 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white font-bold text-xs inline-flex items-center justify-center gap-1.5 shadow-sm active:scale-95 transition-all cursor-pointer flex-shrink-0"
                      >
                        <Calculator className="w-4 h-4" />
                        <span>{t('calcTankDosage')}</span>
                      </button>
                    </div>
                  </div>
                ) : diagnosisData.status === 'Healthy' || diagnosisData.is_healthy ? (
                  <div className="p-4 rounded-xl bg-emerald-50 dark:bg-emerald-950/30 border border-emerald-300 dark:border-emerald-700/50 text-xs text-emerald-900 dark:text-emerald-200 space-y-1.5">
                    <div className="flex items-center gap-2 font-bold">
                      <span className="text-base">🌿</span>
                      <span>Optimal Plant Health — No Chemical Spray Required</span>
                    </div>
                    <p className="leading-relaxed">
                      {diagnosisData.chemical_notice || 'Foliage appears healthy with no infectious disease lesions detected. Continue routine irrigation and organic nutrition.'}
                    </p>
                  </div>
                ) : (
                  <div className="p-4 rounded-xl bg-slate-100 dark:bg-slate-850 border border-slate-300 dark:border-slate-700 text-xs text-slate-700 dark:text-slate-300 space-y-2">
                    <div className="flex items-center gap-2 font-bold text-slate-900 dark:text-white">
                      <span className="text-base">🛡️</span>
                      <span>
                        {diagnosisData.status !== 'uncertain' && diagnosisData.diagnosis_performed && diagnosisData.prescription_available === false
                          ? 'Agronomic Chemical Advisory — Consult KVK / Label'
                          : t('chemicalSuppressedTitle')}
                      </span>
                    </div>
                    <p className="leading-relaxed">
                      {diagnosisData.chemical_notice || 'Specific chemical treatment requires verification with a qualified agricultural expert and local product-label guidance.'}
                    </p>
                    <button
                      type="button"
                      onClick={() => setIsSprayCalcOpen(true)}
                      className="mt-1 px-3 py-1.5 rounded-lg bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-emerald-700 dark:text-emerald-400 font-bold text-[11px] inline-flex items-center gap-1.5 cursor-pointer"
                    >
                      <Calculator className="w-3.5 h-3.5" /> Open Manual Label Chemical Calculator
                    </button>
                  </div>
                )}

                {calculatorResult?.valid && (
                  <div className="p-3.5 rounded-xl bg-blue-50 dark:bg-blue-950/30 border border-blue-200 dark:border-blue-800 text-xs text-blue-900 dark:text-blue-200 flex items-center justify-between flex-wrap gap-2">
                    <span>
                      <strong>Saved Spray Calculation:</strong> {calculatorResult.productName} — <strong>{calculatorResult.totalProductDisplay}</strong> for {calculatorResult.fieldArea} {calculatorResult.areaUnit} ({calculatorResult.areaHectares} ha){calculatorResult.tankLoads != null ? ` across ${calculatorResult.tankLoads} tanks` : ''}.
                    </span>
                    <button type="button" onClick={() => setIsSprayCalcOpen(true)} className="font-bold underline cursor-pointer">Edit</button>
                  </div>
                )}

                {/* Spraying Schedule (if chemicals allowed) */}
                {isDiagnosticReportEligible(diagnosisData) && diagnosisData.spraying_schedule && diagnosisData.chemical_treatments_allowed !== false && diagnosisData.confidence >= 60 && (
                  <div className="space-y-3">
                    <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                      {t('secSchedule')}
                    </h4>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs sm:text-sm">
                      <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-slate-850 border border-slate-200 dark:border-slate-800">
                        <strong className="text-slate-800 dark:text-slate-200 block mb-1 font-bold">⏱️ {t('appWindow')}</strong>
                        <span className="text-slate-600 dark:text-slate-400 leading-relaxed">{diagnosisData.spraying_schedule.frequency}</span>
                      </div>
                      <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-slate-850 border border-slate-200 dark:border-slate-800">
                        <strong className="text-slate-800 dark:text-slate-200 block mb-1 font-bold">🛡️ {t('resistanceStewardship')}</strong>
                        <span className="text-slate-600 dark:text-slate-400 leading-relaxed">{diagnosisData.spraying_schedule.resistance_stewardship || t('rotateFracDefault')}</span>
                      </div>
                    </div>
                  </div>
                )}

                {/* Cultural, Organic & Biological Recommendations */}
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div className="p-4 rounded-xl bg-slate-50 dark:bg-slate-850 border border-slate-200 dark:border-slate-800 space-y-1.5 text-xs sm:text-sm">
                    <strong className="text-emerald-700 dark:text-emerald-400 block font-bold">🌱 {t('treatmentOrganic')}</strong>
                    <p className="text-slate-700 dark:text-slate-300 leading-relaxed">
                      {(Array.isArray(diagnosisData.treatment?.biological) && diagnosisData.treatment.biological.length > 0)
                        ? diagnosisData.treatment.biological.join('; ')
                        : (diagnosisData.organic_remedy || 'Prioritize biological sanitation and local agricultural extension guidance.')}
                    </p>
                  </div>
                  <div className="p-4 rounded-xl bg-slate-50 dark:bg-slate-850 border border-slate-200 dark:border-slate-800 space-y-1.5 text-xs sm:text-sm">
                    <strong className="text-blue-700 dark:text-blue-400 block font-bold">🚜 {t('culturalSanitation')}</strong>
                    <p className="text-slate-700 dark:text-slate-300 leading-relaxed">{diagnosisData.cultural_remedy || (Array.isArray(diagnosisData.treatment?.prevention) ? diagnosisData.treatment.prevention.join('; ') : 'Prune diseased foliage and sterilize tools.')}</p>
                  </div>
                </div>

                {/* Recovery & Follow-up Guidance */}
                {diagnosisData.treatment?.follow_up && (
                  <div className="p-4 rounded-xl bg-slate-50 dark:bg-slate-850 border border-slate-200 dark:border-slate-800 space-y-2 text-xs">
                    <h4 className="font-bold uppercase tracking-wider text-slate-700 dark:text-slate-300 flex items-center gap-1.5">
                      <span>📈</span> Recovery &amp; Follow-up Monitoring
                    </h4>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-slate-700 dark:text-slate-300">
                      <p><strong>Monitoring Schedule:</strong> {diagnosisData.treatment.follow_up.monitoring_schedule}</p>
                      <p><strong>When to Recheck:</strong> {diagnosisData.treatment.follow_up.when_to_recheck}</p>
                      <p><strong>Signs of Improvement:</strong> {diagnosisData.treatment.follow_up.signs_of_improvement}</p>
                      <p><strong>Signs of Worsening:</strong> {diagnosisData.treatment.follow_up.signs_of_worsening}</p>
                    </div>
                    <p className="text-[11px] text-slate-500 dark:text-slate-400">
                      <strong>Expert Escalation:</strong> {diagnosisData.treatment.follow_up.expert_intervention}
                    </p>
                  </div>
                )}

                {/* Find Nearby Agricultural Service Centers (Permission-Gated & Non-Fabricated) */}
                <div id="nearbyCentersAnchor">
                  <NearbyShopsCard diagnosisData={diagnosisData} onCentersRetrieved={setNearbyCenters} />
                </div>

                {Array.isArray(diagnosisData.sources) && diagnosisData.sources.length > 0 && (
                  <p className="text-[11px] text-slate-500 dark:text-slate-400">
                    <strong>Agricultural Guidance Sources:</strong> {diagnosisData.sources.join(' • ')}
                  </p>
                )}

                </>)}

              </div>

            )}

          </section>
        </main>
      </div>
      ) : (
        /* Home Landing Page - Complete Modern AgriTech SaaS Homepage */
        <HomePage
          onOpenStudio={handleOpenStudio}
          onOpenGuide={() => setIsGuideOpen(true)}
          onOpenAssistant={() => {
            const fab = document.querySelector('[aria-label="Open Krishi Sakha AI Assistant"]');
            if (fab) fab.click();
          }}
          onOpenDashboard={() => setIsDashboardOpen(true)}
          onOpenAuth={() => setIsAuthOpen(true)}
        />
      )}

      {/* Footer */}
      <Footer
        onOpenAbout={handleOpenAbout}
        onOpenTeam={() => setIsTeamOpen(true)}
        onOpenGuide={() => setIsGuideOpen(true)}
        onGoHome={handleBackToHome}
        onOpenStudio={handleOpenStudio}
      />

      {/* Modals */}
      <AboutModal isOpen={isAboutOpen} onClose={() => setIsAboutOpen(false)} />
      <TeamModal isOpen={isTeamOpen} onClose={() => setIsTeamOpen(false)} />
      <DiseaseGuideModal isOpen={isGuideOpen} onClose={() => setIsGuideOpen(false)} />
      <DiseaseDetailModal
        disease={selectedDiseaseGuide}
        isOpen={!!selectedDiseaseGuide}
        onClose={() => setSelectedDiseaseGuide(null)}
        onLoadSample={(presetKey) => handleSelectPreset(presetKey)}
      />
      <SprayCalculator
        isOpen={isSprayCalcOpen}
        onClose={() => setIsSprayCalcOpen(false)}
        diagnosisData={diagnosisData}
        onCalculationChange={setCalculatorResult}
        userProfile={userProfile}
        authToken={token}
        onSavePreferences={isAuthenticated ? updateProfile : null}
      />
      <ScanHistoryModal
        isOpen={isHistoryOpen}
        onClose={() => setIsHistoryOpen(false)}
        onSelectScan={handleSelectPastScan}
        currentScan={diagnosisData}
      />
      <AuthModal
        isOpen={isAuthOpen}
        onClose={() => setIsAuthOpen(false)}
        onOpenDashboard={() => setIsDashboardOpen(true)}
      />
      <DashboardModal
        isOpen={isDashboardOpen}
        onClose={() => setIsDashboardOpen(false)}
        onOpenScanHistory={() => setIsHistoryOpen(true)}
      />

      {/* Toast Notification */}
      {toastMessage && (
        <div className="fixed bottom-24 right-6 z-50 bg-slate-900 border border-emerald-500/40 text-emerald-300 text-xs font-semibold px-4 py-2.5 rounded-xl shadow-2xl animate-fade-in flex items-center gap-2">
          <Sparkles className="w-4 h-4 text-emerald-400" />
          <span>{toastMessage}</span>
        </div>
      )}

      {/* Mobile-Friendly Bottom Sticky Action Bar (Single-Handed Field Operation) */}
      <div className="lg:hidden fixed bottom-0 inset-x-0 z-40 bg-white/95 dark:bg-slate-900/95 backdrop-blur-xl border-t border-slate-200 dark:border-slate-800 shadow-[0_-4px_20px_rgba(0,0,0,0.15)] px-3 py-2 pb-[max(0.6rem,env(safe-area-inset-bottom))] flex items-center justify-around gap-2">
        {/* Camera Quick Button */}
        <button
          type="button"
          onClick={() => {
            setActiveTab('camera');
            document.getElementById('diagnosticStudio')?.scrollIntoView({ behavior: 'smooth' });
          }}
          className={`flex-1 min-h-[48px] py-1.5 px-2 rounded-xl flex flex-col items-center justify-center gap-1 active:scale-95 transition-all text-xs font-bold cursor-pointer ${
            activeTab === 'camera'
              ? 'bg-emerald-50 dark:bg-emerald-950/70 text-emerald-600 dark:text-emerald-400 border border-emerald-500/40'
              : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
          }`}
          aria-label={t('mobileBarCamera')}
        >
          <Camera className="w-5 h-5" />
          <span className="text-[11px] leading-none">{t('mobileBarCamera')}</span>
        </button>

        {/* Upload / Native Snap Button */}
        <button
          type="button"
          onClick={() => {
            setActiveTab('upload');
            fileInputRef.current?.click();
          }}
          className={`flex-1 min-h-[48px] py-1.5 px-2 rounded-xl flex flex-col items-center justify-center gap-1 active:scale-95 transition-all text-xs font-bold cursor-pointer ${
            activeTab === 'upload' && !selectedFile
              ? 'bg-emerald-50 dark:bg-emerald-950/70 text-emerald-600 dark:text-emerald-400 border border-emerald-500/40'
              : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
          }`}
          aria-label={t('mobileBarUpload')}
        >
          <Upload className="w-5 h-5" />
          <span className="text-[11px] leading-none">{t('mobileBarUpload')}</span>
        </button>

        {/* Primary Action Button: Analyze Leaf */}
        <button
          type="button"
          disabled={!selectedFile || isLoading}
          onClick={handleAnalyze}
          className={`flex-[1.4] min-h-[48px] py-1.5 px-3 rounded-full flex items-center justify-center gap-1.5 active:scale-95 transition-all text-xs font-extrabold cursor-pointer ${
            selectedFile && !isLoading
              ? 'bg-emerald-600 hover:bg-emerald-500 text-white shadow-md'
              : 'bg-slate-100 dark:bg-slate-800 text-slate-400 dark:text-slate-500 border border-slate-200 dark:border-slate-700 cursor-not-allowed opacity-60'
          }`}
          aria-label={t('mobileBarAnalyze')}
        >
          <Play className="w-4 h-4 fill-current flex-shrink-0" />
          <span className="truncate">{isLoading ? t('analyzing') : t('mobileBarAnalyze')}</span>
        </button>

        {/* Krishi Sakha Assistant Button */}
        <button
          type="button"
          onClick={() => {
            const fab = document.querySelector('[aria-label="Open Krishi Sakha AI Assistant"]');
            if (fab) fab.click();
          }}
          className="flex-1 min-h-[48px] py-1.5 px-2 rounded-xl flex flex-col items-center justify-center gap-1 active:scale-95 transition-all text-xs font-bold text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white cursor-pointer"
          aria-label={t('mobileBarSakha')}
        >
          <span className="text-base leading-none">🤖</span>
          <span className="text-[11px] leading-none">{t('mobileBarSakha')}</span>
        </button>
      </div>

      {/* Persistent Floating AI Copilot (Monica / Amazon Rufus Style) */}
      <FloraCopilot diagnosisData={diagnosisData} currentLanguage={language} />
    </div>
  );
}
