import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        'bg-0': 'var(--bg-0)',
        'bg-1': 'var(--bg-1)',
        'bg-2': 'var(--bg-2)',
        'bg-3': 'var(--bg-3)',
        line: 'var(--line)',
        'line-strong': 'var(--line-strong)',
        'ink-0': 'var(--ink-0)',
        'ink-1': 'var(--ink-1)',
        'ink-2': 'var(--ink-2)',
        'ink-3': 'var(--ink-3)',
        accent: 'var(--accent)',
        good: 'var(--good)',
        warn: 'var(--warn)',
        crit: 'var(--crit)',
        info: 'var(--info)',

        // Primary backgrounds
        "bg-primary": "#0a0e27",
        "bg-secondary": "#13182e",
        "bg-tertiary": "#1a1f3a",
        "bg-hover": "#252a47",

        // Accent colors
        "accent-primary": "#00d9ff",
        "accent-secondary": "#7c3aed",
        "accent-success": "#10b981",
        "accent-warning": "#f59e0b",
        "accent-danger": "#ef4444",
        "accent-info": "#3b82f6",

        // Text colors
        "text-primary": "#e5e7eb",
        "text-secondary": "#9ca3af",
        "text-tertiary": "#6b7280",
        "text-accent": "#00d9ff",

        // Graph node colors
        "node-default": "#3b82f6",
        "node-vasp": "#10b981",
        "node-suspect": "#ef4444",
        "node-mixer": "#f59e0b",
        "node-unknown": "#6b7280",

        // Edge colors
        "edge-default": "#374151",
        "edge-large": "#00d9ff",
        "edge-suspicious": "#ef4444",
      },
      fontFamily: {
        sans: ["var(--font-inter)", "system-ui", "sans-serif"],
        mono: ["var(--font-jetbrains-mono)", "Fira Code", "monospace"],
        display: ["var(--font-orbitron)", "sans-serif"],
      },
      boxShadow: {
        "glow-cyan": "0 0 20px rgba(0, 217, 255, 0.3)",
        "glow-purple": "0 0 20px rgba(124, 58, 237, 0.3)",
        "glow-danger": "0 0 20px rgba(239, 68, 68, 0.3)",
      },
      animation: {
        "pulse-slow": "pulse 3s cubic-bezier(0.4, 0, 0.6, 1) infinite",
        "gradient-shift": "gradient-shift 3s ease infinite",
      },
      keyframes: {
        "gradient-shift": {
          "0%, 100%": { backgroundPosition: "0% 50%" },
          "50%": { backgroundPosition: "100% 50%" },
        },
      },
      backdropBlur: {
        xs: "2px",
      },
    },
  },
  plugins: [],
};

export default config;
