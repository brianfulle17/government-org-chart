// GET /api/news?name=Elizabeth%20Warren&date=2026-11-15
// News articles mentioning a person in the four weeks around a date, from the
// GDELT 2.0 DOC API (free, no key). GDELT's searchable archive starts in 2017.
// Responses are cached at Vercel's edge so GDELT's rate limit is rarely hit.

const DAY = 864e5;
const COVERAGE_START = Date.parse('2017-01-01T00:00:00Z');
const gdeltTime = d => d.toISOString().replace(/[-:T]/g, '').slice(0, 14);

export default async function handler(req, res) {
  const name = String(req.query.name || '').replace(/["()]/g, '').trim();
  const date = String(req.query.date || '');
  if (name.length < 3 || name.length > 80 || !/^\d{4}-\d{2}-\d{2}$/.test(date)) {
    return res.status(400).json({ error: 'Pass name (3-80 characters) and date (YYYY-MM-DD).' });
  }
  const mid = Date.parse(date + 'T12:00:00Z');
  if (Number.isNaN(mid)) return res.status(400).json({ error: 'Invalid date.' });
  if (mid < COVERAGE_START) {
    res.setHeader('Cache-Control', 'public, s-maxage=31536000');
    return res.json({ coverage: false, articles: [] });
  }
  const start = new Date(mid - 14 * DAY);
  const end = new Date(Math.min(mid + 14 * DAY, Date.now()));
  const params = new URLSearchParams({
    query: `"${name}" sourcelang:english`,
    mode: 'ArtList', format: 'json', maxrecords: '50', sort: 'HybridRel',
    startdatetime: gdeltTime(start), enddatetime: gdeltTime(end),
  });
  let text;
  try {
    const r = await fetch(`https://api.gdeltproject.org/api/v2/doc/doc?${params}`, {
      headers: { 'user-agent': 'government-org-chart (github.com/brianfulle17/government-org-chart)' },
      signal: AbortSignal.timeout(12000),
    });
    text = await r.text();
  } catch {
    return res.status(502).json({ error: 'The news source did not respond. Try again shortly.' });
  }
  let data;
  try { data = text.trim() ? JSON.parse(text) : { articles: [] }; }
  catch { return res.status(503).json({ error: 'The news source is busy (rate limited). Try again in a few seconds.' }); }

  // One article per headline; GDELT often lists the same wire story many times.
  const seen = new Set();
  const articles = [];
  for (const a of data.articles || []) {
    const key = (a.title || '').toLowerCase().replace(/\W+/g, ' ').trim();
    if (!key || seen.has(key)) continue;
    seen.add(key);
    articles.push({ title: a.title, url: a.url, outlet: a.domain, seen: a.seendate, country: a.sourcecountry });
    if (articles.length === 12) break;
  }
  const recent = Date.now() - mid < 30 * DAY;
  res.setHeader('Cache-Control', `public, s-maxage=${recent ? 3600 : 2592000}, stale-while-revalidate=86400`);
  return res.json({ coverage: true, from: date, window: [start.toISOString().slice(0, 10), end.toISOString().slice(0, 10)], articles });
}
