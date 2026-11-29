import React, { createContext, useContext, useState, useEffect } from 'react';
import { authClient } from '../utils/authClient';

const AuthContext = createContext({
  user: null,
  token: null,
  isAuthenticated: false,
  loading: true,
  login: async () => {},
  register: async () => {},
  logout: async () => {},
  refreshSession: async () => {},
  signInWithGoogle: async () => {},
  forgotPassword: async () => {},
  resetPassword: async () => {},
  getProfile: async () => {},
  updateProfile: async () => {},
  getSavedAdvice: async () => {},
  saveAdvice: async () => {},
  deleteAdvice: async () => {}
});

export function AuthProvider({ children }) {
  const [authState, setAuthState] = useState(() => authClient.getState());
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    // Subscribe to auth state updates
    const unsubscribe = authClient.subscribe((newState) => {
      setAuthState(newState);
    });

    // Check existing session on boot
    authClient
      .refreshSession()
      .then((state) => {
        setAuthState(state);
      })
      .finally(() => {
        setLoading(false);
      });

    return unsubscribe;
  }, []);

  const login = async (email, password) => {
    return await authClient.signIn({ email, password });
  };

  const register = async (email, password, name, confirmPassword) => {
    return await authClient.signUp({ email, password, name, confirmPassword });
  };

  const logout = async () => {
    return await authClient.signOut();
  };

  const refreshSession = async () => {
    return await authClient.refreshSession();
  };

  const signInWithGoogle = async (payload) => {
    return await authClient.signInWithGoogle(payload);
  };

  const forgotPassword = async (email) => {
    return await authClient.forgotPassword(email);
  };

  const resetPassword = async (payload) => {
    return await authClient.resetPassword(payload);
  };

  const getProfile = async () => {
    return await authClient.getProfile();
  };

  const updateProfile = async (profileData) => {
    return await authClient.updateProfile(profileData);
  };

  const getSavedAdvice = async () => {
    return await authClient.getSavedAdvice();
  };

  const saveAdvice = async (adviceData) => {
    return await authClient.saveAdvice(adviceData);
  };

  const deleteAdvice = async (adviceId) => {
    return await authClient.deleteAdvice(adviceId);
  };

  return (
    <AuthContext.Provider
      value={{
        user: authState.user,
        token: authState.token,
        isAuthenticated: authState.isAuthenticated,
        loading,
        login,
        register,
        logout,
        refreshSession,
        signInWithGoogle,
        forgotPassword,
        resetPassword,
        getProfile,
        updateProfile,
        getSavedAdvice,
        saveAdvice,
        deleteAdvice
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  return useContext(AuthContext);
}
