/** @type {import('tailwindcss').Config} */
export default {
  content: ['./src/**/*.{astro,html,js,jsx,md,mdx,svelte,ts,tsx,vue}'],
  theme: {
    extend: {
      colors: {
        canvas: '#f6f2e9', // Warm rich creamy editorial canvas from DESIGN.md & deepgram reference
        'canvas-pure': '#ffffff',
        'canvas-tint': '#faeecd', // Subtle yellow-cream tint
        ink: '#181d26',
        'ink-muted': '#2c333f',
        body: '#333840',
        muted: '#525866',
        hairline: '#181d26', // Bold graphic borders like Deepgram/editorial reference
        'hairline-soft': '#d9d2c5',
        'hairline-strong': '#181d26',
        'surface-soft': '#ede7da',
        'surface-strong': '#e2dad0',
        'surface-dark': '#181d26',
        'surface-dark-elevated': '#1d1f25',
        // DESIGN.md & reference visual palette
        'signature-coral': '#e24329',
        'signature-coral-dark': '#aa2d00',
        'signature-forest': '#0a2e0e',
        'signature-cream': '#f5e9d4',
        'signature-peach': '#fcab79',
        'signature-mint': '#a8d8c4',
        'signature-yellow': '#f4d35e',
        'signature-mustard': '#d9a441',
        'signature-blue': '#254fad',
        'signature-cyan': '#2ec4b6',
        'signature-lilac': '#d8bbff',
      },
      fontFamily: {
        sans: [
          'Inter',
          '-apple-system',
          'BlinkMacSystemFont',
          '"Segoe UI"',
          'Roboto',
          'sans-serif',
        ],
        display: [
          '"Inter Display"',
          'Inter',
          '-apple-system',
          'sans-serif',
        ],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'Menlo', 'monospace'],
      },
      borderRadius: {
        xs: '2px',
        sm: '6px',
        md: '10px',
        lg: '12px',
        xl: '16px',
        '2xl': '20px',
        pill: '9999px',
      },
      boxShadow: {
        'card-subtle': '0 2px 4px rgba(24, 29, 38, 0.04)',
        'editorial-pop': '4px 4px 0px #181d26',
        'editorial-pop-lg': '6px 6px 0px #181d26',
        'editorial-pop-sm': '2px 2px 0px #181d26',
        'editorial-coral': '4px 4px 0px #aa2d00',
        'editorial-yellow': '4px 4px 0px #d9a441',
      },
    },
  },
  plugins: [],
};
