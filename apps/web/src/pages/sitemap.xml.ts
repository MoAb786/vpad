import type { APIRoute } from 'astro';

const PAGES = [
  '/',
  '/tasks/',
  '/history/',
  '/notes/',
  '/projects/',
  '/snippets/',
  '/modes/',
  '/transcribe/',
  '/settings/',
  '/about/',
  '/privacy/',
  '/terms/',
  '/contact/',
];

export const GET: APIRoute = ({ site }) => {
  const base = (site?.toString() || 'https://vpad.moab.workers.dev').replace(/\/$/, '');
  const urls = PAGES.map(
    (path) => `  <url>\n    <loc>${base}${path}</loc>\n    <changefreq>weekly</changefreq>\n  </url>`
  ).join('\n');

  const body = `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls}\n</urlset>\n`;
  return new Response(body, {
    headers: { 'Content-Type': 'application/xml; charset=utf-8' },
  });
};
