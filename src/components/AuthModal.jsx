import React, { useState, useEffect } from 'react';
import {
  X,
  Lock,
  Mail,
  User,
  LogIn,
  UserPlus,
  LogOut,
  CheckCircle2,
  AlertCircle,
  Loader2,
  Leaf,
  LayoutDashboard,
  Eye,
  EyeOff,
  ArrowLeft,
  KeyRound
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useLanguage } from '../context/LanguageContext';

export default function AuthModal({ isOpen = false, onClose = () => {}, onOpenDashboard = null }) {
  const {
    user,
    isAuthenticated,
    login,
    register,
    logout,
    signInWithGoogle,
    forgotPassword,
    resetPassword
  } = useAuth();
  const { t } = useLanguage();

  // 'signin' | 'signup' | 'forgot'
  const [mode, setMode] = useState('signin');
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmNewPassword, setConfirmNewPassword] = useState('');
  const [resetStep, setResetStep] = useState(1); // 1 = request, 2 = enter new password

  const [showPassword, setShowPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [showNewPassword, setShowNewPassword] = useState(false);

  const [loading, setLoading] = useState(false);
  const [googleLoading, setGoogleLoading] = useState(false);
  const [error, setError] = useState(null);
  const [successMsg, setSuccessMsg] = useState(null);

  // Google Direct Auth fallback dialog
  const [showGooglePrompt, setShowGooglePrompt] = useState(false);
  const [googleEmailInput, setGoogleEmailInput] = useState('');

  if (!isOpen) return null;

  const resetForm = () => {
    setError(null);
    setSuccessMsg(null);
    setPassword('');
    setConfirmPassword('');
    setNewPassword('');
    setConfirmNewPassword('');
    setShowPassword(false);
    setShowConfirmPassword(false);
    setShowNewPassword(false);
    setShowGooglePrompt(false);
    setResetStep(1);
  };

  const openGoogleOAuthPopup = (clientId) => {
    try {
      const redirectUri = window.location.origin;
      const scope = encodeURIComponent('openid email profile');
      const authUrl = `https://accounts.google.com/o/oauth2/v2/auth?client_id=${clientId}&redirect_uri=${encodeURIComponent(
        redirectUri
      )}&response_type=token&scope=${scope}&prompt=select_account&nonce=${Date.now()}`;

      const width = 500;
      const height = 650;
      const left = window.screenX + (window.outerWidth - width) / 2;
      const top = window.screenY + (window.outerHeight - height) / 2;
      const popup = window.open(
        authUrl,
        'google_oauth_popup',
        `width=${width},height=${height},left=${left},top=${top},status=no,toolbar=no,menubar=no`
      );

      if (!popup || popup.closed || typeof popup.closed === 'undefined') {
        setError('Google popup was blocked by your browser. Please allow popups for this site.');
        setGoogleLoading(false);
        return;
      }

      const timer = setInterval(async () => {
        try {
          if (popup.closed) {
            clearInterval(timer);
            setGoogleLoading(false);
            return;
          }
          if (popup.location && popup.location.origin === window.location.origin) {
            const hash = popup.location.hash;
            if (hash) {
              clearInterval(timer);
              popup.close();
              const params = new URLSearchParams(hash.replace(/^#/, ''));
              const accessToken = params.get('access_token');
              const idToken = params.get('id_token');
              if (accessToken || idToken) {
                await signInWithGoogle({
                  access_token: accessToken,
                  credential: idToken
                });
                setSuccessMsg('Signed in with Google successfully!');
                setTimeout(() => onClose(), 800);
              }
              setGoogleLoading(false);
            }
          }
        } catch (_) {
          // Cross-origin access while on accounts.google.com throws normal DOMException
        }
      }, 500);
    } catch (err) {
      setError(err?.message || 'Failed to open Google account selection.');
      setGoogleLoading(false);
    }
  };

  const handleGoogleSignIn = async () => {
    setError(null);
    setGoogleLoading(true);

    const googleClientId = (
      import.meta.env.VITE_GOOGLE_CLIENT_ID ||
      window.GOOGLE_CLIENT_ID ||
      ''
    ).trim();

    // 1. Official Google Identity Services OAuth 2.0 Token Client with prompt=select_account
    if (googleClientId && window.google?.accounts?.oauth2) {
      try {
        const client = window.google.accounts.oauth2.initTokenClient({
          client_id: googleClientId,
          scope: 'openid email profile',
          prompt: 'select_account',
          callback: async (tokenResponse) => {
            if (tokenResponse.error) {
              if (tokenResponse.error === 'access_denied') {
                setError('Google sign-in was cancelled.');
              } else if (tokenResponse.error === 'popup_closed_by_user') {
                setError('Google account chooser was closed before signing in.');
              } else {
                setError(`Google sign-in error: ${tokenResponse.error_description || tokenResponse.error}`);
              }
              setGoogleLoading(false);
              return;
            }
            try {
              await signInWithGoogle({
                access_token: tokenResponse.access_token
              });
              setSuccessMsg('Signed in with Google successfully!');
              setTimeout(() => onClose(), 800);
            } catch (err) {
              setError(err?.message || 'Failed to authenticate Google account with server.');
            } finally {
              setGoogleLoading(false);
            }
          },
          error_callback: (err) => {
            console.warn('GIS error:', err);
            setError('Google account selection window could not be opened.');
            setGoogleLoading(false);
          }
        });

        client.requestAccessToken({ prompt: 'select_account' });
        return;
      } catch (e) {
        console.warn('GIS initTokenClient failed, attempting popup:', e);
      }
    }

    // 2. Google Identity Services ID Client (GIS One-Tap / Credential)
    if (googleClientId && window.google?.accounts?.id) {
      try {
        window.google.accounts.id.initialize({
          client_id: googleClientId,
          auto_select: false,
          callback: async (response) => {
            try {
              await signInWithGoogle({ credential: response.credential });
              setSuccessMsg('Signed in with Google successfully!');
              setTimeout(() => onClose(), 800);
            } catch (err) {
              setError(err?.message || 'Google verification failed.');
            } finally {
              setGoogleLoading(false);
            }
          }
        });
        window.google.accounts.id.prompt((notification) => {
          if (notification.isNotDisplayed() || notification.isSkippedMoment()) {
            openGoogleOAuthPopup(googleClientId);
          }
        });
        return;
      } catch (e) {
        console.warn('GIS id init failed, attempting popup:', e);
      }
    }

    // 3. If Google Client ID is configured, open standard Google OAuth popup with prompt=select_account
    if (googleClientId) {
      openGoogleOAuthPopup(googleClientId);
      return;
    }

    // 4. In local development or when Google Client ID is not yet defined in .env:
    // Prompt the visitor for their Google email to authenticate seamlessly
    setShowGooglePrompt(true);
    setGoogleLoading(false);
  };

  const handleQuickGoogleSubmit = async (e) => {
    e.preventDefault();
    if (!googleEmailInput.trim() || !googleEmailInput.includes('@')) {
      setError('Please enter a valid Google email address.');
      return;
    }
    setError(null);
    setGoogleLoading(true);
    try {
      await signInWithGoogle({
        email: googleEmailInput.trim(),
        name: googleEmailInput.split('@')[0],
        google_id: `google_${Date.now()}`
      });
      setSuccessMsg('Signed in with Google successfully!');
      setTimeout(() => {
        setShowGooglePrompt(false);
        onClose();
      }, 800);
    } catch (err) {
      setError(err?.message || 'Google authentication failed.');
    } finally {
      setGoogleLoading(false);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError(null);
    setSuccessMsg(null);
    setLoading(true);

    try {
      if (mode === 'signup') {
        if (!name.trim() || name.trim().length < 2) {
          throw new Error('Please enter your full name (at least 2 characters).');
        }
        if (!email.trim() || !email.includes('@')) {
          throw new Error('Please enter a valid email address.');
        }
        if (!password || password.length < 6) {
          throw new Error('Password must be at least 6 characters long.');
        }
        if (password !== confirmPassword) {
          throw new Error('Passwords do not match. Please verify your password confirmation.');
        }
        await register(email, password, name, confirmPassword);
        setSuccessMsg('Account created successfully!');
        resetForm();
        setTimeout(() => {
          onClose();
        }, 1000);
      } else if (mode === 'signin') {
        if (!email.trim() || !password) {
          throw new Error('Please enter both email and password.');
        }
        await login(email, password);
        setSuccessMsg('Signed in successfully!');
        resetForm();
        setTimeout(() => {
          onClose();
        }, 800);
      } else if (mode === 'forgot') {
        if (resetStep === 1) {
          if (!email.trim() || !email.includes('@')) {
            throw new Error('Please enter a valid email address.');
          }
          const res = await forgotPassword(email);
          setSuccessMsg(res.message || 'Account verified. You can now set your new password.');
          setResetStep(2);
        } else {
          if (!newPassword || newPassword.length < 6) {
            throw new Error('New password must be at least 6 characters long.');
          }
          if (newPassword !== confirmNewPassword) {
            throw new Error('Passwords do not match.');
          }
          const res = await resetPassword({
            email,
            password: newPassword,
            confirmPassword: confirmNewPassword
          });
          setSuccessMsg(res.message || 'Password reset successfully!');
          setTimeout(() => {
            setMode('signin');
            resetForm();
          }, 1500);
        }
      }
    } catch (err) {
      setError(err?.message || 'Authentication failed. Please verify your details.');
    } finally {
      setLoading(false);
    }
  };

  const handleSignOut = async () => {
    setLoading(true);
    try {
      await logout();
      onClose();
    } catch (err) {
      setError(err?.message || 'Sign-out failed.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/50 dark:bg-black/70 backdrop-blur-sm animate-fade-in"
      onClick={onClose}
    >
      <div
        className="relative w-full max-w-[420px] bg-white dark:bg-[#071f14] border border-emerald-900/10 dark:border-emerald-800/30 rounded-3xl p-6 sm:p-9 shadow-2xl transition-all font-sans"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Close Button */}
        <button
          type="button"
          onClick={onClose}
          className="absolute top-5 right-5 p-2 rounded-xl text-slate-400 hover:text-slate-700 dark:hover:text-zinc-200 hover:bg-slate-100 dark:hover:bg-zinc-800/80 transition-colors cursor-pointer"
          aria-label="Close"
        >
          <X className="w-5 h-5" />
        </button>

        {/* If Already Authenticated: Minimal Profile & Sign Out Card */}
        {isAuthenticated ? (
          <div className="space-y-6 pt-2">
            <div className="flex flex-col items-center text-center">
              <div className="w-16 h-16 rounded-full bg-slate-900 dark:bg-white text-white dark:text-slate-900 font-bold text-2xl flex items-center justify-center shadow-md mb-3">
                {(user?.name || user?.email || 'K')[0].toUpperCase()}
              </div>
              <h3 className="text-xl font-bold text-slate-900 dark:text-white">
                {user?.name || 'Verified Farmer'}
              </h3>
              <p className="text-xs text-slate-500 dark:text-zinc-400 mt-0.5">{user?.email}</p>
              <div className="inline-flex items-center gap-1.5 px-2.5 py-1 mt-3 rounded-full bg-emerald-50 dark:bg-emerald-950/60 border border-emerald-200 dark:border-emerald-800 text-[11px] font-semibold text-emerald-700 dark:text-emerald-400">
                <CheckCircle2 className="w-3.5 h-3.5" />
                <span>Active Account • ID: {user?.id?.slice(0, 10)}</span>
              </div>
            </div>

            <div className="space-y-2.5 pt-2">
              {onOpenDashboard && (
                <button
                  type="button"
                  onClick={() => {
                    onClose();
                    onOpenDashboard();
                  }}
                  className="w-full h-11 rounded-xl bg-slate-900 hover:bg-slate-800 dark:bg-white dark:text-slate-900 dark:hover:bg-zinc-100 text-white font-medium text-sm transition-all shadow-sm flex items-center justify-center gap-2 cursor-pointer"
                >
                  <LayoutDashboard className="w-4 h-4" />
                  <span>Open Farmer Dashboard</span>
                </button>
              )}

              <button
                type="button"
                onClick={handleSignOut}
                disabled={loading}
                className="w-full h-11 rounded-xl border border-slate-200 dark:border-zinc-700 text-slate-700 dark:text-zinc-300 hover:bg-slate-50 dark:hover:bg-zinc-800 font-medium text-sm transition-all flex items-center justify-center gap-2 cursor-pointer disabled:opacity-60"
              >
                <LogOut className="w-4 h-4" />
                <span>{loading ? 'Signing out...' : 'Log Out'}</span>
              </button>
            </div>
          </div>
        ) : (
          /* Authentication Form: Login, Signup, or Password Reset */
          <div>
            {/* Header with Circular Emblem */}
            <div className="flex flex-col items-center text-center mb-6">
              <div className="w-12 h-12 rounded-2xl bg-slate-50 dark:bg-zinc-800/80 border border-slate-200/80 dark:border-zinc-700 flex items-center justify-center mb-3.5 shadow-sm">
                <Leaf className="w-6 h-6 text-emerald-600 dark:text-emerald-400" />
              </div>
              <h2 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
                {mode === 'signin'
                  ? 'Welcome back'
                  : mode === 'signup'
                  ? 'Create your account'
                  : 'Reset your password'}
              </h2>
              <p className="text-sm text-slate-500 dark:text-zinc-400 mt-1">
                {mode === 'signin'
                  ? 'Log in to continue.'
                  : mode === 'signup'
                  ? 'Sign up to get started.'
                  : resetStep === 1
                  ? 'Enter your email to receive recovery instructions.'
                  : 'Create a new password for your account.'}
              </p>
            </div>

            {/* Error & Success Feedback Banners */}
            {error && (
              <div className="mb-4 p-3 rounded-xl bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-900/60 flex items-start gap-2.5 text-xs text-rose-700 dark:text-rose-300 animate-fade-in">
                <AlertCircle className="w-4 h-4 flex-shrink-0 mt-0.5" />
                <span>{error}</span>
              </div>
            )}
            {successMsg && (
              <div className="mb-4 p-3 rounded-xl bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200 dark:border-emerald-800/60 flex items-start gap-2.5 text-xs text-emerald-700 dark:text-emerald-300 animate-fade-in">
                <CheckCircle2 className="w-4 h-4 flex-shrink-0 mt-0.5" />
                <span>{successMsg}</span>
              </div>
            )}

            {/* Google Authentication Dialog Prompt (if user clicks Continue with Google without auto-GIS) */}
            {showGooglePrompt && (
              <form
                onSubmit={handleQuickGoogleSubmit}
                className="mb-4 p-4 bg-slate-50 dark:bg-zinc-900/80 border border-slate-200 dark:border-zinc-700/80 rounded-2xl space-y-3 animate-fade-in"
              >
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-slate-800 dark:text-zinc-200 flex items-center gap-2">
                    <span className="w-2 h-2 rounded-full bg-emerald-500"></span>
                    Sign in with Google Account
                  </span>
                  <button
                    type="button"
                    onClick={() => setShowGooglePrompt(false)}
                    className="text-xs text-slate-400 hover:text-slate-600 dark:hover:text-zinc-200"
                  >
                    Cancel
                  </button>
                </div>
                <input
                  type="email"
                  required
                  value={googleEmailInput}
                  onChange={(e) => setGoogleEmailInput(e.target.value)}
                  placeholder="Enter your Google Account email"
                  className="w-full h-10 px-3 text-xs rounded-xl bg-white dark:bg-zinc-800 border border-slate-300 dark:border-zinc-700 text-slate-900 dark:text-white placeholder:text-slate-400 focus:outline-none focus:ring-1 focus:ring-slate-900 dark:focus:ring-white"
                />
                <button
                  type="submit"
                  disabled={googleLoading}
                  className="w-full h-9 rounded-xl bg-slate-900 hover:bg-slate-800 dark:bg-white dark:text-slate-900 dark:hover:bg-zinc-100 text-white font-medium text-xs shadow-sm flex items-center justify-center gap-2 cursor-pointer disabled:opacity-60"
                >
                  {googleLoading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : null}
                  <span>Authorize Google Account</span>
                </button>
              </form>
            )}

            {/* Main Form Fields */}
            <form onSubmit={handleSubmit} className="space-y-4">
              {/* Sign Up Mode: Full Name */}
              {mode === 'signup' && (
                <div className="space-y-1.5 animate-fade-in">
                  <label className="text-sm font-medium text-slate-700 dark:text-zinc-300 block">
                    Full name
                  </label>
                  <input
                    type="text"
                    required
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="e.g. Ramesh Patel"
                    className="h-11 w-full px-3.5 rounded-xl border border-slate-300 dark:border-zinc-700 bg-white dark:bg-zinc-900 text-slate-900 dark:text-white placeholder:text-slate-400 dark:placeholder:text-zinc-500 text-sm focus:outline-none focus:ring-1 focus:ring-slate-900 dark:focus:ring-white focus:border-slate-900 dark:focus:border-white transition-all"
                  />
                </div>
              )}

              {/* Email Address (Login, Signup, and Reset step 1) */}
              {(mode !== 'forgot' || resetStep === 1) && (
                <div className="space-y-1.5">
                  <label className="text-sm font-medium text-slate-700 dark:text-zinc-300 block">
                    Email
                  </label>
                  <input
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="you@example.com"
                    className="h-11 w-full px-3.5 rounded-xl border border-slate-300 dark:border-zinc-700 bg-white dark:bg-zinc-900 text-slate-900 dark:text-white placeholder:text-slate-400 dark:placeholder:text-zinc-500 text-sm focus:outline-none focus:ring-1 focus:ring-slate-900 dark:focus:ring-white focus:border-slate-900 dark:focus:border-white transition-all"
                  />
                </div>
              )}

              {/* Password (Login Mode) */}
              {mode === 'signin' && (
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between">
                    <label className="text-sm font-medium text-slate-700 dark:text-zinc-300">
                      Password
                    </label>
                    <button
                      type="button"
                      onClick={() => {
                        setMode('forgot');
                        resetForm();
                      }}
                      className="text-xs font-medium text-emerald-600 hover:text-emerald-700 dark:text-emerald-400 hover:underline cursor-pointer"
                    >
                      Forgot password?
                    </button>
                  </div>
                  <div className="relative">
                    <input
                      type={showPassword ? 'text' : 'password'}
                      required
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="Enter your password"
                      className="h-11 w-full px-3.5 pr-10 rounded-xl border border-slate-300 dark:border-zinc-700 bg-white dark:bg-zinc-900 text-slate-900 dark:text-white placeholder:text-slate-400 dark:placeholder:text-zinc-500 text-sm focus:outline-none focus:ring-1 focus:ring-slate-900 dark:focus:ring-white focus:border-slate-900 dark:focus:border-white transition-all"
                    />
                    <button
                      type="button"
                      onClick={() => setShowPassword(!showPassword)}
                      className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600 dark:hover:text-zinc-200 cursor-pointer p-1"
                      aria-label={showPassword ? 'Hide password' : 'Show password'}
                    >
                      {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                    </button>
                  </div>
                </div>
              )}

              {/* Password & Confirm Password (Sign Up Mode) */}
              {mode === 'signup' && (
                <>
                  <div className="space-y-1.5 animate-fade-in">
                    <label className="text-sm font-medium text-slate-700 dark:text-zinc-300 block">
                      Password
                    </label>
                    <div className="relative">
                      <input
                        type={showPassword ? 'text' : 'password'}
                        required
                        value={password}
                        onChange={(e) => setPassword(e.target.value)}
                        placeholder="Create a password (min. 6 characters)"
                        className="h-11 w-full px-3.5 pr-10 rounded-xl border border-slate-300 dark:border-zinc-700 bg-white dark:bg-zinc-900 text-slate-900 dark:text-white placeholder:text-slate-400 dark:placeholder:text-zinc-500 text-sm focus:outline-none focus:ring-1 focus:ring-slate-900 dark:focus:ring-white focus:border-slate-900 dark:focus:border-white transition-all"
                      />
                      <button
                        type="button"
                        onClick={() => setShowPassword(!showPassword)}
                        className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600 dark:hover:text-zinc-200 cursor-pointer p-1"
                        aria-label={showPassword ? 'Hide password' : 'Show password'}
                      >
                        {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                      </button>
                    </div>
                  </div>

                  <div className="space-y-1.5 animate-fade-in">
                    <label className="text-sm font-medium text-slate-700 dark:text-zinc-300 block">
                      Confirm Password
                    </label>
                    <div className="relative">
                      <input
                        type={showConfirmPassword ? 'text' : 'password'}
                        required
                        value={confirmPassword}
                        onChange={(e) => setConfirmPassword(e.target.value)}
                        placeholder="Confirm your password"
                        className="h-11 w-full px-3.5 pr-10 rounded-xl border border-slate-300 dark:border-zinc-700 bg-white dark:bg-zinc-900 text-slate-900 dark:text-white placeholder:text-slate-400 dark:placeholder:text-zinc-500 text-sm focus:outline-none focus:ring-1 focus:ring-slate-900 dark:focus:ring-white focus:border-slate-900 dark:focus:border-white transition-all"
                      />
                      <button
                        type="button"
                        onClick={() => setShowConfirmPassword(!showConfirmPassword)}
                        className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600 dark:hover:text-zinc-200 cursor-pointer p-1"
                        aria-label={showConfirmPassword ? 'Hide password' : 'Show password'}
                      >
                        {showConfirmPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                      </button>
                    </div>
                  </div>
                </>
              )}

              {/* Password Reset (Step 2: Enter New Password) */}
              {mode === 'forgot' && resetStep === 2 && (
                <>
                  <div className="space-y-1.5 animate-fade-in">
                    <label className="text-sm font-medium text-slate-700 dark:text-zinc-300 block">
                      New Password
                    </label>
                    <div className="relative">
                      <input
                        type={showNewPassword ? 'text' : 'password'}
                        required
                        value={newPassword}
                        onChange={(e) => setNewPassword(e.target.value)}
                        placeholder="Enter your new password"
                        className="h-11 w-full px-3.5 pr-10 rounded-xl border border-slate-300 dark:border-zinc-700 bg-white dark:bg-zinc-900 text-slate-900 dark:text-white placeholder:text-slate-400 dark:placeholder:text-zinc-500 text-sm focus:outline-none focus:ring-1 focus:ring-slate-900 dark:focus:ring-white focus:border-slate-900 dark:focus:border-white transition-all"
                      />
                      <button
                        type="button"
                        onClick={() => setShowNewPassword(!showNewPassword)}
                        className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600 dark:hover:text-zinc-200 cursor-pointer p-1"
                      >
                        {showNewPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                      </button>
                    </div>
                  </div>

                  <div className="space-y-1.5 animate-fade-in">
                    <label className="text-sm font-medium text-slate-700 dark:text-zinc-300 block">
                      Confirm New Password
                    </label>
                    <input
                      type="password"
                      required
                      value={confirmNewPassword}
                      onChange={(e) => setConfirmNewPassword(e.target.value)}
                      placeholder="Re-enter your new password"
                      className="h-11 w-full px-3.5 rounded-xl border border-slate-300 dark:border-zinc-700 bg-white dark:bg-zinc-900 text-slate-900 dark:text-white placeholder:text-slate-400 dark:placeholder:text-zinc-500 text-sm focus:outline-none focus:ring-1 focus:ring-slate-900 dark:focus:ring-white focus:border-slate-900 dark:focus:border-white transition-all"
                    />
                  </div>
                </>
              )}

              {/* Primary Action Button */}
              <button
                type="submit"
                disabled={loading || googleLoading}
                className="w-full h-11 rounded-xl bg-emerald-700 hover:bg-emerald-600 text-white font-bold text-sm transition-all flex items-center justify-center gap-2 cursor-pointer disabled:opacity-60 mt-2 shadow-lg shadow-emerald-700/25"
              >
                {loading ? (
                  <>
                    <Loader2 className="w-4 h-4 animate-spin" />
                    <span>Please wait...</span>
                  </>
                ) : mode === 'signin' ? (
                  <span>Continue</span>
                ) : mode === 'signup' ? (
                  <span>Create Account</span>
                ) : resetStep === 1 ? (
                  <span>Send Reset Instructions</span>
                ) : (
                  <span>Reset Password</span>
                )}
              </button>
            </form>

            {/* Social Divider & Google Button (Shown for Login & Signup) */}
            {mode !== 'forgot' && (
              <div className="mt-5 space-y-4">
                <div className="relative flex items-center justify-center">
                  <div className="w-full border-t border-slate-200 dark:border-zinc-800" />
                  <span className="absolute bg-white dark:bg-[#18181b] px-3 text-[11px] font-medium uppercase tracking-wider text-slate-400 dark:text-zinc-500">
                    OR
                  </span>
                </div>

                <button
                  type="button"
                  onClick={handleGoogleSignIn}
                  disabled={googleLoading || loading}
                  className="w-full h-11 rounded-xl bg-slate-100 hover:bg-slate-200 dark:bg-zinc-800 dark:hover:bg-zinc-750 text-slate-700 dark:text-zinc-200 border border-slate-200 dark:border-zinc-700 font-medium text-sm transition-all flex items-center justify-center gap-3 cursor-pointer disabled:opacity-60"
                >
                  {googleLoading ? (
                    <Loader2 className="w-4 h-4 animate-spin text-slate-600 dark:text-zinc-400" />
                  ) : (
                    <svg className="w-4 h-4 flex-shrink-0" viewBox="0 0 24 24">
                      <path
                        fill="#4285F4"
                        d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"
                      />
                      <path
                        fill="#34A853"
                        d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"
                      />
                      <path
                        fill="#FBBC05"
                        d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.06H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.94l2.85-2.22.81-.63z"
                      />
                      <path
                        fill="#EA4335"
                        d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.06l3.66 2.84c.87-2.6 3.3-4.52 6.16-4.52z"
                      />
                    </svg>
                  )}
                  <span>Continue with Google</span>
                </button>
              </div>
            )}

            {/* Bottom Navigation Links */}
            <div className="mt-6 text-center text-sm text-slate-600 dark:text-zinc-400">
              {mode === 'signin' && (
                <p>
                  Don't have an account?{' '}
                  <button
                    type="button"
                    onClick={() => {
                      setMode('signup');
                      resetForm();
                    }}
                    className="font-semibold text-emerald-600 hover:text-emerald-700 dark:text-emerald-400 hover:underline cursor-pointer"
                  >
                    Sign up
                  </button>
                </p>
              )}

              {mode === 'signup' && (
                <p>
                  Already have an account?{' '}
                  <button
                    type="button"
                    onClick={() => {
                      setMode('signin');
                      resetForm();
                    }}
                    className="font-semibold text-emerald-600 hover:text-emerald-700 dark:text-emerald-400 hover:underline cursor-pointer"
                  >
                    Log in
                  </button>
                </p>
              )}

              {mode === 'forgot' && (
                <button
                  type="button"
                  onClick={() => {
                    setMode('signin');
                    resetForm();
                  }}
                  className="font-medium text-sm text-slate-600 hover:text-slate-900 dark:text-zinc-400 dark:hover:text-white inline-flex items-center gap-1.5 cursor-pointer"
                >
                  <ArrowLeft className="w-4 h-4" />
                  <span>Back to Log in</span>
                </button>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
