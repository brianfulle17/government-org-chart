// GET /api/activity?id=W000817&last=Warren&date=2026-11-15
// What a member of Congress did in the weeks around a date, from official records:
//   - bills and resolutions they sponsored or cosponsored (Congress.gov API, 93rd Congress on)
//   - Congressional Record entries where they spoke (GovInfo search: daily edition 1994+,
//     digitized bound edition before that)
// One free api.data.gov key serves both: set env DATA_GOV_API_KEY in Vercel.

const DAY = 864e5;
const iso = d => d.toISOString().slice(0, 10);
const ord = n => n + (['th', 'st', 'nd', 'rd'][(n % 100 - 20) % 10] || ['th', 'st', 'nd', 'rd'][n % 100] || 'th');
const BILL = { HR: 'house-bill', S: 'senate-bill', HRES: 'house-resolution', SRES: 'senate-resolution',
  HJRES: 'house-joint-resolution', SJRES: 'senate-joint-resolution',
  HCONRES: 'house-concurrent-resolution', SCONRES: 'senate-concurrent-resolution' };
const LABEL = { HR: 'H.R.', S: 'S.', HRES: 'H.Res.', SRES: 'S.Res.', HJRES: 'H.J.Res.', SJRES: 'S.J.Res.', HCONRES: 'H.Con.Res.', SCONRES: 'S.Con.Res.' };

async function bills(kind, id, key, from, to) {
  // Read pages (250 at a time); stop early once a newest-first list passes the window's start.
  const out = [];
  let total = null;
  for (let offset = 0; offset < 3000; offset += 250) {
    const p = new URLSearchParams({ api_key: key, format: 'json', limit: '250', offset: String(offset) });
    const r = await fetch(`https://api.congress.gov/v3/member/${id}/${kind}-legislation?${p}`, { signal: AbortSignal.timeout(9000) });
    if (!r.ok) return { status: `error ${r.status}`, items: out };
    const j = await r.json();
    const list = j[kind === 'sponsored' ? 'sponsoredLegislation' : 'cosponsoredLegislation'] || [];
    total = j.pagination?.count ?? total;
    for (const b of list) {
      const d = b.introducedDate || '';
      if (d && d >= from && d <= to && b.type && b.number) {
        const t = String(b.type).toUpperCase();
        out.push({ date: d, label: `${LABEL[t] || t} ${b.number}`, title: b.title || b.latestTitle || '',
          area: b.policyArea?.name || '', action: b.latestAction?.text || '',
          url: BILL[t] ? `https://www.congress.gov/bill/${ord(+b.congress)}-congress/${BILL[t]}/${b.number}` : null });
      }
    }
    const oldest = list.map(b => b.introducedDate).filter(Boolean).sort()[0];
    const desc = list.length > 1 && (list[0].introducedDate || '') >= (list[list.length - 1].introducedDate || '');
    if (!list.length || list.length < 250 || (desc && oldest && oldest < from)) break;
  }
  out.sort((a, b) => a.date.localeCompare(b.date));
  return { status: 'ok', total, items: out };
}

const PROCEDURAL = /^(CLOTURE MOTION|VOTE ON|C-SPAN|QUORUM CALL|EXECUTIVE CALENDAR|EXECUTIVE SESSION|LEGISLATIVE SESSION|MORNING BUSINESS|ADJOURNMENT|RECESS|ORDERS? FOR|ORDER OF BUSINESS|UNANIMOUS CONSENT|SIGNING AUTHORITY|AUTHORITY FOR COMMITTEES|APPOINTMENT|RESERVATION OF LEADER TIME|CONCLUSION OF|PRAYER|PLEDGE OF ALLEGIANCE|MEASURE(S)? (PLACED|READ|REFERRED)|ENROLLED BILL|ADDITIONAL COSPONSORS|STATEMENTS ON INTRODUCED|SUBMITTED RESOLUTIONS|INTRODUCTION OF BILLS|AMENDMENTS SUBMITTED|NOTICES OF HEARINGS|DAILY DIGEST|PRIVILEGES OF THE FLOOR|EXECUTIVE REPORTS|NOMINATIONS|CONFIRMATIONS|WITHDRAWAL|MESSAGES? FROM)/i;

