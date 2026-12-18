#!/usr/bin/env python3
"""Rebuild data.json for the 3D government org chart.

Sources (downloaded live from GitHub, no key needed):
  unitedstates/congress-legislators: current + historical members of Congress,
  presidents and vice presidents, committees and current committee membership.
Kept by hand in roster.json: current Cabinet, Supreme Court history, current
leadership titles. Edit that file when they change.

Usage:  python3 scripts/build_data.py          (writes public/data.json)
        OFFLINE=1 python3 build_data.py (reuse already-downloaded .yaml files)
"""
import datetime, json, os, urllib.request, yaml

BASE = "https://raw.githubusercontent.com/unitedstates/congress-legislators/main/"
HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, ".cache"); os.makedirs(CACHE, exist_ok=True)
OUT = os.path.join(HERE, "..", "public", "data.json")
SINCE = "1973-01-03"  # first day of the 93rd Congress: start of the time slider

def load(name):
    p = os.path.join(CACHE, name)
    if not (os.environ.get("OFFLINE") and os.path.exists(p)):
        with urllib.request.urlopen(BASE + name, timeout=120) as r:
            open(p, "wb").write(r.read())
    return yaml.safe_load(open(p))

current = load("legislators-current.yaml")
historical = load("legislators-historical.yaml")
executive = load("executive.yaml")
comms = load("committees-current.yaml")
membership = load("committee-membership-current.yaml")
roster = json.load(open(os.path.join(HERE, "roster.json")))

PARTY = {"Democrat": "D", "Republican": "R"}
def name_of(n):
    return n.get("official_full") or f'{n.get("nickname") or n["first"]} {n["last"]}'

people, byid = [], {}
for l in historical + current:
    terms = [t for t in l["terms"] if t["end"] > SINCE]
    if not terms:
        continue
    ids = l["id"]
    first = {}
    for t in l["terms"]:
        first.setdefault(t["type"], t["start"][:4])
    t = terms[-1]
    p = {
        "id": ids["bioguide"], "n": name_of(l["name"]), "ln": l["name"]["last"],
        # each term: [chamber, start, end, state, district, party, state_rank]
        "t": [["s" if x["type"] == "sen" else "h", x["start"], x["end"], x["state"], x.get("district"),
               PARTY.get(x.get("party"), "I"), (x.get("state_rank") or "")[:1]] for x in terms],
        "since": {("s" if k == "sen" else "h"): v for k, v in first.items()},
        "url": t.get("url"), "ph": t.get("phone"), "off": t.get("address") or t.get("office"),
        "gt": ids.get("govtrack"), "icpsr": ids.get("icpsr"), "bp": ids.get("ballotpedia"),
        "c": [], "role": roster["leadership"].get(ids["bioguide"]),
    }
    people.append(p)
    byid[p["id"]] = p

# Older records often give a mid-term replacement the whole Congress as its
# term, so two people appear to hold one seat. Flag those terms (index 7) so
# the page can say the member served only part of it.
import collections
seat = collections.defaultdict(list)
for p in people:
    for t in p["t"]:
        seat[(t[0], t[3], t[4], t[1], t[2]) if t[0] == "h" else (t[0], t[3], t[6], t[1], t[2])].append(t)
for k, ts in seat.items():
    if len(ts) > 1:
        for t in ts:
            t.append(1)

committees = []
for c in comms:
    cid = c["thomas_id"]
    members = []
    for m in membership.get(cid, []):
        b = m.get("bioguide")
        if b in byid:
            members.append(b)
            byid[b]["c"].append([cid, m["title"]] if m.get("title") else [cid])
    committees.append({
        "id": cid, "full": c["name"], "ch": c["type"], "url": c.get("url"),
        "n": c["name"].replace("Senate Committee on ", "").replace("House Committee on ", "")
                      .replace("Joint Committee on ", "").replace("Committee on ", ""),
        "jur": (c.get("jurisdiction") or "")[:400], "m": members,
        "sub": [s["name"] for s in c.get("subcommittees", [])],
    })

presidency = []
for e in executive:
    for t in e["terms"]:
        if t["end"] > SINCE:
            presidency.append({"n": name_of(e["name"]), "role": "President" if t["type"] == "prez" else "Vice President",
                               "start": t["start"], "end": t["end"], "p": PARTY.get(t.get("party"), "I"),
                               "how": t.get("how"), "bg": e["id"].get("bioguide")})

out = {"built": datetime.date.today().isoformat(), "since": SINCE,
       "people": people, "committees": committees, "presidency": presidency,
       "cabinet": roster["cabinet"], "cabinet_asof": roster["cabinet_asof"], "court": roster["court"], "sources": roster["sources"]}
json.dump(out, open(OUT, "w"), separators=(",", ":"))
print(f"{len(people)} members since {SINCE}, {len(committees)} committees, "
      f"{len(presidency)} presidential terms -> data.json")
