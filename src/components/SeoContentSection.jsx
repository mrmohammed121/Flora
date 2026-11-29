// src/components/SeoContentSection.jsx
// High-Quality, Multilingual Search-Engine-Optimized Content Section for FloraScan AI

import React, { useState } from 'react';
import { 
  HelpCircle, 
  ChevronDown, 
  ChevronUp 
} from 'lucide-react';
import { useLanguage } from '../context/LanguageContext';
import { getLocalizedFaqs } from '../data/faqData';

export default function SeoContentSection({ onSelectDisease, onLoadSample }) {
  const { language, t } = useLanguage();
  const [openFaq, setOpenFaq] = useState(null);

  const toggleFaq = (index) => {
    setOpenFaq(openFaq === index ? null : index);
  };

  const currentFaqs = getLocalizedFaqs(language);

  return (
    <section className="w-full my-12 sm:my-16 border-t border-slate-200 dark:border-slate-800/80 pt-12 sm:pt-16 text-slate-800 dark:text-slate-100 transition-colors">
      {/* ── Frequently Asked Questions (FAQ) ── */}
      <article id="faqSection" className="mb-8 sm:mb-12 lg:mb-16">
        <div className="text-center max-w-3xl mx-auto mb-10">
          <span className="text-xs font-bold uppercase tracking-wider text-emerald-600 dark:text-emerald-400 block mb-1">
            {t('seoFaqTitle', 'Questions & Answers')}
          </span>
          <h2 className="text-2xl sm:text-3xl font-extrabold text-slate-900 dark:text-white tracking-tight">
            {t('seoFaqTitle', 'Frequently Asked Questions About AI Plant Disease Detection')}
          </h2>
          <p className="text-sm text-slate-600 dark:text-slate-400 mt-2">
            {t('seoFaqDesc', 'Clear, honest answers about machine learning accuracy, supported crops, leaf photography, and agronomic verification.')}
          </p>
        </div>

        <div className="max-w-3xl mx-auto space-y-3">
          {currentFaqs.map((faq, idx) => {
            const isOpen = openFaq === idx;
            return (
              <div
                key={idx}
                className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 overflow-hidden shadow-sm transition-colors"
              >
                <button
                  type="button"
                  onClick={() => toggleFaq(idx)}
                  className="w-full text-left p-5 flex items-center justify-between gap-4 font-bold text-sm sm:text-base text-slate-900 dark:text-white hover:text-emerald-600 dark:hover:text-emerald-400 transition-colors cursor-pointer"
                  aria-expanded={isOpen}
                >
                  <span className="flex items-center gap-3">
                    <HelpCircle className="w-4 h-4 text-emerald-500 flex-shrink-0" />
                    <span>{faq.q}</span>
                  </span>
                  {isOpen ? (
                    <ChevronUp className="w-5 h-5 text-slate-400 flex-shrink-0" />
                  ) : (
                    <ChevronDown className="w-5 h-5 text-slate-400 flex-shrink-0" />
                  )}
                </button>
                {isOpen && (
                  <div className="px-5 pb-5 pt-1 text-xs sm:text-sm text-slate-600 dark:text-slate-300 leading-relaxed border-t border-slate-100 dark:border-slate-850 animate-fade-in">
                    {faq.a}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </article>

    </section>
  );
}
