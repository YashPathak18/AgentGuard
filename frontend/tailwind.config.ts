import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        background: "var(--background)",
        surface: "var(--surface)",
        "surface-muted": "var(--surface-muted)",
        border: "var(--border)",
        text: "var(--text)",
        "text-muted": "var(--text-muted)",
        sidebar: "var(--sidebar)",
        "sidebar-text": "var(--sidebar-text)",
        primary: {
          DEFAULT: "var(--primary)",
          hover: "var(--primary-hover)",
          soft: "var(--primary-soft)",
        },
        "secondary-accent": {
          DEFAULT: "var(--secondary-accent)",
          soft: "var(--secondary-accent-soft)",
        },
        success: {
          DEFAULT: "var(--success)",
          soft: "var(--success-soft)",
        },
        warning: {
          DEFAULT: "var(--warning)",
          soft: "var(--warning-soft)",
        },
        danger: {
          DEFAULT: "var(--danger)",
          soft: "var(--danger-soft)",
        },
        info: {
          DEFAULT: "var(--info)",
          soft: "var(--info-soft)",
        },
        chart: {
          1: "#2F6F6B",
          2: "#C98A3B",
          3: "#4B5FA8",
          4: "#B5483F",
          5: "#7A8F5C",
          6: "#8A6A93",
        },
      },
      borderRadius: {
        card: "8px",
        input: "8px",
        btn: "8px",
        chip: "6px",
      },
    },
  },
  plugins: [],
};

export default config;
