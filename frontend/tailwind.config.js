/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#17150f",
        shell: "#f4f1ea",
        paper: "#fffefa",
        line: "#e2ddd2",
        accent: "#9c5117",
        brand: "#121110",
        steel: "#26241f",
      },
      fontFamily: {
        sans: ["Geist Variable", "Geist", "Segoe UI", "system-ui", "sans-serif"],
        mono: ["Geist Mono Variable", "Geist Mono", "Consolas", "ui-monospace", "monospace"],
      },
      borderRadius: {
        panel: "14px",
      },
      boxShadow: {
        card: "0 1px 0 rgba(23,21,15,0.03), 0 1px 2px rgba(23,21,15,0.05)",
        lift: "0 10px 30px -18px rgba(23,21,15,0.35), 0 1px 0 rgba(23,21,15,0.04)",
        drawer: "-16px 0 48px -24px rgba(23,21,15,0.45)",
      },
      transitionTimingFunction: {
        micro: "cubic-bezier(0.16, 1, 0.3, 1)",
      },
      keyframes: {
        shimmer: {
          "100%": { transform: "translateX(100%)" },
        },
        "fade-up": {
          from: { opacity: "0", transform: "translateY(10px)" },
          to: { opacity: "1", transform: "translateY(0)" },
        },
        "pulse-dot": {
          "0%, 100%": { opacity: "1", transform: "scale(1)" },
          "50%": { opacity: "0.45", transform: "scale(0.82)" },
        },
      },
      animation: {
        shimmer: "shimmer 1.6s infinite",
        "fade-up": "fade-up 0.55s cubic-bezier(0.16, 1, 0.3, 1) both",
        "pulse-dot": "pulse-dot 2.4s cubic-bezier(0.45, 0, 0.55, 1) infinite",
      },
    },
  },
  plugins: [],
};
