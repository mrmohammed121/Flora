import React, { useState, useEffect } from 'react';
import {
  X,
  User,
  LayoutDashboard,
  Sprout,
  ShieldAlert,
  Bookmark,
  MessageSquare,
  MapPin,
  Globe,
  LogOut,
  Save,
  CheckCircle2,
  Trash2,
  Calendar,
  Sparkles,
  ExternalLink,
  ChevronRight,
  TrendingUp,
  Droplets,
  Layers
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useLanguage } from '../context/LanguageContext';
import { fetchUserScans } from '../utils/neonScanApi';

export default function DashboardModal({
  isOpen = false,
  onClose = () => {},
  onOpenScanHistory = null,
  onOpenCopilotWithPrompt = null
}) {
  const { user, logout, updateProfile, getSavedAdvice, deleteAdvice } = useAuth();
  const { language, setLanguage, t } = useLanguage();

  const [activeTab, setActiveTab] = useState('overview'); // 'overview' | 'scans' | 'advice' | 'profile'
  const [profileForm, setProfileForm] = useState({
    name: '',
    state: '',
    district: '',
    village: '',
    soil_type: 'Red Loam',
    farm_size_acres: 0.0,
    primary_crops: '',
    farming_type: 'mixed',
    irrigation_source: 'borewell',
    preferred_language: 'en'
  });

  const [savingProfile, setSavingProfile] = useState(false);
  const [profileSuccess, setProfileSuccess] = useState(false);
  const [scans, setScans] = useState([]);
  const [loadingScans, setLoadingScans] = useState(false);
  const [savedAdviceList, setSavedAdviceList] = useState([]);
  const [loadingAdvice, setLoadingAdvice] = useState(false);

  useEffect(() => {
    if (!isOpen || !user) return;

    // Load initial profile values
    const prof = user?.profile || {};
    setProfileForm({
      name: user?.name || '',
      state: prof.state || '',
      district: prof.district || '',
      village: prof.village || '',
      soil_type: prof.soil_type || 'Red Loam',
      farm_size_acres: prof.farm_size_acres || 0,
      primary_crops: prof.primary_crops || '',
      farming_type: prof.farming_type || 'mixed',
      irrigation_source: prof.irrigation_source || 'borewell',
      preferred_language: prof.preferred_language || language || 'en'
    });

    // Fetch user scans
    setLoadingScans(true);
    fetchUserScans(1, 15)
      .then((res) => setScans(res.scans || []))
      .catch((err) => console.warn('Failed to load user dashboard scans:', err))
      .finally(() => setLoadingScans(false));

    // Fetch saved advice
    setLoadingAdvice(true);
    getSavedAdvice()
      .then((list) => setSavedAdviceList(list || []))
      .catch((err) => console.warn('Failed to load saved advice:', err))
      .finally(() => setLoadingAdvice(false));
  }, [isOpen, user]);

  if (!isOpen || !user) return null;

  const handleProfileSubmit = async (e) => {
    e.preventDefault();
    setSavingProfile(true);
    setProfileSuccess(false);
    try {
      await updateProfile(profileForm);
      setProfileSuccess(true);
      if (profileForm.preferred_language && profileForm.preferred_language !== language) {
        setLanguage(profileForm.preferred_language);
      }
      setTimeout(() => setProfileSuccess(false), 2500);
    } catch (err) {
      alert(`Error updating profile: ${err.message}`);
    } finally {
      setSavingProfile(false);
    }
  };

  const handleDeleteAdvice = async (adviceId) => {
    try {
      await deleteAdvice(adviceId);
      setSavedAdviceList((prev) => prev.filter((item) => item.id !== adviceId));
    } catch (err) {
      alert(`Failed to delete advice: ${err.message}`);
    }
  };

  const healthyScansCount = scans.filter((s) => s.status === 'Healthy' || (s.disease_name || '').toLowerCase().includes('healthy')).length;
  const infectedScansCount = scans.length - healthyScansCount;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-3 sm:p-5 bg-slate-950/75 backdrop-blur-md animate-fade-in"
      onClick={onClose}
    >
      <div
        className="relative w-full max-w-4xl max-h-[92vh] flex flex-col bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-3xl shadow-2xl overflow-hidden transition-all"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Top Header Bar */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-emerald-800/40 bg-emerald-900 dark:bg-[#04160d] text-white">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-2xl bg-emerald-700 dark:bg-emerald-800 flex items-center justify-center text-white shadow-md font-bold text-lg border border-emerald-500/30">
              <LayoutDashboard className="w-5 h-5 text-white" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-base sm:text-lg font-bold text-white font-heading">
                  Farmer Dashboard (ರೈತರ ಡ್ಯಾಶ್‌ಬೋರ್ಡ್)
                </h2>
                <span className="text-[10px] uppercase font-bold tracking-wider px-2.5 py-0.5 rounded-full bg-lime-400/20 text-lime-300 border border-lime-400/30">
                  Active Member
                </span>
              </div>
              <p className="text-xs text-emerald-200/80">
                Welcome, {user?.name || user?.email?.split('@')[0]} · {user?.email}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={async () => {
                await logout();
                onClose();
              }}
              title="Sign Out"
              className="p-2 rounded-xl text-emerald-200 hover:text-white hover:bg-emerald-800/60 dark:hover:bg-emerald-900/60 transition-colors"
            >
              <LogOut className="w-5 h-5" />
            </button>
            <button
              type="button"
              onClick={onClose}
              className="p-2 rounded-xl text-emerald-200 hover:text-white hover:bg-emerald-800/60 dark:hover:bg-emerald-900/60 transition-colors"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* Navigation Tabs */}
        <div className="flex border-b border-emerald-900/10 dark:border-emerald-800/30 px-6 py-2 bg-[#fcfbf7] dark:bg-[#071f14] overflow-x-auto gap-2">
          {[
            { id: 'overview', label: 'Overview & Farm', icon: Sprout },
            { id: 'scans', label: `Foliar Scans (${scans.length})`, icon: ShieldAlert },
            { id: 'advice', label: `Saved Advice (${savedAdviceList.length})`, icon: Bookmark },
            { id: 'profile', label: 'Farm Settings', icon: User }
          ].map((tab) => {
            const Icon = tab.icon;
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveTab(tab.id)}
                className={`flex items-center gap-2 py-2 px-3.5 rounded-xl font-bold text-xs sm:text-sm transition-all whitespace-nowrap cursor-pointer ${
                  active
                    ? 'bg-emerald-700 text-white shadow-sm'
                    : 'text-slate-600 dark:text-slate-400 hover:text-emerald-700 dark:hover:text-white hover:bg-emerald-50 dark:hover:bg-emerald-950/40'
                }`}
              >
                <Icon className="w-4 h-4" />
                <span>{tab.label}</span>
              </button>
            );
          })}
        </div>

        {/* Modal Scrollable Body */}
        <div className="flex-1 overflow-y-auto p-6 space-y-6">
          {/* TAB 1: OVERVIEW */}
          {activeTab === 'overview' && (
            <div className="space-y-6">
              {/* Stat Cards Grid */}
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                <div className="p-4 rounded-2xl bg-gradient-to-br from-emerald-500/10 to-teal-500/10 border border-emerald-500/20 dark:border-emerald-500/30">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold text-emerald-700 dark:text-emerald-400">Total Leaf Scans</span>
                    <ShieldAlert className="w-5 h-5 text-emerald-600 dark:text-emerald-400" />
                  </div>
                  <div className="mt-2 flex items-baseline gap-2">
                    <span className="text-2xl sm:text-3xl font-extrabold text-slate-900 dark:text-white">
                      {scans.length}
                    </span>
                    <span className="text-xs text-slate-500">specimens logged</span>
                  </div>
                </div>

                <div className="p-4 rounded-2xl bg-gradient-to-br from-green-500/10 to-emerald-500/10 border border-green-500/20 dark:border-green-500/30">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold text-green-700 dark:text-green-400">Optimal Plant Health</span>
                    <CheckCircle2 className="w-5 h-5 text-green-600 dark:text-green-400" />
                  </div>
                  <div className="mt-2 flex items-baseline gap-2">
                    <span className="text-2xl sm:text-3xl font-extrabold text-slate-900 dark:text-white">
                      {healthyScansCount}
                    </span>
                    <span className="text-xs text-slate-500">healthy leaves</span>
                  </div>
                </div>

                <div className="p-4 rounded-2xl bg-gradient-to-br from-amber-500/10 to-orange-500/10 border border-amber-500/20 dark:border-amber-500/30">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold text-amber-700 dark:text-amber-400">Saved Consultations</span>
                    <Bookmark className="w-5 h-5 text-amber-600 dark:text-amber-400" />
                  </div>
                  <div className="mt-2 flex items-baseline gap-2">
                    <span className="text-2xl sm:text-3xl font-extrabold text-slate-900 dark:text-white">
                      {savedAdviceList.length}
                    </span>
                    <span className="text-xs text-slate-500">agronomic notes</span>
                  </div>
                </div>
              </div>

              {/* Farmer Agricultural Profile Summary Card */}
              <div className="p-5 rounded-2xl bg-slate-50 dark:bg-slate-850 border border-slate-200 dark:border-slate-800 space-y-4">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <Sprout className="w-5 h-5 text-emerald-600 dark:text-emerald-400" />
                    <h3 className="text-sm font-bold text-slate-900 dark:text-white">
                      My Farm Profile (ನನ್ನ ಕೃಷಿ ವಿವರ)
                    </h3>
                  </div>
                  <button
                    type="button"
                    onClick={() => setActiveTab('profile')}
                    className="text-xs font-bold text-emerald-600 hover:text-emerald-700 dark:text-emerald-400 flex items-center gap-1 cursor-pointer"
                  >
                    <span>Edit Profile</span>
                    <ChevronRight className="w-3.5 h-3.5" />
                  </button>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                  <div className="p-3 rounded-xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700">
                    <span className="text-[11px] text-slate-400 block mb-0.5">Location</span>
                    <span className="font-bold text-slate-800 dark:text-slate-200">
                      {profileForm.district || profileForm.state
                        ? `${profileForm.district ? profileForm.district + ', ' : ''}${profileForm.state}`
                        : 'Not specified'}
                    </span>
                  </div>

                  <div className="p-3 rounded-xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700">
                    <span className="text-[11px] text-slate-400 block mb-0.5">Soil Type</span>
                    <span className="font-bold text-slate-800 dark:text-slate-200">
                      {profileForm.soil_type || 'Red Loam'}
                    </span>
                  </div>

                  <div className="p-3 rounded-xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700">
                    <span className="text-[11px] text-slate-400 block mb-0.5">Primary Crops</span>
                    <span className="font-bold text-slate-800 dark:text-slate-200 truncate block">
                      {profileForm.primary_crops || 'Tomato, Chilli, Paddy'}
                    </span>
                  </div>

                  <div className="p-3 rounded-xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700">
                    <span className="text-[11px] text-slate-400 block mb-0.5">Farming Method</span>
                    <span className="font-bold text-emerald-600 dark:text-emerald-400 capitalize">
                      {profileForm.farming_type || 'Mixed'}
                    </span>
                  </div>
                </div>
              </div>

              {/* Krishi Sakha Quick Guidance Launcher */}
              <div className="p-5 rounded-2xl bg-gradient-to-r from-emerald-600 to-teal-700 text-white space-y-3 shadow-lg shadow-emerald-700/20">
                <div className="flex items-center gap-2">
                  <Sparkles className="w-5 h-5 text-amber-300" />
                  <h3 className="font-bold text-sm sm:text-base">
                    Krishi Sakha (ಕೃಷಿ ಸಖ) AI Assistant
                  </h3>
                </div>
                <p className="text-xs text-emerald-100 max-w-xl">
                  Ask immediate questions about nutrient deficiency, crop disease treatments, FRAC fungicide rotations, or government subsidy schemes.
                </p>
                <div className="flex flex-wrap gap-2 pt-1">
                  {[
                    'Why are my tomato leaves turning yellow?',
                    'Chilli leaf curl virus treatment and vector control',
                    'Best fertilizer schedule for paddy in Kharif season',
                    'How to apply for PM-KISAN and micro-irrigation subsidy'
                  ].map((promptText, idx) => (
                    <button
                      key={idx}
                      type="button"
                      onClick={() => {
                        onClose();
                        if (onOpenCopilotWithPrompt) onOpenCopilotWithPrompt(promptText);
                      }}
                      className="px-3 py-1.5 rounded-xl bg-white/15 hover:bg-white/25 backdrop-blur-sm text-[11px] font-semibold text-white border border-white/20 transition-all cursor-pointer text-left"
                    >
                      {promptText}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          )}

          {/* TAB 2: SCANS */}
          {activeTab === 'scans' && (
            <div className="space-y-4">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-bold text-slate-900 dark:text-white">
                  Foliar Disease Scan Records
                </h3>
                {onOpenScanHistory && (
                  <button
                    type="button"
                    onClick={() => {
                      onClose();
                      onOpenScanHistory();
                    }}
                    className="text-xs font-bold text-emerald-600 dark:text-emerald-400 hover:underline"
                  >
                    Open Full History Tracker →
                  </button>
                )}
              </div>

              {loadingScans ? (
                <div className="text-center py-10 text-xs text-slate-500">Loading scan records...</div>
              ) : scans.length === 0 ? (
                <div className="text-center py-12 rounded-2xl border border-dashed border-slate-300 dark:border-slate-800 text-xs text-slate-400">
                  No scan records found. Upload a leaf photo in the Diagnostic Studio to start tracking!
                </div>
              ) : (
                <div className="space-y-2.5">
                  {scans.slice(0, 10).map((scan) => (
                    <div
                      key={scan.id}
                      className="p-3.5 rounded-xl bg-slate-50 dark:bg-slate-850 border border-slate-200 dark:border-slate-800 flex items-center justify-between gap-3 text-xs"
                    >
                      <div className="flex items-center gap-3 min-w-0">
                        <div className="w-8 h-8 rounded-lg bg-emerald-100 dark:bg-emerald-950/60 flex items-center justify-center text-emerald-600 dark:text-emerald-400 font-bold">
                          🍃
                        </div>
                        <div className="min-w-0">
                          <p className="font-bold text-slate-900 dark:text-white truncate">
                            {scan.crop} — {scan.disease_name || scan.diseaseName}
                          </p>
                          <p className="text-[11px] text-slate-400">
                            Confidence: {scan.confidence != null ? `${scan.confidence}%` : 'N/A'} · Severity: {scan.severity || 'Unknown'} · {scan.timestamp?.slice(0, 10)}
                          </p>
                        </div>
                      </div>
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                          scan.status === 'Healthy'
                            ? 'bg-green-100 text-green-800 dark:bg-green-950/40 dark:text-green-300'
                            : 'bg-rose-100 text-rose-800 dark:bg-rose-950/40 dark:text-rose-300'
                        }`}
                      >
                        {scan.status || 'Scanned'}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* TAB 3: SAVED ADVICE */}
          {activeTab === 'advice' && (
            <div className="space-y-4">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-bold text-slate-900 dark:text-white">
                  Saved Farming Advice & Prescriptions
                </h3>
              </div>

              {loadingAdvice ? (
                <div className="text-center py-10 text-xs text-slate-500">Loading saved advice...</div>
              ) : savedAdviceList.length === 0 ? (
                <div className="text-center py-12 rounded-2xl border border-dashed border-slate-300 dark:border-slate-800 text-xs text-slate-400 space-y-1">
                  <Bookmark className="w-8 h-8 mx-auto text-slate-300 dark:text-slate-700" />
                  <p className="font-semibold">No saved advice yet.</p>
                  <p>When chatting with Krishi Sakha or reviewing scan reports, click "Save to Dashboard" to pin remedies here.</p>
                </div>
              ) : (
                <div className="space-y-3">
                  {savedAdviceList.map((adv) => (
                    <div
                      key={adv.id}
                      className="p-4 rounded-xl bg-slate-50 dark:bg-slate-850 border border-slate-200 dark:border-slate-800 space-y-2 text-xs"
                    >
                      <div className="flex items-center justify-between">
                        <div className="flex items-center gap-2">
                          <span className="font-bold text-slate-900 dark:text-white text-sm">{adv.title}</span>
                          <span className="px-2 py-0.5 rounded-md bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300 text-[10px] font-bold">
                            {adv.category || 'Agronomy'}
                          </span>
                        </div>
                        <button
                          type="button"
                          onClick={() => handleDeleteAdvice(adv.id)}
                          className="text-slate-400 hover:text-rose-600 transition-colors p-1"
                          title="Remove saved advice"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </div>
                      <p className="text-slate-600 dark:text-slate-300 whitespace-pre-line leading-relaxed">
                        {adv.content}
                      </p>
                      <span className="text-[10px] text-slate-400 block pt-1">
                        Saved on: {adv.created_at?.slice(0, 16)}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* TAB 4: PROFILE SETTINGS */}
          {activeTab === 'profile' && (
            <form onSubmit={handleProfileSubmit} className="space-y-4">
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="text-sm font-bold text-slate-900 dark:text-white">
                    Farm Profile & Preferences
                  </h3>
                  <p className="text-xs text-slate-500">
                    Krishi Sakha uses this information to personalize crop advice, fertilizer schedules, and disease management.
                  </p>
                </div>
                {profileSuccess && (
                  <span className="text-xs font-bold text-emerald-600 flex items-center gap-1 animate-fade-in">
                    <CheckCircle2 className="w-4 h-4" />
                    <span>Saved!</span>
                  </span>
                )}
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
                <div className="space-y-1">
                  <label className="font-semibold text-slate-700 dark:text-slate-300">Farmer / Account Name</label>
                  <input
                    type="text"
                    value={profileForm.name}
                    onChange={(e) => setProfileForm({ ...profileForm, name: e.target.value })}
                    className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-white"
                  />
                </div>

                <div className="space-y-1">
                  <label className="font-semibold text-slate-700 dark:text-slate-300">State</label>
                  <input
                    type="text"
                    value={profileForm.state}
                    onChange={(e) => setProfileForm({ ...profileForm, state: e.target.value })}
                    placeholder="e.g. Karnataka, Maharashtra"
                    className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-white"
                  />
                </div>

                <div className="space-y-1">
                  <label className="font-semibold text-slate-700 dark:text-slate-300">District & Village</label>
                  <input
                    type="text"
                    value={profileForm.district}
                    onChange={(e) => setProfileForm({ ...profileForm, district: e.target.value })}
                    placeholder="e.g. Mandya, Maddur"
                    className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-white"
                  />
                </div>

                <div className="space-y-1">
                  <label className="font-semibold text-slate-700 dark:text-slate-300">Soil Type</label>
                  <select
                    value={profileForm.soil_type}
                    onChange={(e) => setProfileForm({ ...profileForm, soil_type: e.target.value })}
                    className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-white"
                  >
                    <option value="Red Loam">Red Loam Soil (ಕೆಂಪು ಮಣ್ಣು)</option>
                    <option value="Black Cotton">Black Cotton Soil (ಕಪ್ಪು ಮಣ್ಣು)</option>
                    <option value="Alluvial">Alluvial Soil (ಮೆಕ್ಕಲು ಮಣ್ಣು)</option>
                    <option value="Laterite">Laterite Soil (ಲ್ಯಾಟರೈಟ್ ಮಣ್ಣು)</option>
                    <option value="Sandy Loam">Sandy Loam Soil (ಮರಳು ಮಿಶ್ರಿತ)</option>
                    <option value="Clay">Clay Soil (ಜೇಡಿ ಮಣ್ಣು)</option>
                  </select>
                </div>

                <div className="space-y-1">
                  <label className="font-semibold text-slate-700 dark:text-slate-300">Farm Size (Acres)</label>
                  <input
                    type="number"
                    step="0.5"
                    min="0"
                    value={profileForm.farm_size_acres}
                    onChange={(e) => setProfileForm({ ...profileForm, farm_size_acres: parseFloat(e.target.value) || 0 })}
                    className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-white"
                  />
                </div>

                <div className="space-y-1">
                  <label className="font-semibold text-slate-700 dark:text-slate-300">Farming Methodology</label>
                  <select
                    value={profileForm.farming_type}
                    onChange={(e) => setProfileForm({ ...profileForm, farming_type: e.target.value })}
                    className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-white"
                  >
                    <option value="mixed">Mixed (Organic + Conventional)</option>
                    <option value="organic">Certified Organic (ಸಾವಯವ ಕೃಷಿ)</option>
                    <option value="natural">Zero Budget Natural Farming (ZBNF)</option>
                    <option value="conventional">Integrated Pest Management (IPM)</option>
                  </select>
                </div>

                <div className="space-y-1">
                  <label className="font-semibold text-slate-700 dark:text-slate-300">Primary Crops Grown</label>
                  <input
                    type="text"
                    value={profileForm.primary_crops}
                    onChange={(e) => setProfileForm({ ...profileForm, primary_crops: e.target.value })}
                    placeholder="e.g. Tomato, Chilli, Paddy, Arecanut"
                    className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-white"
                  />
                </div>

                <div className="space-y-1">
                  <label className="font-semibold text-slate-700 dark:text-slate-300">Preferred Language</label>
                  <select
                    value={profileForm.preferred_language}
                    onChange={(e) => setProfileForm({ ...profileForm, preferred_language: e.target.value })}
                    className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-white"
                  >
                    <option value="en">English</option>
                    <option value="kn">ಕನ್ನಡ (Kannada)</option>
                    <option value="hi">हिंदी (Hindi)</option>
                  </select>
                </div>
              </div>

              <div className="pt-2 flex justify-end">
                <button
                  type="submit"
                  disabled={savingProfile}
                  className="px-5 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-xs sm:text-sm shadow-md flex items-center gap-2 cursor-pointer disabled:opacity-50"
                >
                  <Save className="w-4 h-4" />
                  <span>{savingProfile ? 'Saving...' : 'Save Farm Preferences'}</span>
                </button>
              </div>
            </form>
          )}
        </div>
      </div>
    </div>
  );
}

