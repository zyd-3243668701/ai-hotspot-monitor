/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#0f172a",
        paper: "#f8fafc",
        card: "#ffffff",
        line: "#e2e8f0",
        primary: "#2563eb",
        push: "#059669",
        review: "#d97706",
        drop: "#94a3b8",
      },
      spacing: {
        18: "4.5rem",
      },
    },
  },
  plugins: [],
};
