import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        bg: "#0A0E1A",
        panel: "#111827",
        "panel-2": "#1A2233",
        "panel-3": "#232E45",
        border: "#2A3651",
        "border-soft": "#1F2937",
        ink: "#F1F5F9",
        muted: "#94A3B8",
        dim: "#64748B",
        amber: "#F59E0B",
        cyan: "#06B6D4",
        verified: "#10B981",
        discrepancy: "#EF4444",
        unsupported: "#FBBF24",
        accent: "#8B5CF6",
      },
      fontFamily: {
        mono: ['"Fira Code"', "ui-monospace", "SFMono-Regular", "monospace"],
        sans: ['"Fira Sans"', "system-ui", "sans-serif"],
      },
      fontFeatureSettings: { tabular: '"tnum" 1, "zero" 1' },
      boxShadow: {
        panel: "0 1px 0 0 rgba(255,255,255,0.02) inset",
        amber: "0 0 0 2px rgba(245,158,11,0.18)",
      },
      transitionDuration: { "200": "200ms" },
      keyframes: {
        pulseDot: {
          "0%, 100%": { opacity: "1" },
          "50%": { opacity: "0.5" },
        },
      },
      animation: { pulseDot: "pulseDot 1.6s ease-in-out infinite" },
    },
  },
  plugins: [],
};
export default config;
