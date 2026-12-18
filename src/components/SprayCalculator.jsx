import React, { useState, useMemo, useEffect } from 'react';
import {
  X,
  Droplets,
  AlertTriangle,
  Calculator,
  Check,
  Info,
  ShieldAlert,
  BookmarkCheck,
  Sparkles,
} from 'lucide-react';
import { useLanguage } from '../context/LanguageContext';
import { resolvePredictionBaseUrl } from '../config/api';
import {
  calculateChemicalDosage,
  parseVerifiedProductRate,
  SUPPORTED_RATE_UNITS,
} from '../utils/chemicalCalculator';

const PREFS_STORAGE_KEY = 'florascan_calc_prefs';

function loadSavedPrefs(userProfile) {
  let local = {};
  try {
    local = JSON.parse(localStorage.getItem(PREFS_STORAGE_KEY) || '{}') || {};
  } catch {
    local = {};
  }
  const profAcres = Number(userProfile?.farm_size_acres || 0);
  const profTank = Number(userProfile?.sprayer_capacity_l || 0);
  return {
    fieldArea: profAcres > 0 ? String(profAcres) : (local.fieldArea ? String(local.fieldArea) : '1'),
    areaUnit: profAcres > 0 ? 'acres' : (local.areaUnit || 'acres'),
    tankPreset: profTank > 0 ? ([16, 20, 200].includes(profTank) ? profTank : 'custom') : (local.tankPreset ?? 16),
    customTankVolume: profTank > 0 && ![16, 20, 200].includes(profTank) ? profTank : (local.customTankVolume || 100),
    sprayVolumePerHa: local.sprayVolumePerHa || '',
  };
}

