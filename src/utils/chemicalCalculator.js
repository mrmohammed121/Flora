/**
 * src/utils/chemicalCalculator.js
 * Shared verified label-based agricultural chemical dosage & tank-load engine.
 * Matches backend dosage_engine.py constants & validation strictly (never invents rates or spray volume).
 */

export const AREA_TO_HECTARES = {
  hectares: 1,
  acres: 0.40468564224,
  sq_meters: 0.0001,
};

export const SUPPORTED_RATE_UNITS = ['mL/L', 'g/L', 'mL/hectare', 'g/hectare', '%'];

function roundFixed(val, decimals = 2) {
  const factor = Math.pow(10, decimals);
  return Math.round((val + Number.EPSILON) * factor) / factor;
}

/**
 * Extracts verified rate & unit ONLY from explicit backend registry fields or verified label strings.
 * Returns null if no verified numeric rate exists (e.g., qualitative trunk-injection labels).
 */
export function parseVerifiedProductRate(product, mode = 'knapsack') {
  if (!product) return null;
  if (product.regulatory_status === 'Verification Required' || product.label_verified === false) {
    return null;
  }

  if (mode === 'broadcast' && product.broadcast_rate != null && product.broadcast_unit) {
    return {
      rate: Number(product.broadcast_rate),
      rateUnit: product.broadcast_unit,
      sprayVolumePerHa: product.verified_spray_volume_l_per_ha ?? null,
      sourceText: product.dosage_broadcast || `${product.broadcast_rate} ${product.broadcast_unit}`,
    };
  }
  if (mode === 'knapsack' && product.application_rate != null && product.rate_unit) {
    return {
      rate: Number(product.application_rate),
      rateUnit: product.rate_unit,
      sprayVolumePerHa: product.verified_spray_volume_l_per_ha ?? null,
      sourceText: product.dosage_knapsack || `${product.application_rate} ${product.rate_unit}`,
    };
  }

  const knap = String(product.dosage_knapsack || '').trim();
  const broad = String(product.dosage_broadcast || '').trim();

  if (mode !== 'broadcast' && knap && !/n\/a|follow|check|per tree|soil drench|\+/i.test(knap)) {
    const nums = knap.match(/(\d+(?:\.\d+)?)/g);
    if (nums && nums.length > 0) {
      const rateVal = nums.length >= 2 ? (parseFloat(nums[0]) + parseFloat(nums[1])) / 2 : parseFloat(nums[0]);
      const unit = /\bml\b/i.test(knap) ? 'mL/L' : 'g/L';
      return { rate: roundFixed(rateVal, 3), rateUnit: unit, sprayVolumePerHa: null, sourceText: knap };
    }
  }
  if (broad && !/n\/a|follow|check|trunk injection/i.test(broad)) {
    const mVol = broad.match(/in\s+(\d+(?:\.\d+)?)\s*l\s*water/i);
    const vol = mVol ? parseFloat(mVol[1]) : null;
    const ratePart = mVol ? broad.slice(0, mVol.index) : broad.split('(')[0];
    const nums = ratePart.match(/(\d+(?:\.\d+)?)/g);
    if (nums && nums.length > 0) {
      let rateVal = nums.length >= 2 ? (parseFloat(nums[0]) + parseFloat(nums[1])) / 2 : parseFloat(nums[0]);
      let unit = 'mL/hectare';
      if (/kg\/ha/i.test(ratePart)) {
        rateVal *= 1000;
        unit = 'g/hectare';
      } else if (/\bl\/ha/i.test(ratePart) && !/ml\/ha/i.test(ratePart)) {
        rateVal *= 1000;
        unit = 'mL/hectare';
      } else if (/g\/ha/i.test(ratePart)) {
        unit = 'g/hectare';
      }
      return { rate: roundFixed(rateVal, 2), rateUnit: unit, sprayVolumePerHa: vol, sourceText: broad };
    }
  }
  return null;
}

export function formatProductAmount(val, isMass) {
  if (!Number.isFinite(val) || val < 0) return 'N/A';
  if (isMass) {
    return val >= 1000 ? `${(val / 1000).toFixed(2)} kg (${Math.round(val)} g)` : `${Number(val.toFixed(1))} g`;
  }
  return val >= 1000 ? `${(val / 1000).toFixed(2)} L (${Math.round(val)} mL)` : `${Number(val.toFixed(1))} mL`;
}

/**
 * Pure deterministic spray dosage calculation matching backend Decimal arithmetic.
 */
