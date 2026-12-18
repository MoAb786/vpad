import type { APIRoute } from 'astro';

interface SitemapEntry {
  path: string;
  lastmod: string;
  changefreq: 'daily' | 'weekly' | 'monthly';
  priority: string;
}

const SECTIONS: { comment: string; entries: SitemapEntry[] }[] = [
  {
    comment: 'Home / Core Pages',
    entries: [
      { path: '/', lastmod: '2026-12-17', changefreq: 'weekly', priority: '1.0' },
    ],
  },
  {
    comment: 'Product, Tool & Workspace Pages',
    entries: [
      { path: '/download/', lastmod: '2026-12-17', changefreq: 'weekly', priority: '0.9' },
      { path: '/tasks/', lastmod: '2026-12-17', changefreq: 'weekly', priority: '0.9' },
      { path: '/transcribe/', lastmod: '2026-12-17', changefreq: 'weekly', priority: '0.9' },
      { path: '/snippets/', lastmod: '2026-12-17', changefreq: 'weekly', priority: '0.9' },
      { path: '/modes/', lastmod: '2026-12-17', changefreq: 'weekly', priority: '0.9' },
      { path: '/notes/', lastmod: '2026-12-17', changefreq: 'weekly', priority: '0.9' },
      { path: '/history/', lastmod: '2026-12-17', changefreq: 'weekly', priority: '0.8' },
      { path: '/projects/', lastmod: '2026-12-17', changefreq: 'weekly', priority: '0.8' },
      { path: '/settings/', lastmod: '2026-12-17', changefreq: 'monthly', priority: '0.7' },
    ],
  },
  {
    comment: 'About',
    entries: [
      { path: '/about/', lastmod: '2026-12-17', changefreq: 'monthly', priority: '0.8' },
    ],
  },
  {
    comment: 'Contact',
    entries: [
      { path: '/contact/', lastmod: '2026-12-17', changefreq: 'monthly', priority: '0.5' },
    ],
  },
  {
    comment: 'Legal',
    entries: [
      { path: '/privacy/', lastmod: '2026-12-17', changefreq: 'monthly', priority: '0.3' },
      { path: '/terms/', lastmod: '2026-12-17', changefreq: 'monthly', priority: '0.3' },
    ],
  },
];

export const GET: APIRoute = ({ site }) => {
  const base = (site?.toString() || 'https://vpad.moab.workers.dev').replace(/\/$/, '');
  const sectionsXml = SECTIONS.map(({ comment, entries }) => {
    const urls = entries
      .map(
        (e) =>
          `  <url>\n    <loc>${base}${e.path}</loc>\n    <lastmod>${e.lastmod}</lastmod>\n    <changefreq>${e.changefreq}</changefreq>\n    <priority>${e.priority}</priority>\n  </url>`
      )
      .join('\n');
    return `  <!-- ${comment} -->\n${urls}`;
  }).join('\n\n');

  const body = `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${sectionsXml}\n</urlset>\n`;
  return new Response(body, {
    headers: { 'Content-Type': 'application/xml; charset=utf-8' },
  });
};
