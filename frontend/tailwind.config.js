/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        /* Deep pine ink: softer than black, high contrast on light paper. */
        ink: "#16302b",
        /* Sea-glass neutrals: mint-tinted paper keeps the page light and calm. */
        shell: "#f5faf7",
        paper: "#ffffff",
        line: "#dfede7",
        /* Calm teal = trust + balance; sky = clarity; amber = warm attention. */
        accent: "#0f8a74",
        accent2: "#2f9bc7",
        accent3: "#d98a1f",
        brand: "#eef8f4",
        steel: "#dcefe8",
        /* Teal-tinted neutral scale: one gray family for the whole app.
           Replaces Tailwind's blue-grey slate so text, borders and muted
           labels sit on the same hue as the sea-glass surfaces. */
        slate: {
          50: "#f3faf8",
          100: "#e7f4f1",
          200: "#cfe7e2",
          300: "#aad0c8",
          400: "#7fb0a8",
          500: "#4f7771",
          600: "#3e625d",
          700: "#34504c",
          800: "#2c4340",
          900: "#273a38",
          950: "#142422",
        },
        sea: {
          50: "#f0faf7",
          100: "#e0f4ee",
          200: "#c2e9df",
          300: "#96d8ca",
          400: "#62c0ae",
          500: "#2fa690",
          600: "#0f8a74",
          700: "#0b6f5e",
          800: "#0a594c",
          900: "#0a463e",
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
      /* Depth is layered and sea-tinted: soft ambient lift, never a hard ring. */
      boxShadow: {
        card: "0 1px 2px -1px rgba(16,48,43,0.05), 0 3px 10px -3px rgba(15,138,116,0.08)",
        lift: "0 4px 10px -4px rgba(16,48,43,0.08), 0 18px 40px -22px rgba(15,138,116,0.28)",
        drawer: "-16px 0 48px -24px rgba(16,48,43,0.35)",
        inset: "inset 0 1px 0 rgba(255,255,255,0.8)",
        glow: "0 0 0 1px rgba(15,138,116,0.16), 0 10px 30px -12px rgba(15,138,116,0.32)",
      },
      backgroundImage: {
        /* Light rail: mint paper to pale sky, no dark slab. */
        "brand-grad": "linear-gradient(170deg, #f0faf7 0%, #e6f5ef 55%, #e2f3f4 100%)",
        "accent-grad": "linear-gradient(135deg, #0b6f5e 0%, #0f8a74 55%, #1c8aa8 100%)",
        "sky-grad": "linear-gradient(135deg, #2f9bc7 0%, #67c4d8 100%)",
        "amber-grad": "linear-gradient(135deg, #b86f12 0%, #d98a1f 100%)",
        "emerald-grad": "linear-gradient(135deg, #0f8a74 0%, #35b99c 100%)",
        "shell-grad":
          "radial-gradient(1100px 520px at 6% -8%, rgba(15,138,116,0.10), transparent 60%), radial-gradient(900px 460px at 100% 0%, rgba(47,155,199,0.10), transparent 55%), radial-gradient(700px 440px at 62% 112%, rgba(217,138,31,0.07), transparent 60%)",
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