export function calculateChemicalDosage({
  fieldArea,
  areaUnit = 'acres',
  applicationRate,
  rateUnit = 'mL/hectare',
  sprayVolumePerHa = null,
  tankCapacity = 16,
  maxRatePerHa = null,
  productPricePerUnit = null,
  priceUnit = 'per_liter',
  packageSize = 1000,
  priceUnitSize = null, // backward compat alias
}) {
  const errors = [];
  const warnings = [];

  const areaFactor = AREA_TO_HECTARES[areaUnit];
  if (!areaFactor) errors.push('Unsupported area unit. Use acres, hectares, or sq_meters.');

  const numArea = Number(fieldArea);
  if (!Number.isFinite(numArea) || numArea <= 0) errors.push('Enter a valid positive field area.');

  const numRate = Number(applicationRate);
  if (!Number.isFinite(numRate) || numRate <= 0) {
    errors.push('Verified label application rate is required before calculating.');
  }

  if (!SUPPORTED_RATE_UNITS.includes(rateUnit)) {
    errors.push('Unsupported application rate unit.');
  }

  const isAreaRate = rateUnit === 'mL/hectare' || rateUnit === 'g/hectare';
  const isConcentration = rateUnit === 'mL/L' || rateUnit === 'g/L' || rateUnit === '%';
  const isMass = rateUnit === 'g/L' || rateUnit === 'g/hectare';

  const hasSprayVol = sprayVolumePerHa !== null && sprayVolumePerHa !== '' && Number(sprayVolumePerHa) > 0;
  const numSprayVol = hasSprayVol ? Number(sprayVolumePerHa) : null;
  if (sprayVolumePerHa !== null && sprayVolumePerHa !== '' && (!Number.isFinite(Number(sprayVolumePerHa)) || Number(sprayVolumePerHa) <= 0)) {
    errors.push('Spray volume per hectare must be a positive number.');
  }

  if (isConcentration && !hasSprayVol) {
    errors.push('Verified or confirmed spray water volume (L/ha) is required for concentration rates (mL/L, g/L, or %).');
  }

  const numTank = Number(tankCapacity);
  if (hasSprayVol && (!Number.isFinite(numTank) || numTank <= 0)) {
    errors.push('Sprayer tank capacity must be greater than zero.');
  }

  if (rateUnit === '%' && numRate > 25) {
    warnings.push('Concentration above 25% is unusually high; re-verify the product label carefully.');
  }

  if (errors.length > 0) {
    return { valid: false, errors, warnings };
  }

  const areaHaExact = numArea * areaFactor;
  const totalWaterLiters = hasSprayVol ? roundFixed(numSprayVol * areaHaExact, 2) : null;

  let totalProduct = 0;
  let formulaNote = '';
  if (isAreaRate) {
    totalProduct = roundFixed(numRate * areaHaExact, 2);
    formulaNote = `${numRate} ${rateUnit} × ${areaHaExact.toFixed(4)} ha = ${totalProduct.toFixed(2)} ${isMass ? 'g' : 'mL'}`;
  } else if (rateUnit === '%') {
    const perLiter = numRate * 10;
    totalProduct = roundFixed(perLiter * totalWaterLiters, 2);
    formulaNote = `${numRate}% (${perLiter.toFixed(1)} ${isMass ? 'g' : 'mL'}/L) × ${totalWaterLiters.toFixed(1)} L = ${totalProduct.toFixed(2)} ${isMass ? 'g' : 'mL'}`;
  } else {
    totalProduct = roundFixed(numRate * totalWaterLiters, 2);
    formulaNote = `${numRate} ${rateUnit} × ${totalWaterLiters.toFixed(1)} L = ${totalProduct.toFixed(2)} ${isMass ? 'g' : 'mL'}`;
  }

  const cap = maxRatePerHa !== null && maxRatePerHa !== '' ? Number(maxRatePerHa) : null;
  if (cap !== null && Number.isFinite(cap) && cap > 0) {
    const maxAllowed = roundFixed(cap * areaHaExact, 2);
    if (totalProduct > maxAllowed + 1e-6) {
      warnings.push(
        `Calculated quantity (${formatProductAmount(totalProduct, isMass)}) exceeds maximum label limit of ${formatProductAmount(maxAllowed, isMass)} for ${areaHaExact.toFixed(3)} ha; clamped to label limit.`
      );
      totalProduct = maxAllowed;
    }
  }

  let tankLoads = null;
  let fullTanks = null;
  let partialTankWater = null;
  let productPerFullTank = null;
  let productForPartialTank = null;

  if (totalWaterLiters !== null && numTank > 0) {
    const ratio = totalWaterLiters / numTank;
    fullTanks = Math.floor(ratio);
    const rem = roundFixed(totalWaterLiters - fullTanks * numTank, 2);
    partialTankWater = rem > 0.01 ? rem : 0;
    tankLoads = partialTankWater > 0 ? fullTanks + 1 : fullTanks;
    productPerFullTank = fullTanks > 0 ? roundFixed(totalProduct * (numTank / totalWaterLiters), 2) : 0;
    productForPartialTank = partialTankWater > 0 ? roundFixed(totalProduct * (partialTankWater / totalWaterLiters), 2) : 0;
  }

  let estimatedCost = null;
  if (productPricePerUnit !== null && productPricePerUnit !== '' && Number(productPricePerUnit) >= 0 && Number(productPricePerUnit) > 0) {
    const pVal = Number(productPricePerUnit);
    if (priceUnit === 'per_liter' && isMass) {
      return { valid: false, errors: ['Unit mismatch: cannot price solid gram product per liter without density.'], warnings };
    }
    if (priceUnit === 'per_kg' && !isMass) {
      return { valid: false, errors: ['Unit mismatch: cannot price liquid mL product per kilogram without density.'], warnings };
    }
    const denom = priceUnit === 'per_package' ? Number(priceUnitSize || packageSize) : 1000;
    if (!Number.isFinite(denom) || denom <= 0) {
      return { valid: false, errors: ['Package size must be a positive number.'], warnings };
    }
    estimatedCost = roundFixed((totalProduct / denom) * pVal, 2);
  }

  return {
    valid: true,
    errors: [],
    warnings,
    areaHectares: roundFixed(areaHaExact, 4),
    totalProduct,
    totalProductRounded: Math.round(totalProduct),
    totalProductDisplay: formatProductAmount(totalProduct, isMass),
    unitSymbol: isMass ? 'g' : 'mL',
    totalWaterLiters,
    tankLoads,
    fullTanks,
    partialTankWater,
    productPerFullTankDisplay: productPerFullTank !== null && fullTanks > 0 ? formatProductAmount(productPerFullTank, isMass) : null,
    productForPartialTankDisplay: productForPartialTank !== null && partialTankWater > 0 ? formatProductAmount(productForPartialTank, isMass) : null,
    estimatedCost,
    formulaNote,
    safetyNotice: "Calculations are based on the selected product's verified label instructions. Always follow local regulations and the product label.",
  };
}
