/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        obsidian: "#080B16",
        surface: "#111827",
        "surface-elevated": "#161F33",
        "accent-purple": "#8B5CF6",
        "accent-blue": "#38BDF8",
        "accent-green": "#10B981",
        "text-primary": "#F8FAFC",
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "-apple-system", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "SFMono-Regular", "monospace"],
      },
      boxShadow: {
        "glow-purple": "0 0 28px rgba(139, 92, 246, 0.28)",
        "glow-blue": "0 0 24px rgba(56, 189, 248, 0.22)",
        "glow-card": "0 12px 40px -12px rgba(0, 0, 0, 0.65)",
      },
      animation: {
        "float-slow": "floatSlow 5s ease-in-out infinite",
        "pulse-subtle": "pulseSubtle 3s ease-in-out infinite",
        "gradient-shift": "gradientShift 8s ease infinite",
      },
      keyframes: {
        floatSlow: {
          "0%, 100%": { transform: "translateY(0px)" },
          "50%": { transform: "translateY(-8px)" },
        },
        pulseSubtle: {
          "0%, 100%": { opacity: "0.75" },
          "50%": { opacity: "1" },
        },
        gradientShift: {
          "0%, 100%": { backgroundPosition: "0% 50%" },
          "50%": { backgroundPosition: "100% 50%" },
        },
      },
    },
  },
  plugins: [],
};
