/** @type {import('tailwindcss').Config} */
export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        bg: "rgb(var(--bg) / <alpha-value>)",
        surface: "rgb(var(--surface) / <alpha-value>)",
        raised: "rgb(var(--raised) / <alpha-value>)",
        line: "rgb(var(--line) / <alpha-value>)",
        ink: "rgb(var(--ink) / <alpha-value>)",
        mute: "rgb(var(--mute) / <alpha-value>)",
        brand: "rgb(var(--brand) / <alpha-value>)",
        watch: "rgb(var(--watch) / <alpha-value>)",
        game: "rgb(var(--game) / <alpha-value>)",
        call: "rgb(var(--call) / <alpha-value>)",
        music: "rgb(var(--music) / <alpha-value>)",
        good: "rgb(var(--good) / <alpha-value>)",
        bad: "rgb(var(--bad) / <alpha-value>)",
      },
      fontFamily: {
        display: ['"Bricolage Grotesque Variable"', "Segoe UI", "sans-serif"],
        sans: ['"Figtree Variable"', "Segoe UI", "system-ui", "sans-serif"],
      },
    },
  },
  plugins: [],
};
