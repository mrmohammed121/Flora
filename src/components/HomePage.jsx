import React, { useState } from 'react';
import {
  Camera,
  Sparkles,
  ArrowRight,
  ShieldCheck,
  TrendingUp,
  CloudRain,
  Bot,
  BookOpen,
  Sprout,
  Users,
  Compass,
  Zap,
  Award,
  ChevronRight,
  Activity,
  Layers,
  Thermometer,
  Droplets,
  HeartHandshake,
  FlaskConical,
  HelpCircle,
  ChevronDown,
  ChevronUp
} from 'lucide-react';
import { HeroParticles } from './HeroAnimation';
import { useLanguage } from '../context/LanguageContext';
import { getLocalizedDiseases } from '../locales/diseaseTranslations';
import { getLocalizedFaqs } from '../data/faqData';

export default function HomePage({
  onOpenStudio,
  onOpenGuide,
  onOpenAssistant,
  onOpenDashboard,
  onOpenAuth
}) {
  const { t, language } = useLanguage();
  const diseases = getLocalizedDiseases(language);
  const faqs = getLocalizedFaqs(language);
  const [openFaq, setOpenFaq] = useState(null);

  const toggleFaq = (idx) => {
    setOpenFaq(openFaq === idx ? null : idx);
  };

  return (
    <div className="w-full flex flex-col font-sans">
      {/* 1. Full-Screen Agricultural Hero Section (AgroBloom Inspired) */}
      <section id="heroSection" className="relative w-full min-h-screen min-h-[100dvh] -mt-[72px] sm:-mt-[80px] lg:-mt-[84px] pt-[72px] sm:pt-[80px] lg:pt-[84px] overflow-hidden flex flex-col justify-center items-center text-center">
        {/* Cinematic Agricultural Hero Background Video (Ultra-HD 1080p, Watermark-Free) */}
        <video
          autoPlay
          loop
          muted
          playsInline
          poster="/videos/agro-hero-ultra-hd-poster.jpg"
          className="absolute inset-0 w-full h-full object-cover pointer-events-none"
        >
          <source src="/videos/agro-hero-ultra-hd.mp4?v=3" type="video/mp4" />
        </video>
        {/* Balanced Contrast Overlay to preserve video clarity while highlighting actions */}
        <div className="absolute inset-0 bg-gradient-to-b from-black/25 via-black/10 to-black/55 pointer-events-none" />
        <HeroParticles />

        {/* Center Content: Brand Heading & Action Buttons */}
        <div className="relative z-10 max-w-5xl mx-auto px-4 py-8 flex flex-col items-center justify-center">
          <h1 className="text-5xl sm:text-7xl md:text-8xl lg:text-[6.5rem] xl:text-[7.5rem] font-black tracking-tighter text-white mb-4 sm:mb-5 font-heading drop-shadow-[0_6px_32px_rgba(0,0,0,0.8)] select-none leading-none">
            FloraScan <span className="text-[#bef264]">AI</span>
          </h1>

          {/* Action Points: Scan • Detect • Analyze */}
          <div className="inline-flex items-center gap-3 sm:gap-5 px-4 sm:px-6 py-1.5 sm:py-2 rounded-full bg-black/40 backdrop-blur-md border border-white/15 text-xs sm:text-sm text-slate-100 font-semibold tracking-wide mb-6 sm:mb-7 shadow-lg select-none">
            <span className="flex items-center gap-1.5">
              <span className="w-1.5 h-1.5 rounded-full bg-[#bef264] shadow-[0_0_8px_#bef264]" />
              <span>{t('actionScan', 'Scan')}</span>
            </span>
            <span className="text-white/30">•</span>
            <span className="flex items-center gap-1.5">
              <span className="w-1.5 h-1.5 rounded-full bg-[#bef264] shadow-[0_0_8px_#bef264]" />
              <span>{t('actionDetect', 'Detect')}</span>
            </span>
            <span className="text-white/30">•</span>
            <span className="flex items-center gap-1.5">
              <span className="w-1.5 h-1.5 rounded-full bg-[#bef264] shadow-[0_0_8px_#bef264]" />
              <span>{t('actionAnalyze', 'Analyze')}</span>
            </span>
          </div>

          {/* Action Buttons: Normal Balanced Size ("Get Started →" and "Learn More") */}
          <div className="flex flex-wrap items-center justify-center gap-3.5 sm:gap-4">
            <button
              type="button"
              id="heroScanNowBtn"
              onClick={onOpenStudio}
              className="inline-flex items-center gap-2.5 px-6 sm:px-8 py-3 sm:py-3.5 rounded-full bg-[#bef264] hover:bg-[#a3e635] text-slate-950 font-bold text-sm sm:text-base shadow-xl shadow-lime-500/25 hover:shadow-lime-500/40 hover:-translate-y-0.5 active:translate-y-0 active:scale-95 transition-all cursor-pointer group"
            >
              <Camera className="w-4 h-4 sm:w-5 sm:h-5 text-slate-950" />
              <span>{t('getStartedBtn', 'Get Started')}</span>
              <span className="font-bold text-base sm:text-lg group-hover:translate-x-1 transition-transform">→</span>
            </button>

            <button
              type="button"
              onClick={() => {
                const el = document.getElementById('featuresSection');
                if (el) el.scrollIntoView({ behavior: 'smooth' });
                else onOpenGuide();
              }}
              className="inline-flex items-center gap-2 px-6 sm:px-8 py-3 sm:py-3.5 rounded-full bg-black/60 hover:bg-black/80 text-white font-semibold text-sm sm:text-base border border-white/20 backdrop-blur-md hover:-translate-y-0.5 active:translate-y-0 active:scale-95 transition-all cursor-pointer shadow-md"
            >
              <BookOpen className="w-4 h-4 sm:w-4.5 sm:h-4.5 text-emerald-400" />
              <span>{t('learnMoreBtn', 'Learn More')}</span>
            </button>
          </div>
        </div>
      </section>

      {/* 2. Precision AI Plant Disease Detection & Crop Health Diagnostics Section */}
      <section id="featuresSection" className="w-full max-w-[1320px] mx-auto px-4 sm:px-6 md:px-8 py-12 lg:py-16 scroll-mt-20">
        <div className="max-w-4xl mx-auto text-center space-y-4 mb-10 sm:mb-12">
          <h2 className="text-2xl sm:text-4xl font-extrabold tracking-tight text-slate-900 dark:text-white font-heading">
            {t('seoMainTitle', 'Precision AI Plant Disease Detection & Crop Health Diagnostics')}
          </h2>
          
          <p className="text-base sm:text-lg text-slate-600 dark:text-slate-300 leading-relaxed">
            {t('seoMainDesc', 'FloraScan AI is an open agricultural intelligence platform that bridges the gap between digital computer vision and actionable foliar pathology. By analyzing photographs of plant leaves captured directly in the field, FloraScan AI identifies foliar infections in real time, measures necrotic lesion surface area, and provides verified agronomic treatment plans with strict safety gating.')}
          </p>
        </div>

        {/* 3 Pillar Summary Cards */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
          <div className="p-6 sm:p-8 rounded-2xl bg-white dark:bg-[#071f14] border border-slate-200/80 dark:border-emerald-800/30 shadow-sm hover:shadow-md hover:border-emerald-500/40 transition-all group">
            <div className="w-12 h-12 rounded-xl bg-emerald-100 dark:bg-emerald-950/80 text-emerald-600 dark:text-emerald-400 flex items-center justify-center mb-4 group-hover:scale-105 transition-transform">
              <Camera className="w-6 h-6" />
            </div>
            <h3 className="text-lg font-bold text-slate-900 dark:text-white mb-2 font-heading">
              {t('seoCard1Title', 'Instant In-Field Diagnosis')}
            </h3>
            <p className="text-sm text-slate-600 dark:text-slate-400 leading-relaxed">
              {t('seoCard1Desc', 'Upload existing gallery photos or activate the live field camera. Instant edge-optimized inference returns pathogen predictions and confidence scores in under 200ms.')}
            </p>
          </div>

          <div className="p-6 sm:p-8 rounded-2xl bg-white dark:bg-[#071f14] border border-slate-200/80 dark:border-emerald-800/30 shadow-sm hover:shadow-md hover:border-teal-500/40 transition-all group">
            <div className="w-12 h-12 rounded-xl bg-teal-100 dark:bg-teal-950/80 text-teal-600 dark:text-teal-400 flex items-center justify-center mb-4 group-hover:scale-105 transition-transform">
              <Layers className="w-6 h-6" />
            </div>
            <h3 className="text-lg font-bold text-slate-900 dark:text-white mb-2 font-heading">
              {t('seoCard2Title', 'OpenCV Lesion Quantification')}
            </h3>
            <p className="text-sm text-slate-600 dark:text-slate-400 leading-relaxed">
              {t('seoCard2Desc', 'Advanced HSV color-space thresholding segments chlorotic and necrotic tissue from healthy green lamina, calculating exact lesion surface area percentage to quantify severity.')}
            </p>
          </div>

          <div className="p-6 sm:p-8 rounded-2xl bg-white dark:bg-[#071f14] border border-slate-200/80 dark:border-emerald-800/30 shadow-sm hover:shadow-md hover:border-blue-500/40 transition-all group">
            <div className="w-12 h-12 rounded-xl bg-blue-100 dark:bg-blue-950/80 text-blue-600 dark:text-blue-400 flex items-center justify-center mb-4 group-hover:scale-105 transition-transform">
              <ShieldCheck className="w-6 h-6" />
            </div>
            <h3 className="text-lg font-bold text-slate-900 dark:text-white mb-2 font-heading">
              {t('seoCard3Title', 'FRAC-Aligned Prescriptions')}
            </h3>
            <p className="text-sm text-slate-600 dark:text-slate-400 leading-relaxed">
              {t('seoCard3Desc', 'Prevents chemical fungicide resistance with mode-of-action rotation, multi-site tank mixes, and mandatory Pre-Harvest Intervals (PHI).')}
            </p>
          </div>
        </div>
      </section>

      {/* 3. 4-Step Agricultural Diagnostics Pipeline Section */}
      <section className="w-full max-w-[1320px] mx-auto px-4 sm:px-6 md:px-8 py-8 sm:py-10">
        <div className="p-6 sm:p-10 lg:p-12 rounded-[32px] bg-white dark:bg-[#071f14] border border-slate-200/80 dark:border-emerald-800/30 shadow-sm">
          <div className="max-w-3xl mb-8 sm:mb-10">
            <h2 className="text-2xl sm:text-4xl font-extrabold text-slate-900 dark:text-white tracking-tight font-heading">
              {t('seoPipelineTitle', '4-Step Agricultural Diagnostics Pipeline')}
            </h2>
            <p className="text-sm sm:text-base text-slate-600 dark:text-slate-300 mt-2">
              {t('heroSubtitle', 'Know the Disease. Save the plant.')}
            </p>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5 sm:gap-6">
            {/* Step 1 */}
            <div className="p-6 rounded-2xl bg-[#f8fafc] dark:bg-slate-900/90 border border-slate-200/80 dark:border-emerald-800/20 space-y-3.5 shadow-sm hover:shadow-md hover:border-emerald-500/40 transition-all group">
              <div className="w-8 h-8 rounded-full bg-emerald-600 text-white font-extrabold text-sm flex items-center justify-center group-hover:scale-105 transition-transform">
                1
              </div>
              <h3 className="font-bold text-slate-900 dark:text-white text-base font-heading">
                {t('seoStep1Title', '1. Specimen Ingestion & Optical Quality Check')}
              </h3>
              <p className="text-xs sm:text-sm text-slate-600 dark:text-slate-400 leading-relaxed">
                {t('seoStep1Desc', 'Specimens are validated for sharpness, lighting exposure, and resolution before computational inspection begins.')}
              </p>
            </div>

            {/* Step 2 */}
            <div className="p-6 rounded-2xl bg-[#f8fafc] dark:bg-slate-900/90 border border-slate-200/80 dark:border-emerald-800/20 space-y-3.5 shadow-sm hover:shadow-md hover:border-emerald-500/40 transition-all group">
              <div className="w-8 h-8 rounded-full bg-emerald-600 text-white font-extrabold text-sm flex items-center justify-center group-hover:scale-105 transition-transform">
                2
              </div>
              <h3 className="font-bold text-slate-900 dark:text-white text-base font-heading">
                {t('seoStep2Title', '2. Taxonomic Crop Species Validation')}
              </h3>
              <p className="text-xs sm:text-sm text-slate-600 dark:text-slate-400 leading-relaxed">
                {t('seoStep2Desc', 'The system verifies botanical family to prevent dangerous cross-species misdiagnoses.')}
              </p>
            </div>

            {/* Step 3 */}
            <div className="p-6 rounded-2xl bg-[#f8fafc] dark:bg-slate-900/90 border border-slate-200/80 dark:border-emerald-800/20 space-y-3.5 shadow-sm hover:shadow-md hover:border-emerald-500/40 transition-all group">
              <div className="w-8 h-8 rounded-full bg-emerald-600 text-white font-extrabold text-sm flex items-center justify-center group-hover:scale-105 transition-transform">
                3
              </div>
              <h3 className="font-bold text-slate-900 dark:text-white text-base font-heading">
                {t('seoStep3Title', '3. Dual-Engine Lesion Segmentation & Pathogen Classification')}
              </h3>
              <p className="text-xs sm:text-sm text-slate-600 dark:text-slate-400 leading-relaxed">
                {t('seoStep3Desc', 'MobileNetV2 classifies the pathogen while OpenCV isolates infected areas to calculate surface percentage.')}
              </p>
            </div>

            {/* Step 4 */}
            <div className="p-6 rounded-2xl bg-[#f8fafc] dark:bg-slate-900/90 border border-slate-200/80 dark:border-emerald-800/20 space-y-3.5 shadow-sm hover:shadow-md hover:border-emerald-500/40 transition-all group">
              <div className="w-8 h-8 rounded-full bg-emerald-600 text-white font-extrabold text-sm flex items-center justify-center group-hover:scale-105 transition-transform">
                4
              </div>
              <h3 className="font-bold text-slate-900 dark:text-white text-base font-heading">
                {t('seoStep4Title', '4. Agronomic Prescription & Human-in-the-Loop Safeguards')}
              </h3>
              <p className="text-xs sm:text-sm text-slate-600 dark:text-slate-400 leading-relaxed">
                {t('seoStep4Desc', 'Outputs verified tank-mix dosages, organic cultural alternatives, and safety guidelines with farmer confirmation.')}
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* 4. Comprehensive Plant Disease & Pathogen Directory (Infinite Marquee) */}
      <section id="diseaseDirectory" className="w-full max-w-[1320px] mx-auto px-4 sm:px-6 md:px-8 py-8 sm:py-12">
        <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 mb-8">
          <div>
            <h2 className="text-2xl sm:text-4xl font-extrabold text-slate-900 dark:text-white tracking-tight font-heading">
              {t('seoDirectoryTitle', 'Comprehensive Plant Disease & Pathogen Directory')}
            </h2>
            <p className="text-sm sm:text-base text-slate-600 dark:text-slate-400 mt-1 max-w-2xl leading-relaxed">
              {t('seoDirectoryDesc', 'Browse calibrated foliar pathologies supported by FloraScan AI. Click any card to review complete etiology, diagnostic visual symptoms, and agronomic management protocols.')}
            </p>
          </div>
          <div className="flex items-center gap-2 self-start sm:self-auto text-xs font-medium text-slate-500 dark:text-slate-400 bg-slate-100 dark:bg-slate-800/80 px-3.5 py-1.5 rounded-full border border-slate-200 dark:border-slate-700/60 whitespace-nowrap shadow-sm">
            <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
            <span className="font-mono text-emerald-600 dark:text-emerald-400 font-bold">
              {t('pathologiesCount', { count: diseases.length }, `${diseases.length} Pathologies`)}
            </span>
          </div>
        </div>

        {/* Infinite Marquee Track */}
        <div className="disease-marquee-container py-3">
          <div className="disease-marquee-track">
            {[...diseases, ...diseases].map((disease, idx) => {
              const imageSrc = `/images/diseases/${disease.slug}.jpg`;
              return (
                <div
                  key={`${disease.slug}-${idx}`}
                  className="w-[280px] sm:w-[310px] flex-shrink-0 group rounded-2xl bg-white dark:bg-[#071f14] border border-slate-200/80 dark:border-emerald-800/30 hover:border-emerald-500/50 p-4 shadow-sm hover:shadow-xl transition-all duration-300 flex flex-col justify-between"
                >
                  <div>
                    {/* Disease Foliar Photo Container */}
                    <div className="relative w-full h-44 rounded-xl overflow-hidden bg-slate-100 dark:bg-slate-800 mb-3 border border-slate-100 dark:border-slate-800">
                      <img
                        src={imageSrc}
                        alt={`${disease.title} foliar symptoms`}
                        loading="lazy"
                        className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-500"
                        onError={(e) => {
                          e.target.style.display = 'none';
                        }}
                      />
                      <div className="absolute inset-0 bg-gradient-to-t from-black/60 via-transparent to-black/20 pointer-events-none" />

                      {/* Crop Badge Pill */}
                      {disease.crops && disease.crops[0] && (
                        <span className={`absolute top-2.5 left-2.5 text-[10px] font-bold px-2 py-0.5 rounded-full backdrop-blur-md bg-white/90 dark:bg-slate-900/90 shadow-sm border ${disease.typeBadge}`}>
                          {disease.crops[0]}
                        </span>
                      )}

                      {/* Icon Badge */}
                      <span className="absolute top-2.5 right-2.5 text-lg p-1 rounded-lg bg-black/40 backdrop-blur-sm">
                        {disease.icon}
                      </span>

                      {/* Title Overlay at bottom of photo */}
                      <div className="absolute bottom-2.5 left-2.5 right-2.5">
                        <h3 className="font-bold text-sm text-white drop-shadow-md leading-tight">
                          {disease.title}
                        </h3>
                        <p className="text-[11px] font-mono italic text-emerald-300 drop-shadow leading-tight">
                          {disease.scientificName || disease.scientific}
                        </p>
                      </div>
                    </div>

                    {/* Summary / Symptoms Preview */}
                    <div className="p-2.5 rounded-xl bg-slate-50 dark:bg-slate-900/80 border border-slate-200/80 dark:border-slate-800 mb-3 text-xs space-y-1">
                      <p className="text-slate-600 dark:text-slate-300 text-[11px] leading-relaxed line-clamp-2">
                        {disease.summary || disease.desc}
                      </p>
                    </div>
                  </div>

                  {/* Actions */}
                  <div className="flex items-center gap-2 pt-2 border-t border-slate-100 dark:border-slate-800">
                    <button
                      type="button"
                      onClick={onOpenGuide}
                      className="flex-1 py-1.5 px-2.5 rounded-xl bg-slate-100 dark:bg-slate-800 hover:bg-emerald-50 dark:hover:bg-emerald-950/40 text-slate-700 dark:text-slate-200 hover:text-emerald-600 dark:hover:text-emerald-400 text-xs font-bold transition-all text-center cursor-pointer border border-slate-200 dark:border-slate-700"
                    >
                      {t('viewFullGuideBtn', 'View Full Guide')}
                    </button>
                    <button
                      type="button"
                      onClick={onOpenStudio}
                      className="py-1.5 px-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold transition-all flex items-center gap-1 cursor-pointer shadow-sm active:scale-95 whitespace-nowrap"
                    >
                      <FlaskConical className="w-3.5 h-3.5" />
                      <span>{t('testInStudioBtn', 'Test Sample in Studio →')}</span>
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* 5. Frequently Asked Questions (Agronomic & Technical) */}
      <section id="faqSection" className="w-full max-w-[1320px] mx-auto px-4 sm:px-6 md:px-8 py-10 sm:py-16 scroll-mt-24">
        <div className="text-center max-w-3xl mx-auto mb-8 sm:mb-10">
          <h2 className="text-2xl sm:text-4xl font-extrabold text-slate-900 dark:text-white tracking-tight font-heading">
            {t('seoFaqTitle', 'Frequently Asked Questions (Agronomic & Technical)')}
          </h2>
          <p className="text-sm sm:text-base text-slate-600 dark:text-slate-400 mt-2.5 max-w-2xl mx-auto leading-relaxed">
            {t('seoFaqDesc', 'Expert guidance regarding model accuracy, supported crops, fungicide safety, and image diagnosis protocols.')}
          </p>
        </div>

        <div className="max-w-4xl mx-auto space-y-3.5">
          {faqs.map((faq, idx) => {
            const isOpen = openFaq === idx;
            return (
              <div
                key={idx}
                className="rounded-2xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-[#071f14] overflow-hidden shadow-sm hover:border-emerald-500/40 transition-all"
              >
                <button
                  type="button"
                  onClick={() => toggleFaq(idx)}
                  className="w-full text-left p-5 sm:p-5.5 flex items-center justify-between gap-4 font-bold text-sm sm:text-base text-slate-900 dark:text-white hover:text-emerald-600 dark:hover:text-emerald-400 transition-colors cursor-pointer"
                  aria-expanded={isOpen}
                >
                  <span className="flex items-center gap-3.5">
                    <HelpCircle className="w-5 h-5 text-emerald-600 dark:text-emerald-400 flex-shrink-0" />
                    <span>{faq.q}</span>
                  </span>
                  {isOpen ? (
                    <ChevronUp className="w-5 h-5 text-slate-400 flex-shrink-0 transition-transform" />
                  ) : (
                    <ChevronDown className="w-5 h-5 text-slate-400 flex-shrink-0 transition-transform" />
                  )}
                </button>
                {isOpen && (
                  <div className="px-5 sm:px-6 pb-5 sm:pb-6 pt-1 text-xs sm:text-sm text-slate-600 dark:text-slate-300 leading-relaxed border-t border-slate-100 dark:border-slate-800/80 animate-fade-in">
                    {faq.a}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
