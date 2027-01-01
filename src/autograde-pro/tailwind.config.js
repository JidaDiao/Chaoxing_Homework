/** @type {import('tailwindcss').Config} */
export default {
  content: [
    './index.html',
    './App.tsx',
    './index.tsx',
    './components/**/*.{ts,tsx}',
    './services/**/*.{ts,tsx}',
    './utils/**/*.{ts,tsx}',
  ],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Fira Sans', 'system-ui', 'sans-serif'],
        mono: ['Fira Code', 'ui-monospace', 'monospace'],
      },
      colors: {
        background: '#F6F8FB',
        surface: '#FFFFFF',
        surfaceAlt: '#EEF3F8',
        border: '#E2E8F0',
        ink: '#0F172A',
        muted: '#475569',
        primary: '#1E40AF',
        secondary: '#3B82F6',
        accent: '#F59E0B',
        success: '#16A34A',
        danger: '#DC2626',
      },
      backgroundImage: {
        'grid-pattern': "linear-gradient(to right, rgba(15, 23, 42, 0.04) 1px, transparent 1px), linear-gradient(to bottom, rgba(15, 23, 42, 0.04) 1px, transparent 1px)",
      },
    },
  },
  plugins: [],
};
