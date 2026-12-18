#!/usr/bin/env python3
"""Turn Voteview roll-call data into one small JSON per Congress for the 3D org chart.

Source: Voteview (Lewis, Poole, Rosenthal et al., UCLA), https://voteview.com/data
Files used per Congress N: HS{N}_members.csv, HS{N}_votes.csv, HS{N}_rollcalls.csv
(download from https://voteview.com/static/data/out/{members,votes,rollcalls}/).

For each member of each chamber this writes:
  d1, d2   DW-NOMINATE ideology scores (dim 1: liberal -1 ... +1 conservative)
  nv       roll calls they cast a yea or nay on;  miss  share of eligible roll calls missed
  unity    share of party-unity votes (most Dems vs most Reps) where they sided with their party
  sim      colleagues who voted the same way most often (agreement share)
  x        the most-alike colleagues from the other party
  br       their most notable breaks: votes where they went against a nearly unanimous party

Usage: python3 build_votes.py <voteview_dir> <out_dir> [first_congress] [last_congress]
"""
import csv, json, os, sys
import numpy as np

src, out = sys.argv[1], sys.argv[2]
first = int(sys.argv[3]) if len(sys.argv) > 3 else 93
last = int(sys.argv[4]) if len(sys.argv) > 4 else 119
os.makedirs(out, exist_ok=True)

def read(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))

def fnum(x):
    try: return round(float(x), 3)
    except (TypeError, ValueError): return None

for n in range(first, last + 1):
    mem = read(f"{src}/HS{n}_members.csv")
    rcs = read(f"{src}/HS{n}_rollcalls.csv")
    result = {"congress": n, "chambers": {}, "m": {}}
    votes_by_ch = {"House": [], "Senate": []}
    with open(f"{src}/HS{n}_votes.csv", newline="") as f:
        for r in csv.DictReader(f):
            if r["chamber"] in votes_by_ch:
                votes_by_ch[r["chamber"]].append((int(float(r["rollnumber"])), int(float(r["icpsr"])), int(float(r["cast_code"]))))
    for chamber, ck in (("House", "h"), ("Senate", "s")):
        ms = [m for m in mem if m["chamber"] == chamber and m["bioguide_id"]]
        if not ms: continue
        icpsrs = sorted({int(float(m["icpsr"])) for m in ms})
        row = {ic: i for i, ic in enumerate(icpsrs)}
        info = {int(float(m["icpsr"])): m for m in ms}
        rc = {int(float(r["rollnumber"])): r for r in rcs if r["chamber"] == chamber}
        cols = sorted(rc); col = {r: j for j, r in enumerate(cols)}
        Y = np.zeros((len(icpsrs), len(cols)), np.int8)      # +1 yea, -1 nay, 0 otherwise
        elig = np.zeros_like(Y, dtype=bool); missed = np.zeros_like(elig)
        for rn, ic, code in votes_by_ch[chamber]:
            if ic not in row or rn not in col: continue
            i, j = row[ic], col[rn]
            if code == 0: continue
            elig[i, j] = True
            if 1 <= code <= 3: Y[i, j] = 1
            elif 4 <= code <= 6: Y[i, j] = -1
            elif code == 9: missed[i, j] = True
        party = np.array([{100: "D", 200: "R"}.get(int(float(info[ic]["party_code"] or 0)), "I") for ic in icpsrs])
        A = Y.astype(np.float32); B = np.abs(A)
        both = B @ B.T; agree = (both + A @ A.T) / 2
        with np.errstate(invalid="ignore", divide="ignore"):
            pct = np.where(both >= 25, agree / both, np.nan)
        np.fill_diagonal(pct, np.nan)
        # party-unity votes and each party's share voting yea
        dy = (A[party == "D"] == 1).sum(0); dn = (A[party == "D"] == -1).sum(0)
        ry = (A[party == "R"] == 1).sum(0); rn_ = (A[party == "R"] == -1).sum(0)
        dyes = np.where(dy + dn > 0, dy / np.maximum(dy + dn, 1), np.nan)
        ryes = np.where(ry + rn_ > 0, ry / np.maximum(ry + rn_, 1), np.nan)
        unity_vote = ((dyes > .5) & (ryes < .5)) | ((dyes < .5) & (ryes > .5))
        d1 = {ic: fnum(info[ic]["nominate_dim1"]) for ic in icpsrs}
        med = lambda p: float(np.nanmedian([d1[ic] for ic, q in zip(icpsrs, party) if q == p and d1[ic] is not None] or [np.nan]))
        clean = lambda v: None if v != v else round(v, 3)
        result["chambers"][ck] = {"votes": len(cols), "dmed": clean(med("D")), "rmed": clean(med("R"))}
        bg = [info[ic]["bioguide_id"] for ic in icpsrs]
        for i, ic in enumerate(icpsrs):
            m = info[ic]; p = party[i]
            nv = int(B[i].sum()); el = int(elig[i].sum())
            rec = {"d1": d1[ic], "d2": fnum(m["nominate_dim2"]), "nv": nv,
                   "miss": round(float(missed[i].sum()) / el, 3) if el else None, "p": p}
            if p in "DR":
                share = dyes if p == "D" else ryes
                cast = unity_vote & (B[i] > 0)
                if cast.sum():
                    sided = ((A[i] == 1) & (share > .5)) | ((A[i] == -1) & (share < .5))
                    rec["unity"] = round(float((sided & cast).sum() / cast.sum()), 3)
                # breaks: voted against a party that was >= 90% the other way
                against = (B[i] > 0) & (((A[i] == 1) & (share <= .1)) | ((A[i] == -1) & (share >= .9)))
                js = np.where(against)[0]
                js = sorted(js, key=lambda j: -abs(share[j] - .5))[:4]
                rec["br"] = []
                for j in js:
                    r = rc[cols[j]]
                    label = " · ".join(x for x in (r["bill_number"], r["vote_question"],
                                                   (r["vote_desc"] or r["dtl_desc"] or "")[:110]) if x)
                    pv = share[j] if A[i, j] == -1 else 1 - share[j]
                    rec["br"].append([f"R{ck.upper()}{n:03d}{cols[j]:04d}", r["date"], label,
                                      "Yea" if A[i, j] == 1 else "Nay", round(float(pv), 2)])
            row_pct = pct[i]
            order = [j for j in np.argsort(-np.nan_to_num(row_pct, nan=-1)) if not np.isnan(row_pct[j])]
            rec["sim"] = [[bg[j], round(float(row_pct[j]), 3)] for j in order[:6]]
            rec["x"] = [[bg[j], round(float(row_pct[j]), 3)] for j in order if party[j] != p and party[j] in "DR" and p in "DR"][:3]
            result["m"][f"{ck}:{bg[i]}"] = rec
    json.dump(result, open(f"{out}/{n}.json", "w"), separators=(",", ":"), allow_nan=False)
    print(n, {k: v["votes"] for k, v in result["chambers"].items()}, len(result["m"]), "members")
