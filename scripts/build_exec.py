#!/usr/bin/env python3
"""Build public/exec.json: the federal executive branch as a tree of agencies and their heads.

Sources
  Structure  Federal Register agencies API (every agency that publishes rules/notices,
             with its parent agency): https://www.federalregister.gov/developers/documentation/api/v1
  Activity   Federal Register document counts per agency since ACTIVE_SINCE (inactive = none).
  Officials  Not built here: the page loads Senate-confirmed officials live from /api/officials.
  Cabinet    scripts/roster.json (hand-kept, from whitehouse.gov) overrides department heads.

Run: python3 scripts/build_exec.py   (the "Build executive branch" GitHub Action runs it weekly)
"""
import json, os, re, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "public", "exec.json")
UA = {"User-Agent": "government-org-chart/1.0 (https://github.com/brianfulle17/government-org-chart)"}

def get(url, headers=None):
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())

# Agencies in the Federal Register list that belong to Congress or the courts, not the executive.
NOT_EXECUTIVE = re.compile(r"^(Library of Congress|Copyright Office|Copyright Royalty|Government Accountability Office|"
    r"Government Publishing Office|Government Printing Office|Architect of the Capitol|Congressional Budget Office|"
    r"Judicial Conference|Administrative Office of United States Courts|Federal Judicial Center|"
    r"United States Sentencing Commission|Sentencing Commission|Senate|House of Representatives|"
    r"Joint Board for|Office of Compliance|Office of Congressional|Congressional|Supreme Court|"
    r"Medicare Payment Advisory|Medicaid and CHIP Payment)", re.I)

DEPARTMENTS = [  # order of presidential succession; second item matches Federal Register names
    ("state", "State Department"), ("treas", "Treasury Department"), ("war", r"(Defense|War) Department"),
    ("ag", "Justice Department"), ("int", "Interior Department"), ("ag2", "Agriculture Department"),
    ("com", "Commerce Department"), ("lab", "Labor Department"), ("hhs", "Health and Human Services Department"),
    ("hud", "Housing and Urban Development Department"), ("dot", "Transportation Department"),
    ("doe", "Energy Department"), ("ed", "Education Department"), ("va", "Veterans Affairs Department"),
    ("dhs", "Homeland Security Department"),
]

def domain(u):
    try:
        return urllib.parse.urlparse(u or "").netloc.lower().removeprefix("www.")
    except Exception:
        return ""

def norm(s):
    s = (s or "").lower().replace("&", "and")
    s = re.sub(r"^(the|u\.?s\.?|united states)\s+", "", s)
    m = re.match(r"^(.*) department$", s)  # "Labor Department" -> "department of labor"
    if m: s = "department of " + m.group(1)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()

# ---------- structure ----------
fr = get("https://www.federalregister.gov/api/v1/agencies")
agencies = {}
for a in fr:
    if NOT_EXECUTIVE.search(a.get("name") or ""):
        continue
    agencies[a["id"]] = {
        "id": f"a{a['id']}", "n": a["name"], "short": a.get("short_name") or "",
        "parent": a.get("parent_id"), "desc": (a.get("description") or "").strip()[:600],
        "url": a.get("agency_url") or "", "fr": a.get("url") or "", "slug": a.get("slug") or "",
    }
# Parents that were filtered out make their children top level; drop dangling links.
for a in agencies.values():
    if a["parent"] not in agencies:
        a["parent"] = None

# ---------- which agencies are still active ----------
# An agency with no Federal Register documents since ACTIVE_SINCE is treated as inactive or defunct
# (e.g. ACTION, the old Customs Service). Rarely-publishing units can land here too; the page says so.
ACTIVE_SINCE = "2022-01-01"
facets = get("https://www.federalregister.gov/api/v1/documents/facets/agency?" +
             urllib.parse.urlencode({"conditions[publication_date][gte]": ACTIVE_SINCE}))
counts = {slug: v.get("count", 0) for slug, v in facets.items()}
for a in agencies.values():
    a["docs"] = counts.get(a.pop("slug"), 0)
    a["active"] = a["docs"] > 0
# Keep a parent active if any child is.
for a in agencies.values():
    p = a["parent"]
    while a["active"] and p in agencies and not agencies[p]["active"]:
        agencies[p]["active"] = True; p = agencies[p]["parent"]

# ---------- cabinet overrides and grouping ----------
roster = json.load(open(os.path.join(HERE, "roster.json")))
cab = {c["id"]: c for c in roster["cabinet"]}
dept_ids = {}
for key, pat in DEPARTMENTS:
    for fid, a in agencies.items():
        if a["parent"] is None and re.fullmatch(pat, a["n"]):
            dept_ids[fid] = key
            a["kind"] = "dept"
            a["order"] = [k for k, _ in DEPARTMENTS].index(key)
            if key in cab:
                a["cabinet"] = cab[key]["n"]
                a["title"] = cab[key]["t"]
CABINET_LEVEL = {"dni": r"National Intelligence.*Director|Director of National Intelligence.*|National Intelligence, Office of the Director of",
                 "cia": r"Central Intelligence Agency", "omb": r"Management and Budget Office|Office of Management and Budget",
                 "ustr": r"Trade Representative, Office of United States|Office of the United States Trade Representative|United States Trade Representative",
                 "epa": r"Environmental Protection Agency", "sba": r"Small Business Administration"}
for key, pat in CABINET_LEVEL.items():
    for fid, a in agencies.items():
        if re.fullmatch(pat, a["n"]):
            a["kind"] = "cablevel"; a["cabinet"] = cab[key]["n"]; a["title"] = cab[key]["t"]; a["parent"] = None
            break
for fid, a in agencies.items():
    if a["parent"] is None and fid not in dept_ids and a.get("kind") != "cablevel":
        a["kind"] = "eop" if a["n"] == "Executive Office of the President" else "independent"

out = {"built": __import__("datetime").date.today().isoformat(),
       "activeSince": ACTIVE_SINCE,
       "sources": {"structure": "federalregister.gov/api/v1/agencies", "cabinet": "scripts/roster.json",
                   "officials": "/api/officials (Congress.gov nominations, confirmed)"},
       "agencies": sorted(agencies.values(), key=lambda a: a["n"])}
json.dump(out, open(OUT, "w"), separators=(",", ":"))
tops = sum(1 for a in agencies.values() if a["parent"] is None)
print(f"{len(agencies)} executive agencies ({tops} top level, {len(dept_ids)} departments), "
      f"{sum(a['active'] for a in agencies.values())} active, cabinet-level: {[a['n'] for a in agencies.values() if a.get('kind')=='cablevel']}")
