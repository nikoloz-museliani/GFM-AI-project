/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    "./app/**/*.{js,ts,jsx,tsx,mdx}",
    "./components/**/*.{js,ts,jsx,tsx,mdx}",
    "./lib/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        ink: "#266533",
        cream: "#F6F4DC", minty: "#BEE0C7", basil: "#266533", leaf: "#339551",
        slate: {50:"#F6F4DC",100:"#EDF2E3",200:"#D6E2CE",300:"#BDCEB6",400:"#71866E",500:"#526B52",600:"#405D43",700:"#344F37",800:"#294A30",900:"#203D28",950:"#162C1D"},
        brand: {
          50: "#E7F3E8",
          100: "#BEE0C7",
          500: "#339551",
          600: "#266533",
          700: "#204F29",
        },
      },
      fontFamily: {
        sans: ["var(--font-sans)", "system-ui", "sans-serif"],
      },
    },
  },
  plugins: [],
};
