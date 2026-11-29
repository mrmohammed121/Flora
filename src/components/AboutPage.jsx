import React, { useEffect } from 'react';
import {
  ArrowLeft,
  ExternalLink,
  Target,
  Cpu,
  Activity,
  Camera,
  CheckCircle2,
  ShieldCheck,
  Zap,
  Globe,
  Sparkles,
  Bot,
  Layers,
  Award,
  Leaf,
  Share2
} from 'lucide-react';
import { useLanguage } from '../context/LanguageContext';

export default function AboutPage({ onBackToHome, onOpenGuide, onOpenAssistant }) {
  const { t, language } = useLanguage();

  useEffect(() => {
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }, []);

  const handleShare = () => {
    if (navigator.share) {
      navigator.share({
        title: 'About FloraScan AI & Krishi Sakha',
        text: 'Learn about FloraScan AI - visual pathology AI & agronomic prescription studio.',
        url: window.location.href
      }).catch(() => {});
    } else {
      navigator.clipboard.writeText(window.location.href);
      alert('Link copied to clipboard!');
    }
  };

  return (
    <div className="min-h-screen bg-[#f8fafc] dark:bg-slate-950 text-slate-800 dark:text-slate-100 transition-colors duration-300">
      {/* Top Header / Breadcrumb Bar */}
      <div className="sticky top-16 sm:top-20 z-40 bg-white/90 dark:bg-slate-900/90 backdrop-blur-md border-b border-slate-200 dark:border-slate-800 py-3.5 px-4 sm:px-6 md:px-8 lg:px-12 xl:px-14">
        <div className="max-w-[1260px] w-full mx-auto flex items-center justify-between">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={onBackToHome}
              className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-300 font-semibold text-xs sm:text-sm cursor-pointer transition-colors border border-slate-250 dark:border-slate-700"
            >
              <ArrowLeft className="w-4 h-4" />
              <span>Back to Diagnostic Studio</span>
            </button>
            <span className="hidden sm:inline text-xs text-slate-400">/</span>
            <span className="hidden sm:inline text-xs font-semibold text-slate-500 dark:text-slate-400">
              About Us & Platform Architecture
            </span>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handleShare}
              className="p-2 rounded-xl text-slate-500 hover:text-slate-800 dark:text-slate-400 dark:hover:text-white bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 transition-colors cursor-pointer border border-slate-200 dark:border-slate-700"
              title="Share page"
              aria-label="Share page"
            >
              <Share2 className="w-4 h-4" />
            </button>
            <a
              href="/about.html"
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold text-emerald-700 dark:text-emerald-400 bg-emerald-50 dark:bg-emerald-950/60 hover:bg-emerald-100 dark:hover:bg-emerald-900/60 transition-colors border border-emerald-200 dark:border-emerald-800"
              title="Open in standalone tab"
            >
              <ExternalLink className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">Open in New Tab</span>
            </a>
          </div>
        </div>
      </div>

      {/* Main Container */}
      <main className="max-w-[1260px] w-full mx-auto px-4 sm:px-6 md:px-8 lg:px-12 xl:px-14 py-16 sm:py-20 lg:py-24 space-y-16 sm:space-y-20 lg:space-y-24">
        {/* Hero Section */}
        <div className="text-center space-y-4">
          <div className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full bg-emerald-100/80 dark:bg-emerald-950/80 border border-emerald-300 dark:border-emerald-700/60 text-emerald-800 dark:text-emerald-300 text-xs font-bold tracking-wide uppercase">
            <Leaf className="w-3.5 h-3.5" />
            <span>Precision Foliar Pathology & Agritech Intelligence</span>
          </div>

          <h1 className="text-3xl sm:text-5xl font-extrabold tracking-tight text-slate-900 dark:text-white">
            About <span className="bg-gradient-to-r from-emerald-600 to-teal-500 dark:from-emerald-400 dark:to-teal-300 bg-clip-text text-transparent">FloraScan AI</span> & Krishi Sakha
          </h1>

          <p className="max-w-3xl mx-auto text-base sm:text-lg text-slate-600 dark:text-slate-300 leading-relaxed font-normal">
            Bridging the divide between cutting-edge computational plant pathology and smallholder agricultural fields with instant leaf diagnosis, OpenCV lesion quantification, and certified fungicide stewardship.
          </p>

          <div className="flex flex-wrap items-center justify-center gap-2 pt-2 text-xs font-semibold">
            <span className="px-3 py-1 rounded-full bg-slate-200/80 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
              ⚡ MobileNetV2 &lt; 200ms
            </span>
            <span className="px-3 py-1 rounded-full bg-slate-200/80 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
              🔬 OpenCV 4.x HSV Necrosis Area
            </span>
            <span className="px-3 py-1 rounded-full bg-slate-200/80 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
              🛡️ FRAC Stewardship Certified
            </span>
            <span className="px-3 py-1 rounded-full bg-slate-200/80 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
              🌐 English • ಕನ್ನಡ • हिंदी
            </span>
          </div>
        </div>

        {/* Mission Statement Banner */}
        <section className="relative overflow-hidden p-6 sm:p-8 rounded-3xl bg-gradient-to-br from-emerald-950 via-slate-900 to-slate-950 border border-emerald-500/30 text-white shadow-xl">
          <div className="absolute -top-16 -right-16 w-48 h-48 bg-emerald-500/10 rounded-full blur-3xl pointer-events-none"></div>
          <div className="relative flex flex-col sm:flex-row items-start gap-5">
            <div className="p-3.5 rounded-2xl bg-emerald-500/20 text-emerald-300 border border-emerald-400/30 flex-shrink-0">
              <Target className="w-8 h-8" />
            </div>
            <div className="space-y-2">
              <span className="text-xs font-extrabold uppercase tracking-widest text-emerald-400">
                Core Mission & Purpose
              </span>
              <h2 className="text-xl sm:text-2xl font-bold text-white tracking-tight">
                Empowering Agricultural Resilience Across Indian & Global Farms
              </h2>
              <p className="text-slate-300 text-sm sm:text-base leading-relaxed">
                FloraScan AI was built to solve a critical agricultural challenge: fungal and bacterial pathogens can devastate up to 40% of crop yields when visual symptoms are misdiagnosed or treated with incorrect single-site chemicals. By combining instant deep learning inference with automated botanical host gating and digital lesion area percentage calculation, FloraScan equips growers with verified organic remedies, chemical tank mixes, and precise safety intervals.
              </p>
            </div>
          </div>
        </section>

        {/* Technical Specifications Table */}
        <section className="space-y-4">
          <h2 className="text-xl sm:text-2xl font-bold text-slate-900 dark:text-white tracking-tight">
            Technical & Agronomic Specifications
          </h2>

          <div className="overflow-x-auto rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-sm">
            <table className="w-full text-left text-xs sm:text-sm">
              <thead className="bg-slate-100 dark:bg-slate-800/80 text-slate-700 dark:text-slate-300 font-bold border-b border-slate-200 dark:border-slate-800">
                <tr>
                  <th className="py-3.5 px-4 sm:px-6">Component</th>
                  <th className="py-3.5 px-4 sm:px-6">Specification</th>
                  <th className="py-3.5 px-4 sm:px-6">Purpose</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800 text-slate-600 dark:text-slate-300">
                <tr>
                  <td className="py-3 px-4 sm:px-6 font-semibold text-slate-900 dark:text-white">Deep Learning Model</td>
                  <td className="py-3 px-4 sm:px-6">MobileNetV2 (17 Botanical Classes)</td>
                  <td className="py-3 px-4 sm:px-6">High-speed edge foliar feature extraction</td>
                </tr>
                <tr>
                  <td className="py-3 px-4 sm:px-6 font-semibold text-slate-900 dark:text-white">Computer Vision</td>
                  <td className="py-3 px-4 sm:px-6">OpenCV 4.x HSV Color Segmentation</td>
                  <td className="py-3 px-4 sm:px-6">Lesion surface area percentage quantification</td>
                </tr>
                <tr>
                  <td className="py-3 px-4 sm:px-6 font-semibold text-slate-900 dark:text-white">Backend Server</td>
                  <td className="py-3 px-4 sm:px-6">Python 3.14 Flask API Engine</td>
                  <td className="py-3 px-4 sm:px-6">Inference orchestration, token auth, and agronomy advice</td>
                </tr>
                <tr>
                  <td className="py-3 px-4 sm:px-6 font-semibold text-slate-900 dark:text-white">Database Engine</td>
                  <td className="py-3 px-4 sm:px-6">Resilient Neon PostgreSQL + SQLite Fallback</td>
                  <td className="py-3 px-4 sm:px-6">Cloud scan history, farmer profiles, and saved advice</td>
                </tr>
                <tr>
                  <td className="py-3 px-4 sm:px-6 font-semibold text-slate-900 dark:text-white">Frontend Framework</td>
                  <td className="py-3 px-4 sm:px-6">React 18 + Vite 5 + Tailwind CSS</td>
                  <td className="py-3 px-4 sm:px-6">Responsive, PWA-ready diagnostic studio</td>
                </tr>
                <tr>
                  <td className="py-3 px-4 sm:px-6 font-semibold text-slate-900 dark:text-white">Security & Cryptography</td>
                  <td className="py-3 px-4 sm:px-6">PBKDF2-HMAC-SHA256 & HS256 JWT</td>
                  <td className="py-3 px-4 sm:px-6">Secure farmer identity and data isolation</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>

        {/* Bottom Call to Action Section */}
        <section className="p-8 sm:p-12 rounded-3xl bg-slate-100 dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-center space-y-5">
          <div className="w-14 h-14 rounded-2xl bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 flex items-center justify-center mx-auto text-2xl font-bold">
            🌿
          </div>
          <h2 className="text-2xl sm:text-3xl font-extrabold text-slate-900 dark:text-white tracking-tight">
            Ready to Analyze a Crop Leaf?
          </h2>
          <p className="max-w-xl mx-auto text-sm sm:text-base text-slate-600 dark:text-slate-400">
            Open the diagnostic studio to snap a live camera leaf photo, upload a foliar specimen, or consult with our Krishi Sakha agricultural advisor.
          </p>
          <div className="flex flex-wrap items-center justify-center gap-4 pt-2">
            <button
              type="button"
              onClick={onBackToHome}
              className="inline-flex items-center gap-2 px-6 py-3 rounded-full bg-emerald-600 hover:bg-emerald-500 text-white font-bold text-sm shadow-lg shadow-emerald-600/30 hover:-translate-y-0.5 active:translate-y-0 active:scale-95 transition-all cursor-pointer"
            >
              <Camera className="w-4 h-4 text-white" />
              <span>Open Diagnostic Studio</span>
            </button>
            {onOpenAssistant && (
              <button
                type="button"
                onClick={onOpenAssistant}
                className="inline-flex items-center gap-2 px-6 py-3 rounded-full bg-slate-200 hover:bg-slate-300 dark:bg-slate-800 dark:hover:bg-slate-700 text-slate-800 dark:text-slate-200 font-semibold text-sm transition-colors cursor-pointer border border-slate-300 dark:border-slate-700"
              >
                <Bot className="w-4 h-4 text-emerald-500" />
                <span>Ask Krishi Sakha AI</span>
              </button>
            )}
          </div>
        </section>
      </main>
    </div>
  );
}