async function speeches(last, chamber, key, from, to) {
  const collection = from >= '1994-01-01' ? 'crec' : 'crecb';
  const body = {
    query: `collection:${collection} member:${last.replace(/[^A-Za-z' -]/g, '')} publishdate:range(${from},${to})`,
    pageSize: 100, offsetMark: '*', sorts: [{ field: 'publishdate', sortOrder: 'ASC' }],
  };
  const r = await fetch(`https://api.govinfo.gov/search?api_key=${key}`, {
    method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body), signal: AbortSignal.timeout(9000) });
  if (!r.ok) return { status: `error ${r.status}`, items: [] };
  const j = await r.json();
  const items = (j.results || []).map(x => ({
    date: (x.dateIssued || '').slice(0, 10), title: x.title || '',
    section: /-Pg(S|H|E|D)/.exec(x.granuleId || '')?.[1] || '',
    url: x.packageId && x.granuleId ? `https://www.govinfo.gov/app/details/${x.packageId}/${x.granuleId}` : x.resultLink,
  }))
  // Drop procedural entries that list members without them speaking (signers, vote tallies, schedules).
  .filter(x => !PROCEDURAL.test(x.title))
  // Keep the member's own chamber plus Extensions of Remarks (House members' inserted statements).
  .filter(x => !x.section || x.section === 'D' ? true : chamber === 'senate' ? x.section === 'S' : x.section !== 'S');
  return { status: 'ok', total: j.count ?? items.length, items };
}

export default async function handler(req, res) {
  const id = String(req.query.id || '');
  const last = String(req.query.last || '').trim();
  const chamber = req.query.chamber === 'senate' ? 'senate' : 'house';
  const date = String(req.query.date || '');
  if (!/^[A-Z]\d{6}$/.test(id) || !last || !/^\d{4}-\d{2}-\d{2}$/.test(date)) {
    return res.status(400).json({ error: 'Pass id (bioguide), last, chamber and date (YYYY-MM-DD).' });
  }
  const key = process.env.DATA_GOV_API_KEY;
  if (!key) return res.status(200).json({ sources: { bills: 'no key', record: 'no key' } });
  const mid = Date.parse(date + 'T12:00:00Z');
  const billFrom = iso(new Date(mid - 30 * DAY)), billTo = iso(new Date(Math.min(mid + 30 * DAY, Date.now())));
  const recFrom = iso(new Date(mid - 14 * DAY)), recTo = iso(new Date(Math.min(mid + 14 * DAY, Date.now())));

  const [sp, co, rec] = await Promise.allSettled([
    bills('sponsored', id, key, billFrom, billTo),
    bills('cosponsored', id, key, billFrom, billTo),
    speeches(last, chamber, key, recFrom, recTo),
  ]);
  const val = s => s.status === 'fulfilled' ? s.value : { status: `unreachable (${String(s.reason?.name || s.reason).slice(0, 60)})`, items: [] };
  const out = {
    windows: { bills: [billFrom, billTo], record: [recFrom, recTo] },
    sources: { bills: val(sp).status, record: val(rec).status },
    sponsored: val(sp).items, cosponsored: val(co).items, record: val(rec).items, recordTotal: val(rec).total,
  };
  const ok = out.sources.bills === 'ok' || out.sources.record === 'ok';
  const recent = Date.now() - mid < 45 * DAY;
  res.setHeader('Cache-Control', ok ? `public, s-maxage=${recent ? 21600 : 2592000}, stale-while-revalidate=86400` : 'no-store');
  return res.json(out);
}