export default function SprayCalculator({
  isOpen = false,
  onClose = () => {},
  diagnosisData = null,
  activeIngredients = null,
  isInline = false,
  onCalculationChange = null,
  userProfile = null,
  authToken = null,
  onSavePreferences = null,
}) {
  const { t } = useLanguage();

  const diagnosisStatusRaw = String(
    diagnosisData?.species_resolution?.status ||
      diagnosisData?.chemical_calculator?.diagnosis_status ||
      diagnosisData?.status ||
      'uncertain'
  ).toLowerCase();

  const isDiagnosisEligible = Boolean(
    diagnosisData &&
      diagnosisData.diagnosis_performed !== false &&
      diagnosisData.chemical_treatments_allowed !== false &&
      !diagnosisData.unsupported &&
      !diagnosisData.is_healthy &&
      diagnosisData.status !== 'Healthy'
  );

  const initialVerifiedList = useMemo(() => {
    if (!isDiagnosisEligible) return [];
    const calcProds = diagnosisData?.chemical_calculator?.verified_products;
    if (Array.isArray(calcProds) && calcProds.length > 0) return calcProds;
    if (Array.isArray(activeIngredients) && activeIngredients.length > 0) return activeIngredients;
    if (Array.isArray(diagnosisData?.active_ingredients) && diagnosisData.active_ingredients.length > 0) {
      return diagnosisData.active_ingredients;
    }
    if (Array.isArray(diagnosisData?.chemical_remedies) && diagnosisData.chemical_remedies.length > 0) {
      return diagnosisData.chemical_remedies;
    }
    return [];
  }, [isDiagnosisEligible, diagnosisData, activeIngredients]);

  const [fetchedProducts, setFetchedProducts] = useState([]);
  const verifiedChemicals = initialVerifiedList.length > 0 ? initialVerifiedList : (isDiagnosisEligible ? fetchedProducts : []);

  const initPrefs = useMemo(() => loadSavedPrefs(userProfile), [userProfile]);

  const [selectedChemicalIdx, setSelectedChemicalIdx] = useState(null);
  const [rateMode, setRateMode] = useState('knapsack'); // 'knapsack' | 'broadcast'
  const [manualCalcMode, setManualCalcMode] = useState(false);
  const [customProductName, setCustomProductName] = useState('');
  const [activeIngredientText, setActiveIngredientText] = useState('');
  const [formulation, setFormulation] = useState('');
  const [fieldArea, setFieldArea] = useState(initPrefs.fieldArea);
  const [areaUnit, setAreaUnit] = useState(initPrefs.areaUnit);
  const [applicationRate, setApplicationRate] = useState('');
  const [rateUnit, setRateUnit] = useState('mL/L');
  const [sprayVolumePerHa, setSprayVolumePerHa] = useState(initPrefs.sprayVolumePerHa);
  const [tankPreset, setTankPreset] = useState(initPrefs.tankPreset);
  const [customTankVolume, setCustomTankVolume] = useState(initPrefs.customTankVolume);
  const [maxRatePerHa, setMaxRatePerHa] = useState('');
  const [productPrice, setProductPrice] = useState('');
  const [priceUnit, setPriceUnit] = useState('per_liter');
  const [packageSize, setPackageSize] = useState('1000');
  const [prefsSavedMsg, setPrefsSavedMsg] = useState('');
  const [serverResult, setServerResult] = useState(null);
  const [serverError, setServerError] = useState('');

  const cropName = diagnosisData?.crop || 'Not Assessed';
  const diseaseName = isDiagnosisEligible
    ? (diagnosisData?.disease || 'Not Assessed')
    : (diagnosisData?.is_healthy || diagnosisData?.status === 'Healthy'
        ? 'Healthy Foliage (No Spray Needed)'
        : 'Requires Verification');

  // Auto-fetch verified products from backend registry when diagnosis is eligible but inline array lacked full product_ids
  useEffect(() => {
    let active = true;
    if (!isOpen && !isInline) return;
    if (!isDiagnosisEligible || initialVerifiedList.some((p) => p.product_id)) {
      return;
    }
    resolvePredictionBaseUrl()
      .then((base) =>
        fetch(
          `${base}/api/agriculture/products?crop=${encodeURIComponent(diagnosisData?.crop || '')}&disease=${encodeURIComponent(diagnosisData?.disease || '')}`
        )
      )
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (active && d?.success && Array.isArray(d.products)) {
          setFetchedProducts(d.products);
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [isOpen, isInline, isDiagnosisEligible, initialVerifiedList, diagnosisData]);

  // Sync saved farm profile size / tank when profile updates
  useEffect(() => {
    const p = loadSavedPrefs(userProfile);
    if (Number(userProfile?.farm_size_acres) > 0) {
      setFieldArea(p.fieldArea);
      setAreaUnit(p.areaUnit);
    }
    if (Number(userProfile?.sprayer_capacity_l) > 0) {
      setTankPreset(p.tankPreset);
      setCustomTankVolume(p.customTankVolume);
    }
  }, [userProfile]);

  // Reset product confirmation when scan changes (never auto-commit an unconfirmed chemical)
  useEffect(() => {
    setSelectedChemicalIdx(null);
    setManualCalcMode(false);
    setServerResult(null);
    setServerError('');
  }, [diagnosisData?.report_id, diagnosisData?.scan_id, diagnosisData?.disease]);

  const selectedChemical =
    !manualCalcMode && selectedChemicalIdx !== null ? verifiedChemicals[selectedChemicalIdx] : null;

  // Auto-fill verified formulation, concentration, label rate, spray volume (ONLY if label specifies one), and max cap when user confirms a product
  useEffect(() => {
    if (!selectedChemical || manualCalcMode) return;
    const isQualitative =
      selectedChemical.regulatory_status === 'Verification Required' || selectedChemical.label_verified === false;
    setFormulation(selectedChemical.formulation || selectedChemical.frac_group || 'Registered Formulation');
    setActiveIngredientText(selectedChemical.active_ingredient || selectedChemical.name || '');

    if (isQualitative) {
      setApplicationRate('');
      setMaxRatePerHa('');
      return;
    }

    const parsed = parseVerifiedProductRate(selectedChemical, rateMode);
    if (parsed) {
      setApplicationRate(String(parsed.rate));
      setRateUnit(parsed.rateUnit);
      setPriceUnit(parsed.rateUnit.startsWith('g') ? 'per_kg' : 'per_liter');
      if (parsed.sprayVolumePerHa != null) {
        setSprayVolumePerHa(String(parsed.sprayVolumePerHa));
      }
    } else if (rateMode === 'broadcast') {
      // Fallback gracefully if product only has knapsack verified rate
      const fallbackK = parseVerifiedProductRate(selectedChemical, 'knapsack');
      if (fallbackK) {
        setRateMode('knapsack');
        setApplicationRate(String(fallbackK.rate));
        setRateUnit(fallbackK.rateUnit);
      }
    }
    setMaxRatePerHa(
      selectedChemical.max_application_rate != null &&
        rateMode === 'broadcast' &&
        selectedChemical.max_rate_unit
        ? String(selectedChemical.max_application_rate)
        : ''
    );
  }, [selectedChemical, manualCalcMode, rateMode]);

  const activeTankVolume =
    tankPreset === 'custom' ? Math.max(1, Number(customTankVolume) || 1) : Number(tankPreset);

  // Reactive client calculation (exact formulas synced with backend Decimal engine)
  const localCalculation = useMemo(() => {
    if (!manualCalcMode && !selectedChemical) {
      return {
        valid: false,
        needsProductSelection: true,
        errors: [
          isDiagnosisEligible
            ? 'Select one verified product above to auto-load its registered label rate and compute quantities.'
            : 'Verified chemical recommendation is withheld for this scan. Use Calculation-Only Mode below only if you have independently verified a product label.',
        ],
        warnings: [],
      };
    }

    if (
      selectedChemical &&
      (selectedChemical.regulatory_status === 'Verification Required' || selectedChemical.label_verified === false)
    ) {
      return {
        valid: false,
        errors: [
          `"${selectedChemical.product_name || selectedChemical.name}" requires manual verification (${selectedChemical.dosage_knapsack || 'non-standard label dosage'}). Follow the official label instructions directly.`,
        ],
        warnings: [],
      };
    }

    const effName = manualCalcMode
      ? customProductName.trim()
      : (selectedChemical?.product_name || selectedChemical?.name || '');

    if (!effName || !formulation.trim()) {
      return {
        valid: false,
        errors: ['Product name and formulation are required before calculating.'],
        warnings: [],
      };
    }

    return calculateChemicalDosage({
      fieldArea,
      areaUnit,
      applicationRate,
      rateUnit,
      sprayVolumePerHa: sprayVolumePerHa.trim() === '' ? null : sprayVolumePerHa,
      tankCapacity: activeTankVolume,
      maxRatePerHa: maxRatePerHa.trim() === '' ? null : maxRatePerHa,
      productPricePerUnit: productPrice.trim() === '' ? null : productPrice,
      priceUnit,
      packageSize: Number(packageSize) || 1000,
    });
  }, [
    manualCalcMode,
    selectedChemical,
    isDiagnosisEligible,
    customProductName,
    formulation,
    fieldArea,
    areaUnit,
    applicationRate,
    rateUnit,
    sprayVolumePerHa,
    activeTankVolume,
    maxRatePerHa,
    productPrice,
    priceUnit,
    packageSize,
  ]);

  // Authoritative server verification for verified product_ids (never trusts frontend verification flags)
  useEffect(() => {
    if (!localCalculation.valid || !selectedChemical?.product_id || manualCalcMode) {
      setServerResult(null);
      setServerError('');
      return;
    }
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const base = await resolvePredictionBaseUrl();
        const headers = { 'Content-Type': 'application/json' };
        if (authToken) headers.Authorization = `Bearer ${authToken}`;
        const res = await fetch(`${base}/api/agriculture/dosage/calculate`, {
          method: 'POST',
          headers,
          signal: controller.signal,
          body: JSON.stringify({
            crop: cropName,
            disease: diseaseName,
            product_id: selectedChemical.product_id,
            rate_mode: rateMode,
            field_area: fieldArea,
            area_unit: areaUnit,
            spray_volume_l_per_ha: sprayVolumePerHa.trim() === '' ? null : sprayVolumePerHa,
            tank_capacity: activeTankVolume,
            product_price: productPrice.trim() === '' ? null : productPrice,
            price_unit: priceUnit,
            package_size: packageSize,
          }),
        });
        const d = await res.json();
        if (res.ok && d.success && d.calculation) {
          setServerResult(d.calculation);
          setServerError('');
        } else {
          setServerResult(null);
          if (d?.error) setServerError(d.error);
        }
      } catch {
        // Keep exact reactive local math when offline/aborted
      }
    }, 220);

    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [
    localCalculation.valid,
    selectedChemical,
    manualCalcMode,
    rateMode,
    fieldArea,
    areaUnit,
    sprayVolumePerHa,
    activeTankVolume,
    productPrice,
    priceUnit,
    packageSize,
    cropName,
    diseaseName,
    authToken,
  ]);

  const effectiveSummary = useMemo(() => {
    if (!localCalculation.valid) return null;
    const s = serverResult || localCalculation;
    const productName =
      s.product_name ||
      (manualCalcMode ? customProductName.trim() : selectedChemical?.product_name || selectedChemical?.name);
    const activeIngredient =
      s.active_ingredient ||
      (manualCalcMode ? activeIngredientText.trim() || productName : selectedChemical?.active_ingredient || productName);

    return {
      valid: true,
      sourceMode: s.source_mode || (manualCalcMode ? 'calculation_only_unverified' : 'verified_label'),
      cropName,
      diseaseName,
      productId: selectedChemical?.product_id || null,
      productName,
      activeIngredient,
      formulation: s.formulation || formulation,
      fieldArea: Number(fieldArea),
      areaUnit,
      areaHectares: s.area_hectares ?? localCalculation.areaHectares,
      applicationRate: Number(s.application_rate ?? applicationRate),
      rateUnit: s.rate_unit || rateUnit,
      sprayVolumePerHa: s.spray_volume_l_per_ha ?? (sprayVolumePerHa.trim() === '' ? null : Number(sprayVolumePerHa)),
      tankCapacity: activeTankVolume,
      totalProductDisplay: s.total_product_display || localCalculation.totalProductDisplay,
      totalWaterLiters: s.total_water_liters !== undefined ? s.total_water_liters : localCalculation.totalWaterLiters,
      tankLoads: s.tank_loads !== undefined ? s.tank_loads : localCalculation.tankLoads,
      fullTanks: s.full_tanks !== undefined ? s.full_tanks : localCalculation.fullTanks,
      partialTankWater: s.partial_tank_water !== undefined ? s.partial_tank_water : localCalculation.partialTankWater,
      productPerFullTankDisplay: s.product_per_full_tank_display ?? localCalculation.productPerFullTankDisplay,
      productForPartialTankDisplay: s.product_for_partial_tank_display ?? localCalculation.productForPartialTankDisplay,
      estimatedCost: s.estimated_cost !== undefined ? s.estimated_cost : localCalculation.estimatedCost,
      labelSource: s.label_source || selectedChemical?.source_document || 'User-supplied label',
      safetyNotice: s.safety_notice || localCalculation.safetyNotice,
      formulaNote: s.formula_note || localCalculation.formulaNote,
      warnings: s.warnings || localCalculation.warnings || [],
    };
  }, [
    localCalculation,
    serverResult,
    manualCalcMode,
    customProductName,
    activeIngredientText,
    selectedChemical,
    cropName,
    diseaseName,
    formulation,
    fieldArea,
    areaUnit,
    applicationRate,
    rateUnit,
    sprayVolumePerHa,
    activeTankVolume,
  ]);

  useEffect(() => {
    if (onCalculationChange) {
      onCalculationChange(effectiveSummary);
    }
  }, [effectiveSummary, onCalculationChange]);

  const handleSavePrefs = async () => {
    const prefs = { fieldArea, areaUnit, tankPreset, customTankVolume, sprayVolumePerHa };
    try {
      localStorage.setItem(PREFS_STORAGE_KEY, JSON.stringify(prefs));
    } catch {}
    if (onSavePreferences) {
      const acres =
        areaUnit === 'acres'
          ? Number(fieldArea) || 0
          : areaUnit === 'hectares'
          ? (Number(fieldArea) || 0) / 0.40468564224
          : (Number(fieldArea) || 0) * 0.0002471054;
      await onSavePreferences({ farm_size_acres: Number(acres.toFixed(2)), sprayer_capacity_l: activeTankVolume }).catch(() => {});
    }
    setPrefsSavedMsg('Farm field & tank preferences saved.');
    setTimeout(() => setPrefsSavedMsg(''), 3000);
  };

  const content = (
    <div className="space-y-5 text-slate-800 dark:text-slate-100">
      {!isInline && (
        <div className="flex items-center justify-between pb-3 border-b border-slate-200 dark:border-slate-800">
          <div className="flex items-center gap-2.5">
            <div className="w-10 h-10 rounded-xl bg-emerald-100 dark:bg-emerald-950/80 border border-emerald-300 dark:border-emerald-500/40 flex items-center justify-center text-emerald-600 dark:text-emerald-400">
              <Calculator className="w-5 h-5" />
            </div>
            <div>
              <h3 className="text-base sm:text-lg font-bold text-slate-900 dark:text-white leading-tight">
                {t('sprayCalcTitle') || 'Smart Agricultural Dosage Calculator'}
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Verified label auto-fill · Reactive field &amp; tank-split dosage calculations
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-2 rounded-xl text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
            aria-label="Close"
          >
            <X className="w-5 h-5" />
          </button>
        </div>
      )}

      {/* SECTION A — AUTOMATIC CROP & DIAGNOSIS INFORMATION */}
      <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-slate-850 border border-slate-200 dark:border-slate-800 grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
        <div>
          <span className="text-[10px] uppercase font-bold text-slate-400 block">Crop Identified</span>
          <strong className="text-sm text-slate-900 dark:text-white">{cropName}</strong>
        </div>
        <div>
          <span className="text-[10px] uppercase font-bold text-slate-400 block">Target Disease</span>
          <strong className="text-sm text-slate-900 dark:text-white">{diseaseName}</strong>
        </div>
        <div>
          <span className="text-[10px] uppercase font-bold text-slate-400 block">Diagnosis Status</span>
          <span className={`inline-block mt-0.5 text-[11px] font-bold uppercase px-2 py-0.5 rounded-full ${
            isDiagnosisEligible
              ? 'bg-emerald-100 dark:bg-emerald-950 text-emerald-700 dark:text-emerald-300'
              : 'bg-amber-100 dark:bg-amber-950 text-amber-800 dark:text-amber-300'
          }`}>
            {diagnosisStatusRaw}
          </span>
        </div>
      </div>

      {/* SECTION B — VERIFIED TREATMENT SELECTION OR SAFE CALCULATION-ONLY MODE */}
      <div className="space-y-2.5">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <label className="text-xs font-bold uppercase tracking-wider text-slate-600 dark:text-slate-400">
            Section B · {isDiagnosisEligible && !manualCalcMode ? 'Select Verified Treatment Product' : 'Calculation-Only Mode (Manual Label Input)'}
          </label>
          {isDiagnosisEligible && (
            <button
              type="button"
              onClick={() => {
                setManualCalcMode((v) => !v);
                setSelectedChemicalIdx(null);
              }}
              className="text-[11px] font-bold text-emerald-600 dark:text-emerald-400 hover:underline cursor-pointer"
            >
              {manualCalcMode ? '← Back to verified scan products' : 'Switch to Calculation-Only Manual Mode'}
            </button>
          )}
        </div>

        {isDiagnosisEligible && !manualCalcMode && verifiedChemicals.length > 0 ? (
          <>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              {verifiedChemicals.map((chem, idx) => {
                const qualOnly = chem.regulatory_status === 'Verification Required' || chem.label_verified === false;
                const selected = selectedChemicalIdx === idx;
                return (
                  <button
                    key={chem.product_id || idx}
                    type="button"
                    onClick={() => setSelectedChemicalIdx(idx)}
                    className={`p-3 rounded-xl border text-left transition-all cursor-pointer flex flex-col justify-between gap-1.5 ${
                      selected
                        ? 'bg-emerald-50 dark:bg-emerald-950/40 border-emerald-500 ring-2 ring-emerald-500/20'
                        : 'bg-white dark:bg-slate-850 border-slate-200 dark:border-slate-800 hover:border-emerald-300'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <strong className="text-xs font-bold text-slate-900 dark:text-white block">{chem.product_name || chem.name}</strong>
                        <span className="text-[10px] text-slate-500 dark:text-slate-400">
                          {chem.active_ingredient || ''} · {chem.formulation || chem.frac_group || ''}
                        </span>
                      </div>
                      {selected && <Check className="w-4 h-4 text-emerald-600 flex-shrink-0" />}
                    </div>
                    <div className="text-[11px] flex items-center justify-between flex-wrap gap-1 pt-1 border-t border-slate-100 dark:border-slate-800">
                      <span className="font-mono font-bold text-emerald-700 dark:text-emerald-400">
                        {chem.dosage_knapsack || chem.dosage_broadcast}
                      </span>
                      <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded ${qualOnly ? 'bg-amber-100 text-amber-800' : 'bg-emerald-100 text-emerald-800'}`}>
                        {qualOnly ? 'Verification Required' : 'Verified Label'}
                      </span>
                    </div>
                    <div className="text-[10px] text-slate-400 truncate">
                      {chem.registered_crop || cropName} · {chem.registered_disease || diseaseName} · PHI: {chem.phi || 'See label'}
                    </div>
                  </button>
                );
              })}
            </div>

            {selectedChemical && selectedChemical.broadcast_rate != null && selectedChemical.application_rate != null && (
              <div className="flex items-center gap-2 text-xs pt-1 flex-wrap">
                <span className="font-semibold text-slate-600 dark:text-slate-400">Label Rate Mode:</span>
                {['knapsack', 'broadcast'].map((m) => (
                  <button
                    key={m}
                    type="button"
                    onClick={() => setRateMode(m)}
                    className={`px-3 py-1 rounded-lg text-[11px] font-bold border cursor-pointer ${
                      rateMode === m
                        ? 'bg-emerald-600 text-white border-emerald-600'
                        : 'bg-white dark:bg-slate-800 text-slate-700 dark:text-slate-300 border-slate-300 dark:border-slate-700'
                    }`}
                  >
                    {m === 'knapsack'
                      ? `Per Liter (${selectedChemical.application_rate} ${selectedChemical.rate_unit})`
                      : `Broadcast/Ha (${selectedChemical.broadcast_rate} ${selectedChemical.broadcast_unit})`}
                  </button>
                ))}
              </div>
            )}

            {selectedChemical && (
              <div className="p-2.5 rounded-lg bg-slate-50 dark:bg-slate-850 border border-slate-200 dark:border-slate-800 text-[11px] text-slate-600 dark:text-slate-300 space-y-0.5">
                <div><strong>Auto-filled Formulation:</strong> {formulation} ({selectedChemical.concentration || 'Per label'})</div>
                <div><strong>Source:</strong> {selectedChemical.source_document || 'Extension Advisory'} · PHI: {selectedChemical.phi} · REI: {selectedChemical.rei}</div>
              </div>
            )}
          </>
        ) : (
          <div className="p-3.5 rounded-xl bg-amber-50/70 dark:bg-amber-950/30 border border-amber-300 dark:border-amber-700 space-y-2.5 text-xs">
            <div className="flex items-start gap-2 text-amber-900 dark:text-amber-200">
              <ShieldAlert className="w-4 h-4 flex-shrink-0 mt-0.5" />
              <span>
                <strong>Calculation-Only Mode (Not an AI Treatment Recommendation):</strong> Diagnosis status is <em>{diagnosisStatusRaw}</em> or manual label entry was chosen. Enter details strictly from an approved product label you have verified.
              </span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
              <input
                type="text"
                value={customProductName}
                onChange={(e) => setCustomProductName(e.target.value)}
                placeholder="Verified Product Name *"
                className="bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 rounded-lg px-3 py-2 text-xs"
              />
              <input
                type="text"
                value={formulation}
                onChange={(e) => setFormulation(e.target.value)}
                placeholder="Formulation (e.g. 720 SC, 75 WG) *"
                className="bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 rounded-lg px-3 py-2 text-xs"
              />
              <div className="flex gap-1">
                <input
                  type="number"
                  min="0"
                  step="any"
                  value={applicationRate}
                  onChange={(e) => setApplicationRate(e.target.value)}
                  placeholder="Label Rate *"
                  className="w-full bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 rounded-lg px-2.5 py-2 text-xs font-mono font-bold"
                />
                <select
                  value={rateUnit}
                  onChange={(e) => setRateUnit(e.target.value)}
                  className="bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 rounded-lg px-2 py-2 text-xs"
                >
                  {SUPPORTED_RATE_UNITS.map((u) => (
                    <option key={u} value={u}>{u}</option>
                  ))}
                </select>
              </div>
            </div>
          </div>
        )}
      </div>

      {/* SECTION C — FARM INFORMATION */}
      <div className="p-4 rounded-xl bg-slate-50 dark:bg-slate-850 border border-slate-200 dark:border-slate-800 space-y-3 text-xs">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <strong className="uppercase tracking-wider text-slate-700 dark:text-slate-300">Section C · Farm &amp; Sprayer Details</strong>
          <button
            type="button"
            onClick={handleSavePrefs}
            className="inline-flex items-center gap-1 text-[11px] font-bold text-emerald-600 dark:text-emerald-400 hover:underline cursor-pointer"
          >
            <BookmarkCheck className="w-3.5 h-3.5" /> Save field/tank defaults
          </button>
        </div>
        {prefsSavedMsg && <p className="text-[11px] font-bold text-emerald-600">{prefsSavedMsg}</p>}

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label className="block font-bold text-slate-700 dark:text-slate-300 mb-1">How large is your field?</label>
            <div className="flex gap-1.5">
              <select
                value={areaUnit}
                onChange={(e) => setAreaUnit(e.target.value)}
                className="bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 rounded-xl px-2.5 py-2 text-xs font-bold"
              >
                <option value="acres">Acres</option>
                <option value="hectares">Hectares</option>
                <option value="sq_meters">Sq Meters</option>
              </select>
              <input
                type="number"
                min="0"
                step="any"
                value={fieldArea}
                onChange={(e) => setFieldArea(e.target.value)}
                placeholder="Enter Area"
                className="w-full bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 rounded-xl px-3 py-2 text-xs font-mono font-bold"
              />
            </div>
          </div>

          <div>
            <label className="block font-bold text-slate-700 dark:text-slate-300 mb-1">Select your spray tank capacity.</label>
            <div className="flex gap-1.5 flex-wrap">
              {[16, 20, 200, 'custom'].map((preset) => (
                <button
                  key={preset}
                  type="button"
                  onClick={() => setTankPreset(preset)}
                  className={`px-3 py-2 rounded-xl border font-bold text-xs cursor-pointer ${
                    tankPreset === preset
                      ? 'bg-emerald-600 text-white border-emerald-600'
                      : 'bg-white dark:bg-slate-900 border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-200'
                  }`}
                >
                  {preset === 'custom' ? 'Custom' : `${preset} L`}
                </button>
              ))}
            </div>
            {tankPreset === 'custom' && (
              <input
                type="number"
                min="1"
                value={customTankVolume}
                onChange={(e) => setCustomTankVolume(Math.max(1, Number(e.target.value) || 1))}
                placeholder="Tank Liters"
                className="mt-1.5 w-full bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 rounded-xl px-3 py-1.5 text-xs font-mono"
              />
            )}
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <div>
            <label className="block font-bold text-slate-600 dark:text-slate-400 mb-1">
              Confirmed Spray Volume (L/ha) {['mL/hectare', 'g/hectare'].includes(rateUnit) ? '(Optional)' : '*'}
            </label>
            <input
              type="number"
              min="0"
              step="any"
              value={sprayVolumePerHa}
              onChange={(e) => setSprayVolumePerHa(e.target.value)}
              placeholder={['mL/hectare', 'g/hectare'].includes(rateUnit) ? 'Leave blank if unknown' : 'Required e.g. 400 or 500'}
              className="w-full bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 rounded-xl px-3 py-2 text-xs font-mono font-bold"
            />
          </div>

          <div>
            <label className="block font-bold text-slate-600 dark:text-slate-400 mb-1">Optional Product Price</label>
            <div className="flex gap-1">
              <input
                type="number"
                min="0"
                step="any"
                value={productPrice}
                onChange={(e) => setProductPrice(e.target.value)}
                placeholder="Price"
                className="w-full bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 rounded-xl px-2.5 py-2 text-xs font-mono"
              />
              <select
                value={priceUnit}
                onChange={(e) => setPriceUnit(e.target.value)}
                className="bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 rounded-xl px-2 py-2 text-xs"
              >
                <option value="per_liter">/ Liter</option>
                <option value="per_kg">/ Kg</option>
                <option value="per_package">/ Pack</option>
              </select>
            </div>
          </div>

          {priceUnit === 'per_package' && (
            <div>
              <label className="block font-bold text-slate-600 dark:text-slate-400 mb-1">Package Size (mL or g)</label>
              <input
                type="number"
                min="1"
                step="any"
                value={packageSize}
                onChange={(e) => setPackageSize(e.target.value)}
                className="w-full bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 rounded-xl px-3 py-2 text-xs font-mono"
              />
            </div>
          )}
        </div>
      </div>

      {/* SECTION D — REACTIVE AUTOMATIC CALCULATION SUMMARY CARDS */}
      {!effectiveSummary ? (
        <div className="p-4 rounded-2xl bg-slate-100 dark:bg-slate-850 border border-slate-300 dark:border-slate-700 text-xs space-y-1">
          <strong className="text-slate-900 dark:text-white block">Waiting for Required Information</strong>
          {(serverError ? [serverError] : localCalculation.errors).map((err, i) => (
            <p key={i} className="text-amber-800 dark:text-amber-300">• {err}</p>
          ))}
        </div>
      ) : (
        <div className="p-4 sm:p-5 rounded-2xl bg-gradient-to-br from-emerald-50 via-white to-slate-50 dark:from-emerald-950/40 dark:via-slate-850 dark:to-slate-900 border-2 border-emerald-500/40 shadow-md space-y-3">
          <div className="flex items-center justify-between border-b border-emerald-200/60 dark:border-emerald-500/20 pb-2 flex-wrap gap-2">
            <div className="flex items-center gap-2">
              <Droplets className="w-5 h-5 text-emerald-600 dark:text-emerald-400" />
              <span className="text-xs font-bold uppercase tracking-wider text-emerald-800 dark:text-emerald-300">
                Smart Agricultural Dosage Calculation
              </span>
              {serverResult && (
                <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-emerald-100 dark:bg-emerald-900 text-emerald-800 dark:text-emerald-200 inline-flex items-center gap-1">
                  <Sparkles className="w-3 h-3" /> Server Decimal Verified
                </span>
              )}
            </div>
            <span className="text-xs font-mono font-bold text-slate-600 dark:text-slate-300">
              {effectiveSummary.areaHectares} ha
            </span>
          </div>

          {effectiveSummary.warnings?.length > 0 && (
            <div className="p-2.5 rounded-lg bg-amber-100 dark:bg-amber-950/60 border border-amber-400 text-amber-950 dark:text-amber-200 text-[11px] font-semibold">
              {effectiveSummary.warnings.map((w, idx) => <p key={idx}>⚠️ {w}</p>)}
            </div>
          )}

          <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
            <div className="bg-white/95 dark:bg-slate-900 p-3 rounded-xl border border-emerald-200 dark:border-emerald-500/20">
              <span className="text-[10px] uppercase font-bold text-slate-500 block">1. Total Product Required</span>
              <strong className="text-lg font-black font-mono text-emerald-600 dark:text-emerald-400">{effectiveSummary.totalProductDisplay}</strong>
            </div>

            <div className="bg-white/95 dark:bg-slate-900 p-3 rounded-xl border border-emerald-200 dark:border-emerald-500/20">
              <span className="text-[10px] uppercase font-bold text-slate-500 block">2. Total Spray Water</span>
              <strong className="text-lg font-black font-mono text-slate-900 dark:text-white">
                {effectiveSummary.totalWaterLiters !== null ? `${effectiveSummary.totalWaterLiters} L` : 'Not Specified'}
              </strong>
            </div>

            <div className="bg-white/95 dark:bg-slate-900 p-3 rounded-xl border border-emerald-200 dark:border-emerald-500/20">
              <span className="text-[10px] uppercase font-bold text-slate-500 block">3. Sprayer Tanks Required</span>
              <strong className="text-lg font-black font-mono text-slate-900 dark:text-white">
                {effectiveSummary.tankLoads !== null ? `${effectiveSummary.tankLoads} loads` : 'N/A'}
              </strong>
            </div>

            <div className="bg-white/95 dark:bg-slate-900 p-3 rounded-xl border border-emerald-200 dark:border-emerald-500/20">
              <span className="text-[10px] uppercase font-bold text-slate-500 block">4. Product Per Full Tank</span>
              <strong className="text-base font-black font-mono text-emerald-700 dark:text-emerald-300">
                {effectiveSummary.productPerFullTankDisplay || 'N/A'}
              </strong>
              <span className="text-[10px] text-slate-500 block">{effectiveSummary.fullTanks ?? 0} × {activeTankVolume} L tank</span>
            </div>

            <div className="bg-white/95 dark:bg-slate-900 p-3 rounded-xl border border-emerald-200 dark:border-emerald-500/20">
              <span className="text-[10px] uppercase font-bold text-slate-500 block">5. Final Partial Tank</span>
              <strong className="text-base font-black font-mono text-slate-900 dark:text-white">
                {effectiveSummary.partialTankWater > 0 ? effectiveSummary.productForPartialTankDisplay : 'None'}
              </strong>
              <span className="text-[10px] text-slate-500 block">
                {effectiveSummary.partialTankWater > 0 ? `${effectiveSummary.partialTankWater} L water` : 'Exact full tank fit'}
              </span>
            </div>

            <div className="bg-white/95 dark:bg-slate-900 p-3 rounded-xl border border-emerald-200 dark:border-emerald-500/20">
              <span className="text-[10px] uppercase font-bold text-slate-500 block">6. Estimated Cost</span>
              <strong className="text-base font-black font-mono text-blue-600 dark:text-blue-400">
                {effectiveSummary.estimatedCost != null ? effectiveSummary.estimatedCost : 'Enter price'}
              </strong>
              <span className="text-[10px] text-slate-500 block">Based on user price input</span>
            </div>
          </div>

          <div className="text-[11px] text-slate-600 dark:text-slate-300 flex items-center gap-2 font-mono">
            <Info className="w-4 h-4 text-emerald-600 flex-shrink-0" />
            <span>{effectiveSummary.formulaNote}</span>
          </div>
        </div>
      )}

      {/* Safety Notice */}
      <div className="p-3.5 rounded-xl bg-amber-50 dark:bg-amber-950/30 border border-amber-300 dark:border-amber-500/40 text-amber-900 dark:text-amber-200 text-xs flex items-start gap-3">
        <AlertTriangle className="w-5 h-5 text-amber-600 flex-shrink-0 mt-0.5" />
        <div className="space-y-1">
          <strong className="font-bold block">⚠️ Verified Label &amp; Regulatory Safety Notice</strong>
          <p className="leading-relaxed">Calculations are based on the selected product&apos;s verified label instructions. Always follow local regulations and the product label.</p>
        </div>
      </div>
    </div>
  );

  if (isInline) {
    return (
      <div className="p-5 rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-sm">
        {content}
      </div>
    );
  }

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/70 backdrop-blur-sm overflow-y-auto">
      <div
        className="relative w-full max-w-3xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-3xl p-6 shadow-2xl my-8 max-h-[92vh] overflow-y-auto"
        role="dialog"
        aria-modal="true"
      >
        {content}
      </div>
    </div>
  );
}
