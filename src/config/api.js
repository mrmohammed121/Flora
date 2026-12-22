/**
 * src/config/api.js
 * Centralized API base URL configuration for FloraScan AI.
 * Uses Vite environment variable `VITE_API_BASE_URL`, automatically normalizing
 * any legacy Render URL and defaulting to the production Render backend URL.
 */

export const PRODUCTION_API_URL = 'https://florascan-backend-3jqi.onrender.com';

const rawEnvUrl =
  typeof import.meta !== 'undefined' && import.meta.env?.VITE_API_BASE_URL
    ? String(import.meta.env.VITE_API_BASE_URL).trim()
    : '';

const resolvedEnvUrl = rawEnvUrl.includes('-6j4p.onrender.com')
  ? PRODUCTION_API_URL
  : rawEnvUrl;

export const API_BASE_URL = (resolvedEnvUrl || PRODUCTION_API_URL).replace(/\/+$/, '');
export const LOCAL_DEV_API_URL = 'http://127.0.0.1:5000';

// Render free tier cold starts take ~60-90s to boot PyTorch + OpenCV.
export const PREDICTION_TIMEOUT_MS = 120000; // 120 seconds

let _lastWarmAt = 0;
let _cachedBaseUrl = null;
let _cacheExpiresAt = 0;
let _inFlightResolve = null;

/**
 * Fires a lightweight non-blocking /health ping (throttled once per 60s)
 * against the active backend (localhost on dev, Render in production).
 */
export function warmBackend() {
  if (typeof window === 'undefined' || typeof fetch === 'undefined') return;
  const now = Date.now();
  if (now - _lastWarmAt < 60000) return;
  _lastWarmAt = now;
  resolvePredictionBaseUrl()
    .then((base) => fetch(`${base}/health?quick=1`, { method: 'GET' }).catch(() => {}))
    .catch(() => {});
}

/**
 * When running locally (localhost / 127.0.0.1), prefer the local Flask backend
 * if it responds on port 5000; cached briefly to avoid repeated /health probes.
 * Production origins (e.g. Vercel) always use API_BASE_URL.
 */
export async function resolvePredictionBaseUrl(forceRefresh = false) {
  if (
    typeof window !== 'undefined' &&
    (window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1') &&
    !API_BASE_URL.includes('127.0.0.1') &&
    !API_BASE_URL.includes('localhost')
  ) {
    const now = Date.now();
    if (!forceRefresh && _cachedBaseUrl && now < _cacheExpiresAt) {
      return _cachedBaseUrl;
    }
    if (_inFlightResolve) {
      return _inFlightResolve;
    }
    _inFlightResolve = (async () => {
      try {
        const controller = new AbortController();
        const id = setTimeout(() => controller.abort(), 2000);
        const res = await fetch(`${LOCAL_DEV_API_URL}/health?quick=1`, {
          method: 'GET',
          signal: controller.signal,
        });
        clearTimeout(id);
        if (res.ok) {
          _cachedBaseUrl = LOCAL_DEV_API_URL;
          _cacheExpiresAt = Date.now() + 15000;
          return LOCAL_DEV_API_URL;
        }
      } catch {
        // Local Flask server not reachable; fall through to API_BASE_URL
      } finally {
        _inFlightResolve = null;
      }
      _cachedBaseUrl = API_BASE_URL;
      _cacheExpiresAt = Date.now() + 4000;
      return API_BASE_URL;
    })();
    return _inFlightResolve;
  }
  return API_BASE_URL;
}

export default API_BASE_URL;
