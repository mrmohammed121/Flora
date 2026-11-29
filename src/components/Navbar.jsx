import React, { useState, useEffect, useRef } from 'react';
import { Camera, BookOpen, Info, Users, Menu, X, Clock, LayoutDashboard } from 'lucide-react';
import ThemeToggle from './ThemeToggle';
import { useLanguage } from '../context/LanguageContext';
import { useAuth } from '../context/AuthContext';

export default function Navbar({
  activeTab = 'studio',
  language: propLanguage,
  onLanguageChange,
  onOpenAbout,
  onOpenTeam,
  onOpenGuide,
  onOpenHistory,
  onOpenAuth = () => {},
  onOpenDashboard = null,
  currentView = 'home',
  onGoHome = null,
  onOpenStudio = null
}) {
  const { language: contextLanguage, setLanguage, t } = useLanguage();
  const language = propLanguage || contextLanguage;
  const { user, isAuthenticated } = useAuth();

  const handleLanguageSwitch = (newLang) => {
    setLanguage(newLang);
    if (typeof onLanguageChange === 'function') {
      onLanguageChange(newLang);
    }
  };

  const [isMenuOpen, setIsMenuOpen] = useState(false);
  const [currentTab, setCurrentTab] = useState(activeTab);
  const [activePill, setActivePill] = useState(() => {
    if (typeof window !== 'undefined') {
      const hash = window.location.hash;
      if (hash === '#studio' || currentView === 'studio') return 'studio';
      if (hash === '#about' || currentView === 'about') return 'about';
      if (hash === '#contact') return 'contact';
    }
    return 'home';
  });

  const navRef = useRef(null);
  const dropdownRef = useRef(null);

  // Sync active pill with currentView, hash changes, and browser back/forward history
  useEffect(() => {
    const syncActivePillFromRoute = () => {
      const hash = window.location.hash;
      if (currentView === 'studio' || hash === '#studio') {
        setActivePill('studio');
      } else if (currentView === 'about' || hash === '#about') {
        setActivePill('about');
      } else if (hash === '#contact') {
        setActivePill('contact');
      } else if (hash === '#home' || hash === '' || hash === '#') {
        setActivePill('home');
      }
    };

    syncActivePillFromRoute();
    window.addEventListener('hashchange', syncActivePillFromRoute);
    window.addEventListener('popstate', syncActivePillFromRoute);
    return () => {
      window.removeEventListener('hashchange', syncActivePillFromRoute);
      window.removeEventListener('popstate', syncActivePillFromRoute);
    };
  }, [currentView]);

  // Synchronize active pill dynamically on scroll (when on home page)
  useEffect(() => {
    if (currentView === 'about' || currentView === 'studio') return;

    const handleScroll = () => {
      const contactEl = document.getElementById('contact');
      if (contactEl) {
        const rect = contactEl.getBoundingClientRect();
        // If contact section is in viewport or near bottom
        if (rect.top <= window.innerHeight * 0.75) {
          setActivePill('contact');
          return;
        }
      }
      if (window.scrollY < 280) {
        setActivePill('home');
      }
    };

    window.addEventListener('scroll', handleScroll, { passive: true });
    return () => window.removeEventListener('scroll', handleScroll);
  }, [currentView]);

  // Navigation click handler for floating pills
  const handlePillClick = (key) => {
    setActivePill(key);
    setIsMenuOpen(false);

    if (key === 'home') {
      if (onGoHome) {
        onGoHome();
      } else {
        if (window.history.pushState) {
          window.history.pushState(null, '', '#home');
        } else {
          window.location.hash = '#home';
        }
        window.scrollTo({ top: 0, behavior: 'smooth' });
      }
    } else if (key === 'studio') {
      if (onOpenStudio) {
        onOpenStudio();
      } else {
        if (window.history.pushState) {
          window.history.pushState(null, '', '#studio');
        } else {
          window.location.hash = '#studio';
        }
        window.scrollTo({ top: 0, behavior: 'smooth' });
      }
    } else if (key === 'about') {
      if (onOpenAbout) {
        onOpenAbout();
      } else {
        window.location.hash = '#about';
      }
    } else if (key === 'contact') {
      if ((currentView === 'about' || currentView === 'studio') && onGoHome) {
        onGoHome();
      }
      if (window.history.pushState) {
        window.history.pushState(null, '', '#contact');
      } else {
        window.location.hash = '#contact';
      }
      setTimeout(() => {
        const el = document.getElementById('contact');
        if (el) {
          el.scrollIntoView({ behavior: 'smooth' });
        } else {
          window.scrollTo({ top: document.body.scrollHeight, behavior: 'smooth' });
        }
      }, 50);
    }
  };

  // Close menu on outside click or Escape key
  useEffect(() => {
    const handleClickOutside = (event) => {
      if (navRef.current && !navRef.current.contains(event.target)) {
        setIsMenuOpen(false);
      }
    };

    const handleEscape = (event) => {
      if (event.key === 'Escape') {
        setIsMenuOpen(false);
      }
    };

    if (isMenuOpen) {
      document.addEventListener('mousedown', handleClickOutside);
      document.addEventListener('touchstart', handleClickOutside);
      window.addEventListener('keydown', handleEscape);
    }

    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
      document.removeEventListener('touchstart', handleClickOutside);
      window.removeEventListener('keydown', handleEscape);
    };
  }, [isMenuOpen]);

  const handleNavClick = (tabKey, callback) => {
    setCurrentTab(tabKey);
    setIsMenuOpen(false);
    if (callback) callback();
  };

  const scrollToStudio = (e) => {
    if (e) e.preventDefault();
    if (onOpenStudio) {
      onOpenStudio();
    } else {
      window.location.hash = '#studio';
    }
    setCurrentTab('studio');
    setIsMenuOpen(false);
  };

  const navItems = [
    {
      key: 'studio',
      label: t('navStudio'),
      icon: Camera,
      onClick: scrollToStudio,
      isAnchor: true,
      href: '#diagnosticStudio'
    },
    ...(isAuthenticated && onOpenDashboard
      ? [
          {
            key: 'dashboard',
            label: t('farmerDashboard', 'Farmer Dashboard'),
            icon: LayoutDashboard,
            onClick: () => handleNavClick('dashboard', onOpenDashboard),
            isAnchor: false
          }
        ]
      : []),
    {
      key: 'guide',
      label: t('navGuide'),
      icon: BookOpen,
      onClick: () => handleNavClick('guide', onOpenGuide),
      isAnchor: false
    },
    {
      key: 'history',
      label: t('historyOpenBtn') || 'Scan History',
      icon: Clock,
      onClick: () => handleNavClick('history', onOpenHistory),
      isAnchor: false
    },
    {
      key: 'about',
      label: t('navAbout'),
      icon: Info,
      onClick: () => handleNavClick('about', onOpenAbout),
      isAnchor: false
    },
    {
      key: 'team',
      label: t('navTeam'),
      icon: Users,
      onClick: () => handleNavClick('team', onOpenTeam),
      isAnchor: false
    }
  ];

  return (
    <header
      ref={navRef}
      className="sticky top-0 z-50 w-full h-[72px] sm:h-[80px] lg:h-[84px] px-4 sm:px-6 md:px-8 lg:px-12 xl:px-14 flex items-center pointer-events-none transition-all duration-300"
    >
      <div className="max-w-[1260px] w-full mx-auto flex items-center justify-between relative">
        
        {/* Left Section: Brand Logo in a subtle matching capsule */}
        <div className="flex-1 flex items-center justify-start pointer-events-auto">
          <a 
            href="#home" 
            onClick={(e) => {
              e.preventDefault();
              handlePillClick('home');
            }}
            className="inline-flex items-center gap-2 px-3.5 sm:px-4 py-1.5 rounded-full bg-white/95 dark:bg-emerald-950/90 backdrop-blur-md border border-emerald-500/20 dark:border-emerald-400/20 shadow-[0_4px_18px_rgba(6,78,59,0.08)] hover:shadow-md transition-all duration-200 group cursor-pointer"
            title="FloraScan AI - Home"
          >
            <span className="text-lg sm:text-xl transform group-hover:scale-110 transition-transform">🌿</span>
            <span className="hidden sm:inline font-extrabold text-xs sm:text-sm text-emerald-900 dark:text-emerald-100 font-heading tracking-tight">
              FloraScan <span className="text-emerald-600 dark:text-emerald-400">AI</span>
            </span>
          </a>
        </div>

        {/* Center Section: Modern AgriTech Floating Pill Navigation Bar */}
        <div className="flex-shrink-0 flex items-center justify-center pointer-events-auto">
          <nav 
            className="inline-flex items-center bg-white/95 dark:bg-emerald-950/90 backdrop-blur-md p-1 sm:p-1.5 rounded-full border border-emerald-500/20 dark:border-emerald-400/20 shadow-[0_4px_18px_rgba(6,78,59,0.08)] transition-all duration-200 gap-0.5 sm:gap-1"
            aria-label="Top Floating Pill Navigation"
            style={{ borderRadius: '999px' }}
          >
            {/* Home Pill */}
            <button
              type="button"
              onClick={() => handlePillClick('home')}
              className={`px-3.5 sm:px-5 py-1.5 rounded-full text-xs sm:text-sm tracking-tight transition-all duration-200 ease-in-out cursor-pointer select-none ${
                activePill === 'home'
                  ? 'bg-emerald-700 dark:bg-emerald-600 text-white font-bold shadow-sm'
                  : 'bg-transparent text-slate-700 dark:text-emerald-100/90 hover:text-emerald-700 dark:hover:text-emerald-300 hover:bg-emerald-500/10 font-medium'
              }`}
              style={{ borderRadius: '999px' }}
            >
              {t('navHome')}
            </button>

            {/* About Pill */}
            <button
              type="button"
              onClick={() => handlePillClick('about')}
              className={`px-3 sm:px-4.5 py-1.5 rounded-full text-xs sm:text-sm tracking-tight transition-all duration-200 ease-in-out cursor-pointer select-none ${
                activePill === 'about'
                  ? 'bg-emerald-700 dark:bg-emerald-600 text-white font-bold shadow-sm'
                  : 'bg-transparent text-slate-700 dark:text-emerald-100/90 hover:text-emerald-700 dark:hover:text-emerald-300 hover:bg-emerald-500/10 font-medium'
              }`}
              style={{ borderRadius: '999px' }}
            >
              {language === 'en' ? 'About' : t('navAbout')}
            </button>

            {/* Contact Us Pill */}
            <button
              type="button"
              onClick={() => handlePillClick('contact')}
              className={`px-3 sm:px-4.5 py-1.5 rounded-full text-xs sm:text-sm tracking-tight transition-all duration-200 ease-in-out cursor-pointer select-none ${
                activePill === 'contact'
                  ? 'bg-emerald-700 dark:bg-emerald-600 text-white font-bold shadow-sm'
                  : 'bg-transparent text-slate-700 dark:text-emerald-100/90 hover:text-emerald-700 dark:hover:text-emerald-300 hover:bg-emerald-500/10 font-medium'
              }`}
              style={{ borderRadius: '999px' }}
            >
              {t('navContact')}
            </button>
          </nav>
        </div>

        {/* Right Section: Standalone Theme Toggle + Language & Menu Capsule */}
        <div className="flex-1 flex items-center justify-end gap-2 sm:gap-2.5 pointer-events-auto">
          {/* Standalone Theme Toggle Button (Separated from the utility bar) */}
          <div className="flex items-center">
            <ThemeToggle className="shadow-[0_4px_18px_rgba(0,0,0,0.07)] hover:shadow-md" />
          </div>

          {/* Language & Menu Capsule */}
          <div 
            className="flex items-center gap-1.5 sm:gap-2 bg-[#F8F6F2]/95 dark:bg-[#1e242d]/95 backdrop-blur-md p-1 sm:p-1.5 rounded-full border border-black/[0.06] dark:border-white/[0.08] shadow-[0_4px_18px_rgba(0,0,0,0.07)]"
            style={{ borderRadius: '999px' }}
          >
            {/* Multi-Language Dropdown Switcher (full language names) */}
            <div className="language-picker-container !min-h-0 !h-8 !py-0 !px-2 sm:!px-2.5 !rounded-full !bg-transparent !border-0 !shadow-none flex items-center gap-1 sm:gap-1.5">
              <label htmlFor="languageSelect" className="sr-only">{t('selectLanguage')}</label>
              <span className="lang-icon text-xs sm:text-sm">🌐</span>
              <select
                id="languageSelect"
                name="language"
                className="lang-dropdown text-xs sm:text-sm font-medium cursor-pointer focus:outline-none !pr-4.5"
                value={language}
                onChange={(e) => handleLanguageSwitch(e.target.value)}
                aria-label={t('selectLanguage')}
              >
                <option value="en">English</option>
                <option value="kn">ಕನ್ನಡ (Kannada)</option>
                <option value="hi">हिंदी (Hindi)</option>
              </select>
            </div>

            {/* Hamburger / Full Menu Button */}
            <button
              id="hamburgerBtn"
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                setIsMenuOpen((prev) => !prev);
              }}
              className={`w-7 h-7 sm:w-8 sm:h-8 rounded-full transition-all duration-200 flex items-center justify-center focus:outline-none cursor-pointer active:scale-95 ${
                isMenuOpen
                  ? 'bg-[#555555] text-white shadow-sm'
                  : 'text-[#555555] dark:text-slate-200 hover:bg-black/[0.05] dark:hover:bg-white/[0.08]'
              }`}
              style={{ borderRadius: '999px' }}
              aria-label={t('toggleNavMenu')}
              aria-expanded={isMenuOpen}
              title={t('navMenuTitle')}
            >
              {isMenuOpen ? (
                <X className="w-4 h-4 transition-transform duration-200" strokeWidth={2.2} />
              ) : (
                <Menu className="w-4 h-4 transition-transform duration-200" strokeWidth={2.2} />
              )}
            </button>
          </div>

          {/* Unified Floating Dropdown Menu Card (Desktop and Mobile) */}
          {isMenuOpen && (
            <div
              ref={dropdownRef}
              className="absolute right-0 top-full mt-2.5 w-64 max-w-[calc(100vw-2rem)] bg-white/98 dark:bg-slate-900/98 border border-slate-200 dark:border-slate-800 rounded-2xl shadow-xl dark:shadow-2xl backdrop-blur-xl p-2.5 z-50 animate-scale-up text-slate-800 dark:text-white"
              onClick={(e) => e.stopPropagation()}
            >
              <div className="px-3 py-2 border-b border-slate-200 dark:border-slate-800/80 mb-1.5 flex items-center justify-between text-xs font-semibold text-slate-500 dark:text-slate-400 uppercase tracking-wider">
                <span>{t('navHeader')}</span>
                <span className="text-[10px] text-emerald-600 dark:text-emerald-400 font-mono lowercase">{t('navBadge')}</span>
              </div>

              {/* Mobile Language Switcher Row */}
              <div className="sm:hidden flex flex-col gap-1.5 px-3 py-2 bg-slate-100 dark:bg-slate-800/80 rounded-xl border border-slate-200 dark:border-slate-700/70 mb-2">
                <span className="text-xs font-semibold text-slate-600 dark:text-slate-300 flex items-center gap-1.5">
                  <span>🌐</span>
                  <span>{t('selectLanguage', 'Select Language')}</span>
                </span>
                <div className="flex items-center gap-1.5 flex-wrap">
                  {[
                    { code: 'en', label: 'English' },
                    { code: 'kn', label: 'ಕನ್ನಡ (Kannada)' },
                    { code: 'hi', label: 'हिंदी (Hindi)' }
                  ].map((lang) => (
                    <button
                      key={lang.code}
                      type="button"
                      onClick={() => handleLanguageSwitch(lang.code)}
                      className={`px-2.5 py-1 text-xs rounded-lg font-medium transition-all cursor-pointer ${
                        language === lang.code
                          ? 'bg-[#555555] text-white shadow-xs font-semibold'
                          : 'bg-white dark:bg-slate-700 text-slate-700 dark:text-slate-200 hover:bg-slate-200 dark:hover:bg-slate-600'
                      }`}
                    >
                      {lang.label}
                    </button>
                  ))}
                </div>
              </div>

              <div className="space-y-1">
                {navItems.map((item) => {
                  const Icon = item.icon;
                  const isActive = currentTab === item.key;
                  const itemClass = `w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm font-medium transition-all active:scale-95 cursor-pointer ${
                    isActive
                      ? 'text-emerald-600 dark:text-emerald-400 bg-emerald-50 dark:bg-emerald-500/10 font-semibold border-l-2 border-emerald-500 dark:border-emerald-400'
                      : 'text-slate-700 dark:text-slate-300 hover:text-emerald-600 dark:hover:text-emerald-400 hover:bg-slate-100 dark:hover:bg-slate-800/70'
                  }`;

                  return item.isAnchor ? (
                    <a
                      key={item.key}
                      href={item.href}
                      onClick={item.onClick}
                      className={itemClass}
                    >
                      <Icon className="w-[18px] h-[18px] flex-shrink-0 transition-colors" />
                      <span>{item.label}</span>
                    </a>
                  ) : (
                    <button
                      key={item.key}
                      type="button"
                      onClick={item.onClick}
                      className={itemClass}
                    >
                      <Icon className="w-[18px] h-[18px] flex-shrink-0 transition-colors" />
                      <span>{item.label}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
