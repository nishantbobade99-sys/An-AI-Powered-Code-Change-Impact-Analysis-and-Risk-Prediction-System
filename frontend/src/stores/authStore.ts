import { create } from 'zustand';
import type { User } from '../types/api';

interface AuthState {
  token: string | null;
  user: User | null;
  theme: 'dark' | 'light';
  setAuth: (token: string, user: User) => void;
  setUser: (user: User) => void;
  clearAuth: () => void;
  toggleTheme: () => void;
}

const TOKEN_KEY = 'impactiq_token';
const USER_KEY = 'impactiq_user';
const THEME_KEY = 'impactiq_theme';

function loadInitialTheme(): 'dark' | 'light' {
  const saved = localStorage.getItem(THEME_KEY);
  const mode = saved === 'light' ? 'light' : 'dark';
  applyThemeClass(mode);
  return mode;
}

function applyThemeClass(mode: 'dark' | 'light') {
  const root = document.documentElement;
  if (mode === 'dark') {
    root.classList.add('dark');
    root.classList.remove('light');
  } else {
    root.classList.remove('dark');
    root.classList.add('light');
  }
}

export const useAuthStore = create<AuthState>((set) => ({
  token: localStorage.getItem(TOKEN_KEY),
  user: (() => {
    try {
      const raw = localStorage.getItem(USER_KEY);
      return raw ? (JSON.parse(raw) as User) : null;
    } catch {
      return null;
    }
  })(),
  theme: loadInitialTheme(),
  setAuth: (token, user) => {
    localStorage.setItem(TOKEN_KEY, token);
    localStorage.setItem(USER_KEY, JSON.stringify(user));
    set({ token, user });
  },
  setUser: (user) => {
    localStorage.setItem(USER_KEY, JSON.stringify(user));
    set({ user });
  },
  clearAuth: () => {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
    set({ token: null, user: null });
  },
  toggleTheme: () =>
    set((state) => {
      const next = state.theme === 'dark' ? 'light' : 'dark';
      localStorage.setItem(THEME_KEY, next);
      applyThemeClass(next);
      return { theme: next };
    }),
}));
