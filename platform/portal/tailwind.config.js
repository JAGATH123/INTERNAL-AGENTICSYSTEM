/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    "./app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      fontFamily: {
        heading: ["Orbitron", "sans-serif"],
        body:    ["Rajdhani", "sans-serif"],
        mono:    ["Fira Code", "monospace"],
      },
      colors: {
        brand:  "#1C4D8C",
        accent: "#D93A2B",
      },
    },
  },
  plugins: [],
};
