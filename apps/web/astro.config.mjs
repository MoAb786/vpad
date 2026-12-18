import { defineConfig } from 'astro/config';
import tailwind from '@astrojs/tailwind';
import { loadEnv } from 'vite';

const env = loadEnv(process.env.NODE_ENV || 'development', '../../', '');

export default defineConfig({
  site: env.PUBLIC_SITE_URL || 'https://vpad.moab.workers.dev',
  integrations: [tailwind()],
  output: 'static',
  vite: {
    envDir: '../../',
    define: {
      'import.meta.env.PUBLIC_SUPABASE_URL': JSON.stringify(
        env.PUBLIC_SUPABASE_URL || env.SUPABASE_URL || ''
      ),
      'import.meta.env.PUBLIC_SUPABASE_ANON_KEY': JSON.stringify(
        env.PUBLIC_SUPABASE_ANON_KEY || env.SUPABASE_ANON_KEY || ''
      ),
    },
  },
});
