/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#0d1117",
        shell: "#eceff3",
        line: "#d5dbe3",
        accent: "#b45309",
        brand: "#0b1220",
        steel: "#1c2534",
      },
      fontFamily: {
        sans: ["Geist Variable", "Geist", "Segoe UI", "system-ui", "sans-serif"],
        mono: ["Geist Mono Variable", "Geist Mono", "Consolas", "ui-monospace", "monospace"],
      },
      boxShadow: {
        card: "0 1px 0 rgba(13,17,23,0.04), 0 1px 2px rgba(13,17,23,0.06)",
        drawer: "-8px 0 24px rgba(13,17,23,0.14)",
      },
      transitionTimingFunction: {
        micro: "cubic-bezier(0.16, 1, 0.3, 1)",
      },
    },
  },
  plugins: [],
};
