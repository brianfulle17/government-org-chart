#!/usr/bin/env python3
"""Build public/manual.json from the United States Government Manual (GovInfo bulk data).

The Manual's "leadership tables" list each agency's offices with their officials, including
acting officials and vacancies. Agencies refresh these lists unevenly (many still name officials from
earlier administrations), so the page uses them for structure (offices and posts) and shows the listed
name only as "listed in the Manual", never as the current officeholder.
Each agency's list carries the Manual's own "updated" note when there is one, since some
agencies update their entries less often than others.

Usage: python3 scripts/build_manual.py [path/to/GOVMAN-YYYY-MM-DD.xml]
       (without a path, downloads the newest edition listed below)
"""
import io, json, os, re, sys, urllib.request, zipfile
import xml.etree.ElementTree as ET

EDITION = "2025/GOVMAN-2025-12-31"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "public", "manual.json")

def clean(s):
    return re.sub(r"\s+", " ", (s or "").replace("\xa0", " ")).strip()

if len(sys.argv) > 1:
    root = ET.parse(sys.argv[1]).getroot()
else:
    url = f"https://www.govinfo.gov/bulkdata/GOVMAN/{EDITION}.zip"
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "government-org-chart"}), timeout=120) as r:
        z = zipfile.ZipFile(io.BytesIO(r.read()))
    root = ET.fromstring(z.read(z.namelist()[0]))

entities = []
for e in root.iter("Entity"):
    cat = clean(e.findtext("Category"))
    tables, note, current = [], "", None
    for t in e.iter("LeaderShipTable"):
        head = clean(t.findtext("Header")).rstrip("—-: ")
        if re.search(r"updated|list of key personnel", head, re.I):
            note = head; continue
        rows = []
        for v in t.iter("Values"):
            name, title = clean(v.findtext("NameColumnValue")), clean(v.findtext("TitleColumnValue"))
            if not title or re.fullmatch(r"[-–—_\s]+", title):
                continue
            vacant = not name or re.search(r"\(?vacan(t|cy)\)?", name, re.I)
            acting = bool(re.search(r",?\s*\(?acting\)?$", name, re.I))
            name = re.sub(r",?\s*\(?acting\)?$", "", name, flags=re.I).strip()
            title = title[0] + title[1:].lower() if title.isupper() else title
            rows.append(["" if vacant else name, title, 1 if acting else 0])
        if not rows:
            continue
        # Tables with no header (or just "*") continue the previous office's list.
        head = head.strip("* ")
        if not head and current is not None:
            current["p"] += rows; continue
        current = {"h": head.title() if head.isupper() else head, "p": rows}
        tables.append(current)
    if not tables and "Executive" not in cat:
        continue
    web = next((clean(w.text) for w in e.iter("WebAddress") if clean(w.text)), "")
    entities.append({"n": clean(e.findtext("AgencyName")), "cat": cat, "web": web,
                     "mission": clean(e.findtext("MissionStatement"))[:500], "note": note, "tables": tables})

edition = re.search(r"GOVMAN-(\d{4}-\d{2}-\d{2})", EDITION).group(1)
json.dump({"edition": edition, "source": f"https://www.govinfo.gov/bulkdata/GOVMAN/{EDITION}.zip", "entities": entities},
          open(OUT, "w"), separators=(",", ":"))
people = sum(len(t["p"]) for e in entities for t in e["tables"])
print(f"{len(entities)} entities, {sum(len(e['tables']) for e in entities)} offices, {people} listed posts "
      f"({sum(1 for e in entities for t in e['tables'] for p in t['p'] if not p[0])} vacant, "
      f"{sum(p[2] for e in entities for t in e['tables'] for p in t['p'])} acting) -> public/manual.json")
