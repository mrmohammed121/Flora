/**
 * authClient.js - Authentication & Profile Client for Krishi Sakha & FloraScan AI
 * Connects frontend to the production Flask Authentication API.
 * Eliminates "Failed to fetch" errors by routing requests directly to the backend.
 */

import { API_BASE_URL, resolvePredictionBaseUrl } from '../config/api';

const SESSION_STORAGE_KEY = 'krishi_sakha_session';
const TOKEN_STORAGE_KEY = 'krishi_sakha_token';

class KrishiAuthClient {
  constructor() {
    this.baseUrl = `${API_BASE_URL}/api/auth`;
    this._listeners = new Set();
  }

  async _authUrl(path = '') {
    const base = await resolvePredictionBaseUrl();
    return `${base}/api/auth${path}`;
  }

  async _apiUrl(path = '') {
    const base = await resolvePredictionBaseUrl();
    return `${base}${path}`;
  }

  subscribe(listener) {
    this._listeners.add(listener);
    return () => this._listeners.delete(listener);
  }

  _notify() {
    const state = this.getState();
    this._listeners.forEach((fn) => {
      try {
        fn(state);
      } catch (err) {
        console.error('Auth listener error:', err);
      }
    });
  }

  getState() {
    const rawUser = localStorage.getItem(SESSION_STORAGE_KEY);
    const token = localStorage.getItem(TOKEN_STORAGE_KEY);
    let user = null;
    if (rawUser) {
      try {
        user = JSON.parse(rawUser);
      } catch (_) {
        user = null;
      }
    }
    return {
      user,
      token,
      isAuthenticated: Boolean(user && token)
    };
  }

  getToken() {
    return localStorage.getItem(TOKEN_STORAGE_KEY) || null;
  }

  getUser() {
    const state = this.getState();
    return state.user;
  }

  getAuthHeaders() {
    const token = this.getToken();
    const headers = {
      'Content-Type': 'application/json'
    };
    if (token) {
      headers['Authorization'] = `Bearer ${token}`;
    }
    return headers;
  }

  async signUp({ email, password, name, confirmPassword, confirm_password }) {
    const res = await fetch(await this._authUrl('/register'), {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({
        email: email.trim(),
        password,
        confirm_password: confirmPassword || confirm_password || password,
        name: name?.trim() || email.split('@')[0]
      })
    });

    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data?.error || data?.message || 'Registration failed');
    }

    if (data.user) {
      localStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(data.user));
    }
    if (data.token) {
      localStorage.setItem(TOKEN_STORAGE_KEY, data.token);
    }

    this._notify();
    return { user: data.user, token: data.token };
  }

  async signIn({ email, password }) {
    const res = await fetch(await this._authUrl('/login'), {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({
        email: email.trim(),
        password
      })
    });

    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data?.error || data?.message || 'Invalid email or password');
    }

    if (data.user) {
      localStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(data.user));
    }
    if (data.token) {
      localStorage.setItem(TOKEN_STORAGE_KEY, data.token);
    }

    this._notify();
    return { user: data.user, token: data.token };
  }

  async signInWithGoogle(payload = {}) {
    const googleUrl = await this._authUrl('/google');
    try {
      const res = await fetch(googleUrl, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json'
        },
        body: JSON.stringify(payload)
      });

      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data?.error || data?.message || 'Google sign-in was rejected by the server.');
      }

      if (data.user) {
        localStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(data.user));
      }
      if (data.token) {
        localStorage.setItem(TOKEN_STORAGE_KEY, data.token);
      }

      this._notify();
      return { user: data.user, token: data.token };
    } catch (err) {
      if (err.name === 'TypeError' && err.message?.includes('fetch')) {
        throw new Error(`Unable to connect to authentication server at ${googleUrl}. Please verify the backend is running.`);
      }
      throw err;
    }
  }

  async forgotPassword(email) {
    const res = await fetch(await this._authUrl('/forgot-password'), {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({ email: email.trim() })
    });

    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data?.error || data?.message || 'Password recovery failed');
    }
    return data;
  }

  async resetPassword({ email, password, confirmPassword }) {
    const res = await fetch(await this._authUrl('/reset-password'), {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({
        email: email.trim(),
        password,
        confirm_password: confirmPassword || password
      })
    });

    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data?.error || data?.message || 'Password reset failed');
    }
    return data;
  }

  async signOut() {
    try {
      await fetch(await this._authUrl('/logout'), {
        method: 'POST',
        headers: this.getAuthHeaders()
      });
    } catch (err) {
      console.warn('Sign-out error:', err);
    }

    localStorage.removeItem(SESSION_STORAGE_KEY);
    localStorage.removeItem(TOKEN_STORAGE_KEY);
    this._notify();
  }

  async refreshSession() {
    const token = this.getToken();
    if (!token) return this.getState();

    try {
      const res = await fetch(await this._authUrl('/me'), {
        method: 'GET',
        headers: this.getAuthHeaders()
      });
      if (res.ok) {
        const data = await res.json();
        if (data?.user) {
          localStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(data.user));
          this._notify();
          return this.getState();
        }
      } else if (res.status === 401) {
        // Expired token
        localStorage.removeItem(SESSION_STORAGE_KEY);
        localStorage.removeItem(TOKEN_STORAGE_KEY);
        this._notify();
      }
    } catch (err) {
      console.debug('Session check offline or unauthenticated:', err);
    }
    return this.getState();
  }

  async getProfile() {
    const res = await fetch(await this._authUrl('/profile'), {
      method: 'GET',
      headers: this.getAuthHeaders()
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data?.error || 'Failed to fetch profile');
    return data.profile;
  }

  async updateProfile(profileData) {
    const res = await fetch(await this._authUrl('/profile'), {
      method: 'PUT',
      headers: this.getAuthHeaders(),
      body: JSON.stringify(profileData)
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data?.error || 'Failed to update profile');
    if (data.user) {
      localStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(data.user));
      this._notify();
    }
    return data;
  }

  // Dashboard Saved Advice
  async getSavedAdvice() {
    const res = await fetch(await this._apiUrl('/api/advice'), {
      method: 'GET',
      headers: this.getAuthHeaders()
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data?.error || 'Failed to fetch saved advice');
    return data.advice || [];
  }

  async saveAdvice(adviceData) {
    const res = await fetch(await this._apiUrl('/api/advice'), {
      method: 'POST',
      headers: this.getAuthHeaders(),
      body: JSON.stringify(adviceData)
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data?.error || 'Failed to save advice');
    return data.advice;
  }

  async deleteAdvice(adviceId) {
    const res = await fetch(await this._apiUrl(`/api/advice/${adviceId}`), {
      method: 'DELETE',
      headers: this.getAuthHeaders()
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data?.error || 'Failed to delete advice');
    return true;
  }
}

export const authClient = new KrishiAuthClient();
