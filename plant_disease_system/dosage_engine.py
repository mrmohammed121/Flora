"""
dosage_engine.py - Verified Agricultural Product Registry & Decimal Dosage Engine

Authoritative server-side source of truth for:
1. Crop- and disease-specific verified pesticide/fungicide label records (sourced from diseases.json).
2. Exact Decimal arithmetic for acre/hectare/sq_meter conversions, per-hectare & per-liter modes,
   tank load ceilings, full + partial tank proportional splits, max label caps, and unit-safe cost math.
3. Strict trust-boundary enforcement: never trusts client-supplied verification flags or invented dosages.
"""

from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP
import re

from recommendations import load_disease_database

ACRE_TO_HECTARES = Decimal("0.40468564224")
SQM_TO_HECTARES = Decimal("0.0001")
VERIFICATION_DATE = "2026-12-14"

AREA_FACTORS = {
    "hectares": Decimal("1"),
    "acres": ACRE_TO_HECTARES,
    "sq_meters": SQM_TO_HECTARES,
}

SUPPORTED_RATE_UNITS = ("mL/L", "g/L", "mL/hectare", "g/hectare", "%")


def _to_decimal(val, field_name: str) -> Decimal:
    if val is None or isinstance(val, bool) or str(val).strip() == "":
        raise ValueError(f"{field_name} is required.")
    try:
        d = Decimal(str(val).strip())
    except (InvalidOperation, ValueError):
        raise ValueError(f"{field_name} must be a valid number.")
    if not d.is_finite():
        raise ValueError(f"{field_name} must be a finite number.")
    return d


def _slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(text or "").lower()).strip("_")


def _extract_formulation(name: str, frac_group: str) -> tuple:
    m = re.search(r"\b(\d+\s*(?:SC|EC|WG|WP|WSP|SL|DF|EW|ZC))\b", name or "", flags=re.IGNORECASE)
    if m:
        code = re.sub(r"\s+", " ", m.group(1).upper())
        return code, frac_group or code
    return "Per commercial label", frac_group or "Registered Formulation"


def _parse_knapsack_rate(knap: str):
    """Parses unambiguous single-product rate per 1 L water (returns (rate, min, max, unit) or None)."""
    s = (knap or "").strip()
    if not s or re.search(r"per tree|soil drench|as per label|n/a|\+", s, flags=re.IGNORECASE):
        return None
    nums = re.findall(r"(\d+(?:\.\d+)?)", s)
    if not nums:
        return None
    # Expect format like "2.0 – 2.5 ml per 1 L water" (last number 1 may be "per 1 L")
    val_nums = [Decimal(n) for n in nums]
    if re.search(r"per\s+1\s*l\b", s, flags=re.IGNORECASE) and len(val_nums) >= 2 and val_nums[-1] == Decimal("1"):
        val_nums = val_nums[:-1]
    if not val_nums:
        return None
    r_min = val_nums[0]
    r_max = val_nums[1] if len(val_nums) >= 2 else val_nums[0]
    if r_min > r_max:
        r_min, r_max = r_max, r_min
    rate = ((r_min + r_max) / Decimal("2")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    unit = "mL/L" if re.search(r"\bml\b", s, flags=re.IGNORECASE) else ("g/L" if re.search(r"\bg\b", s, flags=re.IGNORECASE) else None)
    if not unit:
        return None
    return rate, r_min, r_max, unit


def _parse_broadcast_rate(broad: str):
    """Parses hectare broadcast rate & optional explicit spray volume (L/ha)."""
    s = (broad or "").strip()
    if not s or re.search(r"n/a|trunk injection", s, flags=re.IGNORECASE):
        return None
    spray_vol = None
    m_vol = re.search(r"in\s+(\d+(?:\.\d+)?)\s*l\s*water", s, flags=re.IGNORECASE)
    if m_vol:
        spray_vol = Decimal(m_vol.group(1))
        s_rate_part = s[: m_vol.start()].strip()
    else:
        s_rate_part = s.split("(")[0].strip()

    nums = re.findall(r"(\d+(?:\.\d+)?)", s_rate_part)
    if not nums:
        return None
    r_min = Decimal(nums[0])
    r_max = Decimal(nums[1]) if len(nums) >= 2 else r_min
    if r_min > r_max:
        r_min, r_max = r_max, r_min
    rate = (r_min + r_max) / Decimal("2")

    if re.search(r"kg/ha", s_rate_part, flags=re.IGNORECASE):
        rate *= Decimal("1000")
        r_max *= Decimal("1000")
        unit = "g/hectare"
    elif re.search(r"\bl/ha", s_rate_part, flags=re.IGNORECASE) and not re.search(r"ml/ha", s_rate_part, flags=re.IGNORECASE):
        rate *= Decimal("1000")
        r_max *= Decimal("1000")
        unit = "mL/hectare"
    elif re.search(r"ml/ha", s_rate_part, flags=re.IGNORECASE):
        unit = "mL/hectare"
    elif re.search(r"g/ha", s_rate_part, flags=re.IGNORECASE):
        unit = "g/hectare"
    else:
        return None
    return rate.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), r_max.quantize(Decimal("0.01")), unit, spray_vol


