// GET /api/news?name=Elizabeth%20Warren&date=2026-11-15
// Articles mentioning a person in the four weeks around a date, merged from:
//   - The Guardian Open Platform Content API (env GUARDIAN_API_KEY; 1999+)
//   - GDELT 2.0 DOC API, thousands of outlets (no key; 2017+; heavily rate limited, best effort)
// Responses are cached at Vercel's edge, so each name/date is fetched from the sources rarely.

const DAY = 864e5;
const iso = d => d.toISOString().slice(0, 10);
const timeout = ms => AbortSignal.timeout(ms);

async function nyt(name, start, end) {
  const key = process.env.NYT_API_KEY;
  if (!key) return { status: 'no key' };
  const p = new URLSearchParams({ q: `"${name}"`, begin_date: iso(start).replace(/-/g, ''),
    end_date: iso(end).replace(/-/g, ''), sort: 'relevance', 'api-key': key });
  const r = await fetch(`https://api.nytimes.com/svc/search/v2/articlesearch.json?${p}`, { signal: timeout(8000) });
  if (!r.ok) return { status: `error ${r.status}` };
  const j = await r.json();
  return { status: 'ok', articles: (j.response?.docs || []).map(d => ({
    title: d.headline?.main, url: d.web_url, outlet: d.source || 'The New York Times',
    date: (d.pub_date || '').slice(0, 10), source: 'nyt' })) };
}

async function guardian(name, start, end) {
  const key = process.env.GUARDIAN_API_KEY;
  if (!key) return { status: 'no key' };
  if (end < new Date('1999-01-01')) return { status: 'before archive' };
  const p = new URLSearchParams({ q: `"${name}"`, 'from-date': iso(start), 'to-date': iso(end),
    'order-by': 'relevance', 'page-size': '30', 'show-fields': 'trailText', 'api-key': key });
  const r = await fetch(`https://content.guardianapis.com/search?${p}`, { signal: timeout(8000) });
  if (!r.ok) return { status: `error ${r.status}` };
  const j = await r.json();
  return { status: 'ok', articles: (j.response?.results || []).map(a => ({
    title: a.webTitle, url: a.webUrl, outlet: 'The Guardian', date: (a.webPublicationDate || '').slice(0, 10),
    summary: (a.fields?.trailText || '').replace(/<[^>]+>/g, ''), source: 'guardian' })) };
}

async function gdelt(name, start, end) {
  if (end < new Date('2017-01-01')) return { status: 'before archive' };
  const t = d => d.toISOString().replace(/[-:T]/g, '').slice(0, 14);
  const p = new URLSearchParams({ query: `"${name}" sourcelang:english`, mode: 'ArtList', format: 'json',
    maxrecords: '30', sort: 'HybridRel', startdatetime: t(start), enddatetime: t(end) });
  const r = await fetch(`https://api.gdeltproject.org/api/v2/doc/doc?${p}`, { signal: timeout(6000) });
  const text = await r.text();
  if (!r.ok || !text.trim().startsWith('{')) return { status: r.status === 429 ? 'rate limited' : `error ${r.status}` };
  const j = JSON.parse(text);
  return { status: 'ok', articles: (j.articles || []).map(a => ({
    title: a.title, url: a.url, outlet: a.domain,
    date: a.seendate ? `${a.seendate.slice(0, 4)}-${a.seendate.slice(4, 6)}-${a.seendate.slice(6, 8)}` : '', source: 'gdelt' })) };
}

export default async function handler(req, res) {
  const name = String(req.query.name || '').replace(/["()]/g, '').trim();
  const date = String(req.query.date || '');
  if (name.length < 3 || name.length > 80 || !/^\d{4}-\d{2}-\d{2}$/.test(date)) {
    return res.status(400).json({ error: 'Pass name (3-80 characters) and date (YYYY-MM-DD).' });
  }
  const mid = Date.parse(date + 'T12:00:00Z');
  if (Number.isNaN(mid)) return res.status(400).json({ error: 'Invalid date.' });
  const start = new Date(mid - 14 * DAY);
  const end = new Date(Math.min(mid + 14 * DAY, Date.now()));

  // The NYT closed its developer APIs to new sign-ups in Dec 2026; nyt() stays for anyone who already has a key.
  const names = process.env.NYT_API_KEY ? ['nyt', 'guardian', 'gdelt'] : ['guardian', 'gdelt'];
  const settled = await Promise.allSettled(names.map(n => ({ nyt, guardian, gdelt })[n](name, start, end)));
  const sources = {};
  const seen = new Set();
  const articles = [];
  settled.forEach((s, i) => {
    const v = s.status === 'fulfilled' ? s.value : { status: 'unreachable' };
    sources[names[i]] = v.status;
    for (const a of v.articles || []) {
      const key = (a.title || '').toLowerCase().replace(/\W+/g, ' ').trim();
      if (!key || !a.url || seen.has(key)) continue;
      seen.add(key);
      articles.push(a);
    }
  });
  // Rank by where the person appears: headline, then summary, then only in the body.
  const last = name.split(' ').pop().toLowerCase();
  for (const a of articles) {
    const t = (a.title || '').toLowerCase(), sm = (a.summary || '').toLowerCase();
    a.mention = t.includes(last) ? 'headline' : sm.includes(last) ? 'summary' : 'body';
    delete a.summary;
  }
  const rank = { headline: 0, summary: 1, body: 2 };
  articles.sort((a, b) => rank[a.mention] - rank[b.mention]);
  let passing = 0;
  for (let i = articles.length - 1; i >= 0; i--) if (articles[i].mention === 'body' && ++passing > 4) articles.splice(i, 1);
  articles.sort((a, b) => rank[a.mention] - rank[b.mention]);
  // Interleave sources so one outlet doesn't fill the list, then cap.
  const bySource = names.map(n => articles.filter(a => a.source === n));
  const mixed = [];
  for (let i = 0; mixed.length < 15 && bySource.some(l => l[i]); i++) for (const l of bySource) if (l[i] && mixed.length < 15) mixed.push(l[i]);

  const anyOk = Object.values(sources).includes('ok');
  const recent = Date.now() - mid < 30 * DAY;
  res.setHeader('Cache-Control', anyOk
    ? `public, s-maxage=${recent ? 3600 : 2592000}, stale-while-revalidate=86400`
    : 'no-store');
  return res.status(anyOk || !Object.values(sources).some(s => s.startsWith('error') || s === 'unreachable') ? 200 : 502)
    .json({ window: [iso(start), iso(end)], sources, articles: mixed });
}
