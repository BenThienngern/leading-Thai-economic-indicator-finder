#!/usr/bin/env python3
"""B1: convert user's regime spreadsheet -> crisis-registry.json + discrepancy checks.
User windows preserved exactly; macro_window = span of the episode's phase rows."""
import csv, json, sys
from collections import defaultdict

periods = list(csv.DictReader(open(sys.argv[1])))
monthly = list(csv.DictReader(open(sys.argv[2])))

# integrity checks
issues = []
def mkey(m): y,mo = m.split('-'); return int(y)*12+int(mo)
prev_end = None
for p in periods:
    if prev_end is not None and mkey(p['start']) != prev_end + 1:
        issues.append(f"gap/overlap: {p['start']} does not follow previous end")
    prev_end = mkey(p['end'])
months = [r['month'] for r in monthly]
if len(set(months)) != len(months): issues.append("duplicate months in monthly file")
span = mkey(months[-1]) - mkey(months[0]) + 1
if span != len(months): issues.append(f"monthly gaps: {len(months)} rows vs {span} expected")
# category agreement between files
pm = {}
for p in periods:
    for k in range(mkey(p['start']), mkey(p['end'])+1): pm[k] = (p['category'], p['episode'])
mismatch = [r['month'] for r in monthly if pm.get(mkey(r['month'])) != (r['category'], r['episode'])]
if mismatch: issues.append(f"category/episode mismatch periods vs monthly: {mismatch[:5]}...")

# registry: crisis episodes = those having any crisis/crisis_pre/recovery rows
eps = defaultdict(list)
for p in periods:
    if p['category'] != 'normal': eps[p['episode']].append(p)
ids = {"Global Financial Crisis":"gfc_2008", "Deposit-shift boom + Great Floods":"floods_depositshift_2011",
       "COVID-19":"covid_2020", "2022-23 inflation shock & stall":"inflation_stall_2022"}
registry = {"_note":"macro_window spans the user's phase rows (crisis_pre+crisis+recovery), preserved verbatim in phases[]. Windows are context, not the unit of analysis. Y basis: REAL broad money (CPI-deflated), user's convention.",
            "_source":"thailand_broad_money_regime_periods.csv + thailand_broad_money_regimes_monthly.csv (user, 2026-07)",
            "crises":[]}
for name, rows in eps.items():
    rows.sort(key=lambda r: r['start'])
    registry["crises"].append({
        "crisis_id": ids[name], "name": name,
        "macro_window": {"start": rows[0]['start'], "end": rows[-1]['end']},
        "phases": [{"start":r['start'],"end":r['end'],"category":r['category'],"rationale":r['rationale']} for r in rows],
        "trigger": None, "transmission_channels": [], "how_thai_markets_moved": None,
        "sources": [], "notes": "trigger/channels/markets filled in Phase B2 (research pass)"})
registry["baseline_periods"] = [{"start":p['start'],"end":p['end'],"episode":p['episode'],"rationale":p['rationale']} for p in periods if p['category']=='normal']
json.dump(registry, open('crisis-registry.json','w'), indent=1)
print("issues:", issues or "none")
print("crises:", [(c['crisis_id'], c['macro_window'], len(c['phases'])) for c in registry['crises']])
print("monthly range:", months[0], "->", months[-1], f"({len(months)} rows)")