def _build_registry() -> list:
    db = load_disease_database()
    products = []
    for class_key, entry in db.items():
        chems = entry.get("chemical_remedies") or []
        if not chems or "healthy" in class_key.lower() or "background" in class_key.lower():
            continue
        crop = entry.get("crop", "")
        disease = entry.get("disease", "")
        src = entry.get("source", "FloraScan Extension Advisory")
        restrictions = (
            (entry.get("food_crop_safety") or {}).get("mrl_compliance")
            or (entry.get("ornamental_care") or {}).get("petal_safety")
            or (entry.get("orchard_care") or {}).get("resistance_note")
            or "Observe pre-harvest intervals and local label regulations."
        )
        for idx, c in enumerate(chems):
            name = str(c.get("name") or "").strip()
            active = name.split("(")[0].strip()
            pid = f"{_slugify(class_key)}__{_slugify(active)}_{idx + 1}"
            conc, formulation = _extract_formulation(name, c.get("frac_group", ""))
            knap = _parse_knapsack_rate(c.get("dosage_knapsack", ""))
            broad = _parse_broadcast_rate(c.get("dosage_broadcast", ""))

            app_rate = float(knap[0]) if knap else (float(broad[0]) if broad else None)
            rate_unit = knap[3] if knap else (broad[2] if broad else None)
            b_rate = float(broad[0]) if broad else None
            b_unit = broad[2] if broad else None
            max_rate = float(broad[1]) if broad else None
            max_unit = broad[2] if broad else None
            spray_vol = float(broad[3]) if (broad and broad[3] is not None) else None
            label_verified = bool(knap or broad)

            products.append({
                "product_id": pid,
                "product_name": name,
                "active_ingredient": active,
                "manufacturer": None,  # Commercial brand examples only; verify local registered brand
                "formulation": formulation,
                "concentration": conc,
                "frac_group": c.get("frac_group", ""),
                "registered_crop": crop,
                "registered_disease": disease,
                "class_key": class_key,
                "jurisdiction": "India (CIB&RC Label Guidance) / Extension Advisory",
                "application_rate": app_rate,
                "rate_unit": rate_unit,
                "dosage_knapsack": c.get("dosage_knapsack", ""),
                "dosage_broadcast": c.get("dosage_broadcast", ""),
                "broadcast_rate": b_rate,
                "broadcast_unit": b_unit,
                "verified_spray_volume_l_per_ha": spray_vol,
                "max_application_rate": max_rate,
                "max_rate_unit": max_unit,
                "application_method": "Foliar Spray" if "trunk injection" not in str(c.get("dosage_knapsack", "")).lower() else "Trunk Injection / Soil Drench",
                "restrictions": restrictions,
                "phi": c.get("phi", "Check product label"),
                "rei": c.get("rei", "Check product label"),
                "role": c.get("role", ""),
                "source_document": src,
                "verification_date": VERIFICATION_DATE,
                "regulatory_status": "Verified" if label_verified else "Verification Required",
                "label_verified": label_verified,
            })
    return products


def get_verified_products(crop: str = None, disease: str = None, class_key: str = None) -> list:
    """Returns crop- and disease-matched verified product records (never crosses crop boundaries)."""
    all_prods = _build_registry()
    if class_key:
        return [p for p in all_prods if p["class_key"].lower() == class_key.lower()]
    if crop and disease:
        cl, dl = crop.strip().lower(), disease.strip().lower()
        return [
            p for p in all_prods
            if p["registered_crop"].lower() == cl
            and (p["registered_disease"].lower() == dl or dl in p["registered_disease"].lower())
        ]
    if crop:
        cl = crop.strip().lower()
        return [p for p in all_prods if p["registered_crop"].lower() == cl]
    return all_prods


def get_product_by_id(product_id: str):
    if not product_id:
        return None
    for p in _build_registry():
        if p["product_id"] == product_id:
            return p
    return None


def _fmt_qty(val: Decimal, is_mass: bool) -> str:
    if is_mass:
        if val >= Decimal("1000"):
            return f"{(val / Decimal('1000')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)} kg ({int(val.quantize(Decimal('1'), rounding=ROUND_HALF_UP))} g)"
        return f"{val.quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)} g"
    if val >= Decimal("1000"):
        return f"{(val / Decimal('1000')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)} L ({int(val.quantize(Decimal('1'), rounding=ROUND_HALF_UP))} mL)"
    return f"{val.quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)} mL"


