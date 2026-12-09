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

// Free instances on Render spin down after periods of inactivity.
// Empirically measured cold starts take up to ~85 seconds to boot PyTorch + OpenCV.
// A 120-second timeout ensures requests are not aborted prematurely.
export const PREDICTION_TIMEOUT_MS = 120000; // 120 seconds

export default API_BASE_URL;
