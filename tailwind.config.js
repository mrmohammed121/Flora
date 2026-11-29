import daisyui from 'daisyui'

/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        agri: {
          primary: '#064e3b',    // Deep Forest Green
          secondary: '#047857',  // Rich Emerald
          accent: '#10b981',     // Fresh Leaf Green
          lime: '#bef264',       // Subtle Lime Accent
          limeHover: '#a3e635',
          cream: '#fcfbf7',      // Warm Off-White
          surface: '#ffffff',
          darkBg: '#04160d',     // Nocturnal Deep Forest
          darkCard: '#092316',
          darkBorder: '#144129',
        },
        forest: {
          50: '#f0fdf4',
          100: '#dcfce7',
          200: '#bbf7d0',
          300: '#86efac',
          400: '#4ade80',
          500: '#22c55e',
          600: '#16a34a',
          700: '#15803d',
          800: '#166534',
          900: '#14532d',
          950: '#052e16',
        },
        bio: {
          50: '#ecfdf5',
          100: '#d1fae5',
          200: '#a7f3d0',
          300: '#6ee7b7',
          400: '#34d399',
          500: '#10b981',
          600: '#059669',
          700: '#047857',
          800: '#065f46',
          900: '#064e3b',
          950: '#022c22',
        },
        slate: {
          850: '#151f32',
          900: '#0f172a',
          950: '#080d1a',
        },
        pathology: {
          blight: '#e11d48',
          scab: '#d97706',
          rust: '#ea580c',
          healthy: '#16a34a',
          chlorosis: '#eab308',
        }
      },
      fontFamily: {
        sans: ["'Inter'", "'Plus Jakarta Sans'", '-apple-system', 'BlinkMacSystemFont', 'sans-serif'],
        heading: ["'Manrope'", "'Outfit'", 'sans-serif'],
        manrope: ["'Manrope'", 'sans-serif'],
        inter: ["'Inter'", 'sans-serif'],
        mono: ["'JetBrains Mono'", 'monospace']
      },
      boxShadow: {
        'glow-emerald': '0 0 25px -5px rgba(16, 185, 129, 0.4)',
        'glow-amber': '0 0 25px -5px rgba(245, 158, 11, 0.4)',
        'glow-rose': '0 0 25px -5px rgba(244, 63, 94, 0.4)',
      },
      animation: {
        'pulse-subtle': 'pulse 3s cubic-bezier(0.4, 0, 0.6, 1) infinite',
        'scanline': 'scan 2.5s ease-in-out infinite',
      },
      keyframes: {
        scan: {
          '0%, 100%': { transform: 'translateY(-100%)' },
          '50%': { transform: 'translateY(100%)' },
        }
      }
    },
  },
  plugins: [daisyui],
  daisyui: {
    themes: ["emerald", "forest", "dark", "cupcake"],
    darkTheme: "forest",
  }
}

