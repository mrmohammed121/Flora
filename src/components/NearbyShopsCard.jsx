import React, { useState } from "react";
import { MapPin, Building2, Phone, Clock, Navigation, Search, X, Loader2 } from "lucide-react";
import { resolvePredictionBaseUrl } from "../config/api";

export default function NearbyShopsCard({ diagnosisData, onCentersRetrieved = null }) {
  const [step, setStep] = useState("gate"); // gate | loading | manual | results | declined
  const [errorMsg, setErrorMsg] = useState("");
  const [city, setCity] = useState("");
  const [district, setDistrict] = useState("");
  const [stateName, setStateName] = useState("");
  const [pincode, setPincode] = useState("");
  const [centerPayload, setCenterPayload] = useState(null);

  async function fetchCenters(params) {
    setStep("loading");
    setErrorMsg("");
    try {
      const baseUrl = await resolvePredictionBaseUrl();
      const res = await fetch(`${baseUrl}/api/centers`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ...params,
          crop: diagnosisData?.crop,
          disease: diagnosisData?.disease,
        }),
      });
      const data = await res.json();
      if (!res.ok || !data.success) {
        setErrorMsg(data.error || "Could not look up agricultural centers.");
        setStep("manual");
        return;
      }
      setCenterPayload(data);
      setStep("results");
      if (onCentersRetrieved) onCentersRetrieved(data);
    } catch {
      setErrorMsg("Unable to reach the directory service. Try entering your location manually or check backend connection.");
      setStep("manual");
    }
  }

  function handleFindNearbyClick() {
    if (!navigator.geolocation) {
      setErrorMsg("Browser geolocation is unavailable. Enter your location below.");
      setStep("manual");
      return;
    }
    setStep("loading");
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => fetchCenters({ lat: coords.latitude, lon: coords.longitude }),
      () => {
        setErrorMsg("Location permission was denied or unavailable. Enter your City, District, State, or PIN code below.");
        setStep("manual");
      },
      { timeout: 8000 }
    );
  }

  function handleManualSubmit(e) {
    e.preventDefault();
    if (![city, district, stateName, pincode].some((v) => v.trim())) {
      setErrorMsg("Please enter at least a city, district, state, or PIN code.");
      return;
    }
    fetchCenters({ city, district, state: stateName, pincode });
  }

  if (step === "gate") {
    return (
      <div id="nearby-centers-section" className="p-4 rounded-2xl bg-gradient-to-br from-emerald-50 to-teal-50 dark:from-emerald-950/30 dark:to-teal-950/30 border border-emerald-200 dark:border-emerald-800/50 space-y-3">
        <div className="flex items-start gap-2">
          <MapPin className="w-5 h-5 text-emerald-600 dark:text-emerald-400 flex-shrink-0 mt-0.5" />
          <div>
            <p className="text-sm font-bold text-slate-900 dark:text-slate-100">
              Find Agricultural Assistance Near Me
            </p>
            <p className="text-xs sm:text-sm font-medium text-slate-700 dark:text-slate-200 mt-0.5">
              Would you like to find nearby agricultural service centers for treatment assistance?
            </p>
          </div>
        </div>
        <p className="text-xs text-slate-500 dark:text-slate-400 pl-7">
          Location permission is requested only if you click Find Nearby Centers. You may also search manually by City, District, State, or PIN code.
        </p>
        <div className="flex items-center gap-2 pl-7 flex-wrap">
          <button
            type="button"
            onClick={handleFindNearbyClick}
            className="min-h-[40px] px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-bold inline-flex items-center gap-1.5 shadow-sm active:scale-95 transition-all cursor-pointer"
          >
            <MapPin className="w-3.5 h-3.5" /> Find Nearby Centers
          </button>
          <button
            type="button"
            onClick={() => setStep("manual")}
            className="min-h-[40px] px-4 py-2 rounded-xl bg-white dark:bg-slate-800 hover:bg-slate-100 text-slate-700 dark:text-slate-200 text-xs font-bold border border-slate-200 dark:border-slate-700 inline-flex items-center gap-1.5 cursor-pointer"
          >
            <Search className="w-3.5 h-3.5" /> Enter Location Manually
          </button>
          <button
            type="button"
            onClick={() => setStep("declined")}
            className="min-h-[40px] px-4 py-2 rounded-xl bg-white dark:bg-slate-800 hover:bg-slate-100 text-slate-600 dark:text-slate-300 text-xs font-bold border border-slate-200 dark:border-slate-700 inline-flex items-center gap-1.5 cursor-pointer"
          >
            <X className="w-3.5 h-3.5" /> Not Now
          </button>
        </div>
      </div>
    );
  }

  if (step === "declined") {
    return (
      <div className="p-4 rounded-2xl bg-slate-50 dark:bg-slate-850 border border-slate-200 dark:border-slate-800 text-xs text-slate-600 dark:text-slate-400 flex items-center justify-between gap-3 flex-wrap">
        <span>Agricultural center search skipped. Consult your nearest Krishi Vigyan Kendra (KVK) or licensed extension office if needed.</span>
        <button type="button" onClick={() => setStep("gate")} className="font-bold text-emerald-600 hover:underline cursor-pointer">
          Search Later
        </button>
      </div>
    );
  }

  if (step === "loading") {
    return (
      <div className="p-5 rounded-2xl bg-emerald-50/70 dark:bg-emerald-950/20 border border-emerald-200 dark:border-emerald-800/40 flex items-center gap-3 text-xs font-semibold text-emerald-800 dark:text-emerald-200">
        <Loader2 className="w-4 h-4 animate-spin" />
        <span>Searching verified OpenStreetMap agricultural extension centers, KVKs, labs, and input suppliers near your location...</span>
      </div>
    );
  }

  if (step === "manual") {
    return (
      <form onSubmit={handleManualSubmit} className="p-4 rounded-2xl bg-slate-50 dark:bg-slate-850 border border-slate-200 dark:border-slate-800 space-y-3 text-xs">
        <div className="flex items-center justify-between">
          <strong className="text-sm text-slate-900 dark:text-white flex items-center gap-1.5">
            <Search className="w-4 h-4 text-emerald-600" /> Find Agricultural Centers by Location
          </strong>
          <button type="button" onClick={() => setStep("gate")} className="text-slate-500 hover:underline cursor-pointer">Back</button>
        </div>
        {errorMsg && <p className="text-amber-700 dark:text-amber-300 font-medium">{errorMsg}</p>}
        <div className="grid grid-cols-1 sm:grid-cols-4 gap-2">
          <input type="text" value={city} onChange={(e) => setCity(e.target.value)} placeholder="City / Town" className="bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 rounded-xl px-3 py-2" />
          <input type="text" value={district} onChange={(e) => setDistrict(e.target.value)} placeholder="District" className="bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 rounded-xl px-3 py-2" />
          <input type="text" value={stateName} onChange={(e) => setStateName(e.target.value)} placeholder="State" className="bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 rounded-xl px-3 py-2" />
          <input type="text" value={pincode} onChange={(e) => setPincode(e.target.value)} placeholder="PIN Code" className="bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 rounded-xl px-3 py-2 font-mono" />
        </div>
        <button type="submit" className="min-h-[40px] px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white font-bold inline-flex items-center gap-1.5 cursor-pointer">
          <Search className="w-3.5 h-3.5" /> Search Agricultural Centers
        </button>
      </form>
    );
  }

  const results = centerPayload?.results || [];
  const mapsLinks = centerPayload?.maps_links || [];

  return (
    <div id="nearby-centers-section" className="p-4 rounded-2xl bg-gradient-to-br from-emerald-50 to-teal-50 dark:from-emerald-950/30 dark:to-teal-950/30 border border-emerald-200 dark:border-emerald-800/50 space-y-4">
      <div className="flex items-center justify-between flex-wrap gap-2">
        <div className="flex items-center gap-2">
          <Building2 className="w-5 h-5 text-emerald-600 dark:text-emerald-400 flex-shrink-0" />
          <h4 className="text-sm font-bold text-slate-900 dark:text-white">
            Nearby Agricultural Service Centers ({results.length} verified)
          </h4>
        </div>
        <div className="flex items-center gap-3 text-[11px]">
          <button type="button" onClick={() => setStep("manual")} className="font-bold text-emerald-700 dark:text-emerald-400 hover:underline cursor-pointer">
            Change Location
          </button>
          <button type="button" onClick={() => setStep("gate")} className="text-slate-500 hover:underline cursor-pointer">
            Close
          </button>
        </div>
      </div>

      {results.length > 0 ? (
        <ul className="space-y-2.5">
          {results.map((c, idx) => (
            <li key={`${c.name}-${idx}`} className="p-3 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 space-y-1.5 text-xs">
              <div className="flex items-start justify-between gap-2 flex-wrap">
                <div>
                  <strong className="text-slate-900 dark:text-white text-xs sm:text-sm">{c.name}</strong>
                  <span className="ml-2 inline-block text-[10px] font-bold px-2 py-0.5 rounded-full bg-emerald-100 dark:bg-emerald-950 text-emerald-800 dark:text-emerald-300">
                    {c.category}
                  </span>
                </div>
                {c.distance_km != null && (
                  <span className="text-[11px] font-mono font-bold text-slate-600 dark:text-slate-300">
                    {c.distance_km} km away
                  </span>
                )}
              </div>
              <p className="text-slate-600 dark:text-slate-300">{c.address}</p>
              <div className="flex items-center gap-3 flex-wrap pt-1">
                {c.opening_hours && (
                  <span className="inline-flex items-center gap-1 text-[11px] text-slate-500">
                    <Clock className="w-3 h-3" /> {c.opening_hours}
                  </span>
                )}
                {c.phone && (
                  <a href={`tel:${c.phone}`} className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 font-bold border border-blue-200 dark:border-blue-800">
                    <Phone className="w-3 h-3" /> Call {c.phone}
                  </a>
                )}
                {c.maps_url && (
                  <a href={c.maps_url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-bold">
                    <Navigation className="w-3 h-3" /> Google Maps
                  </a>
                )}
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <div className="p-3.5 rounded-xl bg-white/80 dark:bg-slate-900/80 border border-slate-200 dark:border-slate-800 text-xs text-slate-700 dark:text-slate-300">
          {centerPayload?.note || "No agricultural centers were returned in OpenStreetMap for this exact area."}
        </div>
      )}

      {mapsLinks.length > 0 && (
        <div className="space-y-1.5 pt-1">
          <span className="text-[11px] font-bold uppercase tracking-wider text-slate-500 block">
            Direct Regional Map Searches (Extension, KVK, Labs & Suppliers)
          </span>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            {mapsLinks.map((lnk) => (
              <a
                key={lnk.label}
                href={lnk.url}
                target="_blank"
                rel="noopener noreferrer"
                className="p-2.5 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 hover:border-emerald-500 text-xs font-semibold text-slate-800 dark:text-slate-200 flex items-center justify-between gap-2"
              >
                <span className="truncate">{lnk.label}</span>
                <Navigation className="w-3.5 h-3.5 text-emerald-600 flex-shrink-0" />
              </a>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
