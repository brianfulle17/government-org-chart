// GET /api/officials
// Senate-confirmed civilian officials of the current Congress, from Congress.gov nominations.
// Each: name, position (as nominated), organization, date confirmed. The page attaches them to
// agencies in the 3D tree. Needs env DATA_GOV_API_KEY. Cached for a day at the edge.

const ord = n => n + (['th', 'st', 'nd', 'rd'][(n % 100 - 20) % 10] || ['th', 'st', 'nd', 'rd'][n % 100] || 'th');

function congressNow() {
  const d = new Date();
  let y = d.getUTCFullYear();
  if (y % 2 === 0) y -= 1; else if (d.getUTCMonth() === 0 && d.getUTCDate() < 3) y -= 2;
  return Math.floor((y - 1789) / 2) + 1;
}

// "Marty Makary, of Maryland, to be Commissioner of Food and Drugs, Department of Health and Human Services."
function parse(desc) {
  const m = /^(.+?), of (?:the )?[^,]+?, to be (.+)$/.exec((desc || '').trim().replace(/\.$/, ''));
  if (!m) return null;
  let pos = m[2].replace(/, vice .*$/i, '').replace(/,? for (a|the) term.*$/i, '').replace(/,? \(new position\)$/i, '').trim();
  pos = pos.replace(/^(a|an|the) /i, '');
  return { n: m[1].trim(), pos };
}

async function page(congress, offset, key) {
  const p = new URLSearchParams({ api_key: key, format: 'json', limit: '250', offset: String(offset) });
  const r = await fetch(`https://api.congress.gov/v3/nomination/${congress}?${p}`, { signal: AbortSignal.timeout(9000) });
  if (!r.ok) throw new Error(`Congress.gov ${r.status}`);
  return (await r.json()).nominations || [];
}

export default async function handler(req, res) {
  const key = process.env.DATA_GOV_API_KEY;
  if (!key) return res.status(200).json({ error: 'no key', officials: [] });
  const congress = Number(req.query.congress) || congressNow();
  const out = [];
  try {
    // Fetch pages in parallel batches of 4 until a short page.
    for (let base = 0; base < 6000; base += 1000) {
      const pages = await Promise.all([0, 250, 500, 750].map(o => page(congress, base + o, key)));
      for (const list of pages) for (const n of list) {
        if (n.nominationType && n.nominationType.isCivilian === false) continue;
        if (!/confirmed by the senate/i.test(n.latestAction?.text || '')) continue;
        const p = parse(n.description);
        if (!p) continue;
        out.push({ ...p, org: n.organization || '', date: n.latestAction?.actionDate || '', cite: n.citation || '' });
      }
      if (pages.some(l => l.length < 250)) break;
    }
  } catch (e) {
    if (!out.length) return res.status(502).json({ error: String(e.message || e), officials: [] });
  }
  res.setHeader('Cache-Control', 'public, s-maxage=86400, stale-while-revalidate=604800');
  return res.json({ congress, label: `${ord(congress)} Congress`, officials: out });
}