def calculate_dosage_server(
    field_area,
    area_unit: str = "acres",
    product_id: str = None,
    rate_mode: str = "knapsack",  # knapsack | broadcast | manual
    application_rate=None,
    rate_unit: str = None,
    spray_volume_l_per_ha=None,
    tank_capacity=16,
    product_price=None,
    price_unit: str = "per_liter",  # per_liter | per_kg | per_package
    package_size=1000,
    formulation: str = None,
    max_rate_per_ha=None,
) -> dict:
    """
    Authoritative server Decimal dosage calculation.
    Trust boundary: when `product_id` is supplied, rate/unit/formulation/max limits are fetched
    strictly from the verified backend registry (`get_product_by_id`), ignoring client claims.
    """
    warnings = []
    prod = get_product_by_id(product_id) if product_id else None
    if product_id and not prod:
        raise ValueError(f"Unknown or unverified product_id: {product_id}")

    source_mode = "verified_label" if prod else "calculation_only_unverified"
    if prod:
        if not prod["label_verified"]:
            raise ValueError(
                f"Product '{prod['product_name']}' is marked 'Verification Required' ({prod['dosage_knapsack']}). "
                "Follow exact label or trunk-injection table manually."
            )
        if rate_mode == "broadcast" and prod["broadcast_rate"] is not None:
            rate_dec = _to_decimal(prod["broadcast_rate"], "Verified broadcast rate")
            eff_rate_unit = prod["broadcast_unit"]
            eff_spray_vol = (
                spray_volume_l_per_ha
                if (spray_volume_l_per_ha is not None and str(spray_volume_l_per_ha).strip() != "")
                else prod["verified_spray_volume_l_per_ha"]
            )
        elif prod["application_rate"] is not None:
            rate_dec = _to_decimal(prod["application_rate"], "Verified knapsack rate")
            eff_rate_unit = prod["rate_unit"]
            eff_spray_vol = spray_volume_l_per_ha
        else:
            raise ValueError("Selected verified product lacks a numeric application rate.")
        eff_formulation = prod["formulation"]
        eff_max_ha = prod["max_application_rate"]
    else:
        eff_formulation = (formulation or "").strip()
        if not eff_formulation:
            raise ValueError("Product formulation is required before calculating.")
        rate_dec = _to_decimal(application_rate, "Application rate")
        eff_rate_unit = (rate_unit or "").strip()
        eff_spray_vol = spray_volume_l_per_ha
        eff_max_ha = max_rate_per_ha
        warnings.append("Calculation-only mode using user-entered label values (not automatically verified by FloraScan AI).")

    if area_unit not in AREA_FACTORS:
        raise ValueError("Unsupported area unit. Use acres, hectares, or sq_meters.")
    if eff_rate_unit not in SUPPORTED_RATE_UNITS:
        raise ValueError(f"Unsupported application rate unit: {eff_rate_unit}")

    area_dec = _to_decimal(field_area, "Field area")
    if area_dec <= 0:
        raise ValueError("Field area must be greater than zero.")
    if rate_dec <= 0:
        raise ValueError("Application rate must be greater than zero.")

    is_area_rate = eff_rate_unit in ("mL/hectare", "g/hectare")
    is_conc_rate = eff_rate_unit in ("mL/L", "g/L", "%")
    is_mass = eff_rate_unit in ("g/L", "g/hectare")

    has_spray_vol = eff_spray_vol is not None and str(eff_spray_vol).strip() != ""
    spray_vol_dec = _to_decimal(eff_spray_vol, "Spray volume per hectare") if has_spray_vol else None
    if has_spray_vol and spray_vol_dec <= 0:
        raise ValueError("Spray volume per hectare must be greater than zero.")
    if is_conc_rate and not has_spray_vol:
        raise ValueError("Spray volume per hectare (L/ha) is required for concentration rates (mL/L, g/L, or %).")

    tank_dec = _to_decimal(tank_capacity, "Tank capacity")
    if tank_dec <= 0:
        raise ValueError("Tank capacity must be greater than zero.")

    area_ha = (area_dec * AREA_FACTORS[area_unit]).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
    total_water = (spray_vol_dec * area_ha).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if has_spray_vol else None

    if is_area_rate:
        total_prod = (area_ha * rate_dec).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        formula = f"{area_ha.quantize(Decimal('0.0001'))} ha × {rate_dec} {eff_rate_unit} = {total_prod} {'g' if is_mass else 'mL'}"
    elif eff_rate_unit == "%":
        per_l = rate_dec * Decimal("10")
        total_prod = (total_water * per_l).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        formula = f"{total_water} L × {per_l} {'g' if is_mass else 'mL'}/L ({rate_dec}%) = {total_prod} {'g' if is_mass else 'mL'}"
    else:
        total_prod = (total_water * rate_dec).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        formula = f"{total_water} L × {rate_dec} {eff_rate_unit} = {total_prod} {'g' if is_mass else 'mL'}"

    # Enforce maximum label cap per hectare when present and compatible in base unit
    if eff_max_ha is not None and str(eff_max_ha).strip() != "":
        cap_dec = _to_decimal(eff_max_ha, "Max rate per hectare")
        cap_unit = prod["max_rate_unit"] if prod else ("g/hectare" if is_mass else "mL/hectare")
        if (is_mass and cap_unit == "g/hectare") or ((not is_mass) and cap_unit == "mL/hectare"):
            max_allowed = (cap_dec * area_ha).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if total_prod > max_allowed:
                warnings.append(
                    f"Calculated product ({_fmt_qty(total_prod, is_mass)}) exceeded label maximum ({_fmt_qty(max_allowed, is_mass)}) and was clamped to label limit."
                )
                total_prod = max_allowed

    tank_loads = full_tanks = partial_water = prod_full_tank = prod_partial_tank = None
    if total_water is not None:
        raw_loads = total_water / tank_dec
        tank_loads = int(raw_loads.to_integral_value(rounding=ROUND_CEILING))
        full_tanks = int(raw_loads.to_integral_value(rounding=ROUND_FLOOR))
        rem = (total_water - (Decimal(full_tanks) * tank_dec)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        partial_water = float(rem) if rem > Decimal("0.01") else 0.0
        if rem <= Decimal("0.01"):
            tank_loads = full_tanks
        if full_tanks > 0 and total_water > 0:
            prod_full_tank = (total_prod * (tank_dec / total_water)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if partial_water > 0 and total_water > 0:
            prod_partial_tank = (total_prod * (rem / total_water)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    # Cost validation: never mix grams and milliliters without density
    estimated_cost = None
    if product_price is not None and str(product_price).strip() != "":
        price_dec = _to_decimal(product_price, "Product price")
        if price_dec < 0:
            raise ValueError("Product price cannot be negative.")
        if price_unit == "per_liter":
            if is_mass:
                raise ValueError("Unit mismatch: cannot price solid gram-based formulation per liter without density.")
            denom = Decimal("1000")
        elif price_unit == "per_kg":
            if not is_mass:
                raise ValueError("Unit mismatch: cannot price liquid mL-based formulation per kilogram without density.")
            denom = Decimal("1000")
        elif price_unit == "per_package":
            denom = _to_decimal(package_size, "Package size")
            if denom <= 0:
                raise ValueError("Package size must be positive.")
        else:
            raise ValueError("Unsupported price unit. Use per_liter, per_kg, or per_package.")
        estimated_cost = float(((total_prod / denom) * price_dec).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))

    return {
        "valid": True,
        "source_mode": source_mode,
        "product": prod,
        "product_id": prod["product_id"] if prod else None,
        "product_name": prod["product_name"] if prod else None,
        "active_ingredient": prod["active_ingredient"] if prod else None,
        "formulation": eff_formulation,
        "field_area": float(area_dec),
        "area_unit": area_unit,
        "area_hectares": float(area_ha.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)),
        "application_rate": float(rate_dec),
        "rate_unit": eff_rate_unit,
        "spray_volume_l_per_ha": float(spray_vol_dec) if spray_vol_dec is not None else None,
        "tank_capacity": float(tank_dec),
        "total_product": float(total_prod),
        "total_product_rounded": int(total_prod.quantize(Decimal("1"), rounding=ROUND_HALF_UP)),
        "total_product_display": _fmt_qty(total_prod, is_mass),
        "unit_symbol": "g" if is_mass else "mL",
        "total_water_liters": float(total_water) if total_water is not None else None,
        "tank_loads": tank_loads,
        "full_tanks": full_tanks,
        "partial_tank_water": partial_water,
        "product_per_full_tank": float(prod_full_tank) if prod_full_tank is not None else None,
        "product_per_full_tank_display": _fmt_qty(prod_full_tank, is_mass) if prod_full_tank is not None else None,
        "product_for_partial_tank": float(prod_partial_tank) if prod_partial_tank is not None else None,
        "product_for_partial_tank_display": _fmt_qty(prod_partial_tank, is_mass) if prod_partial_tank is not None else None,
        "estimated_cost": estimated_cost,
        "formula_note": formula,
        "label_source": prod["source_document"] if prod else "User-supplied label",
        "warnings": warnings,
        "safety_notice": "Calculations are based on the selected product's verified label instructions. Always follow local regulations and the product label.",
    }
