// SuperBot's own colours under Tailwind's names: slate is the navy ground, sky the
// brand green. Used only by scripts/build_dashboard_css.py, never by the running site.
module.exports = {
  content: ["./dashboard/templates/**/*.html", "./dashboard/assets/*.js"],
  theme: {
    extend: {
      fontFamily: {
        display: ['"Bricolage Grotesque"', "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ['"JetBrains Mono"', "ui-monospace", "Menlo", "Consolas", "monospace"],
      },
      colors: {
        slate: {
          100: "#eef3fb", 200: "#d7e0ee", 300: "#b4c1d6", 400: "#94a4bd", 500: "#8493ad",
          600: "#4a5a75", 700: "#26334b", 800: "#17223a", 900: "#0a1020", 950: "#04060e",
        },
        sky: {
          200: "#bbf7d0", 300: "#86efac", 400: "#4ade80", 500: "#16a34a", 600: "#15803d",
          700: "#166534", 800: "#14532d", 900: "#0f3d22", 950: "#052e16",
        },
      },
    },
  },
};
