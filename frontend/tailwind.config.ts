import type { Config } from 'tailwindcss';

const config: Config = {
  darkMode: 'class',
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        // Dark cybersecurity theme palette (design tokens only)
        obsidian: '#050811',
        navy: {
          950: '#070D1A',
          900: '#0B1326',
          800: '#111D38',
        },
        cyan: {
          accent: '#06B6D4',
        },
        electric: {
          blue: '#3B82F6',
        },
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'sans-serif'],
        mono: ['JetBrains Mono', 'ui-monospace', 'SFMono-Regular', 'monospace'],
      },
    },
  },
  plugins: [],
};

export default config;

