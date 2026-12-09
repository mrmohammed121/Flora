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

// Render free tier cold starts take ~60-85s to boot PyTorch + OpenCV.
export const PREDICTION_TIMEOUT_MS = 90000; // 90 seconds

/**
 * When running locally (localhost / 127.0.0.1), prefer the local Flask backend
 * if it is alive on port 5000 so local development is fast and resilient.
 * Production origins (e.g. Vercel) always use API_BASE_URL.
 */
export async function resolvePredictionBaseUrl() {
  if (
    typeof window !== 'undefined' &&
    (window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1') &&
    !API_BASE_URL.includes('127.0.0.1') &&
    !API_BASE_URL.includes('localhost')
  ) {
    try {
      const controller = new AbortController();
      const id = setTimeout(() => controller.abort(), 1500);
      const res = await fetch(`${LOCAL_DEV_API_URL}/health`, {
        method: 'GET',
        signal: controller.signal,
      });
      clearTimeout(id);
      if (res.ok) return LOCAL_DEV_API_URL;
    } catch {
      // Local Flask server not running; fall through to API_BASE_URL
    }
  }
  return API_BASE_URL;
}

export default API_BASE_URL;
