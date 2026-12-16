/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#14122b",
        shell: "#f4f3fc",
        paper: "#ffffff",
        line: "#e4e1f3",
        accent: "#6d4aff",
        accent2: "#0ea5e9",
        accent3: "#f59e0b",
        brand: "#141133",
        steel: "#251f55",
        violet: {
          50: "#f4f1ff",
          100: "#eae4ff",
          200: "#d7ccff",
          300: "#bba6ff",
          400: "#9a78ff",
          500: "#7c55ff",
          600: "#6d4aff",
          700: "#5a37d6",
          800: "#482ca8",
          900: "#3a2685",
        },
      },
      fontFamily: {
        sans: ["Geist Variable", "Geist", "Segoe UI", "system-ui", "sans-serif"],
        mono: ["Geist Mono Variable", "Geist Mono", "Consolas", "ui-monospace", "monospace"],
      },
      borderRadius: {
        panel: "16px",
        tile: "11px",
      },
      /* Depth is layered and violet-tinted: soft ambient lift, never a hard ring. */
      boxShadow: {
        card: "0 1px 2px -1px rgba(35,26,95,0.07), 0 3px 10px -3px rgba(92,60,220,0.08)",
        lift: "0 4px 10px -4px rgba(50,30,140,0.12), 0 18px 40px -22px rgba(92,60,220,0.38)",
        drawer: "-16px 0 48px -24px rgba(35,26,95,0.5)",
        inset: "inset 0 1px 0 rgba(255,255,255,0.75)",
        glow: "0 0 0 1px rgba(109,74,255,0.18), 0 10px 30px -12px rgba(109,74,255,0.45)",
      },
      backgroundImage: {
        "brand-grad": "linear-gradient(160deg, #1b1547 0%, #141133 45%, #0d0b26 100%)",
        "accent-grad": "linear-gradient(135deg, #6d4aff 0%, #9b5cff 45%, #ec4899 100%)",
        "sky-grad": "linear-gradient(135deg, #0ea5e9 0%, #22d3ee 100%)",
        "amber-grad": "linear-gradient(135deg, #f59e0b 0%, #fb7185 100%)",
        "emerald-grad": "linear-gradient(135deg, #10b981 0%, #34d399 100%)",
        "shell-grad":
          "radial-gradient(1200px 520px at 8% -10%, rgba(124,85,255,0.16), transparent 60%), radial-gradient(900px 480px at 100% 0%, rgba(14,165,233,0.14), transparent 55%), radial-gradient(700px 460px at 60% 110%, rgba(236,72,153,0.10), transparent 60%)",
      },
      /* Fixed stacking scale: nav < overlay < modal < toast. */
      zIndex: {
        nav: "20",
        overlay: "40",
        modal: "50",
        toast: "60",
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
