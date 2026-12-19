# U.S. government in 3D

An interactive 3D org chart of the U.S. federal government. Fly from the three
branches down to every member of Congress, the President and Vice President, the
Cabinet and the Supreme Court. A time slider rebuilds the government for any date
since January 1973.

Each member's panel shows their voting record for the Congress on that date (ideology
score, missed votes, party-line voting, most similar colleagues, notable breaks with
their party), committee assignments (current Congress), and news from the weeks
around the selected date.

## Layout

| Path | What it is |
|---|---|
| `public/index.html` | The whole front end (Three.js from a CDN, no build step) |
| `public/data.json` | Members since 1973, presidents, justices, committees, Cabinet |
| `public/votes/{93..119}.json` | Per-Congress roll-call stats from Voteview |
| `api/activity.js` | Vercel function: `/api/activity?id=…&last=…&chamber=…&date=…` — bills sponsored/cosponsored (Congress.gov) and Congressional Record remarks (GovInfo). Needs env var `DATA_GOV_API_KEY` |
| `api/news.js` | Vercel function: `/api/news?name=…&date=YYYY-MM-DD`, merging the Guardian (1999+) and GDELT (2017+). Needs env var `GUARDIAN_API_KEY` |
| `scripts/build_data.py` | Rebuilds `data.json` from unitedstates/congress-legislators |
| `scripts/build_votes.py` | Rebuilds vote files from Voteview CSVs |
| `public/exec.json` | Executive branch agencies (Federal Register), rebuilt by `scripts/build_exec.py` |
| `api/officials.js` | Vercel function: Senate-confirmed officials of the current Congress (Congress.gov), attached to agencies on the page |
| `public/manual.json` | Offices and posts from the U.S. Government Manual (GovInfo bulk data), rebuilt by `scripts/build_manual.py`. Names there are as listed and often out of date |
| `scripts/roster.json` | Hand-kept: current Cabinet, leadership titles, Supreme Court history |
| `scripts/refresh.sh` | Runs both builds; the GitHub Action runs it every Monday |

## Run locally

    npx vercel dev        # serves public/ and /api/news at http://localhost:3000

## Refresh data

    pip install pyyaml numpy
    scripts/refresh.sh          # current Congress
    scripts/refresh.sh 93       # every Congress since 1973

`scripts/roster.json` is edited by hand when the Cabinet, leadership or Court changes.

## Sources

- Members, presidents, committees: [unitedstates/congress-legislators](https://github.com/unitedstates/congress-legislators)
- Roll calls and DW-NOMINATE: [Voteview](https://voteview.com/data) (Lewis, Poole, Rosenthal et al., UCLA)
- Cabinet: whitehouse.gov · Justices: supremecourt.gov
- News: Guardian Open Platform, [GDELT 2.0 DOC API](https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/)
