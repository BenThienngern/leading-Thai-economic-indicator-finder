#!/usr/bin/env python3
"""B4: link frozen-config episodes to registry crises by macro_window date overlap."""
import json

def mkey(m): y, mo = m.split('-'); return int(y)*12 + int(mo)
det = json.load(open('_work/episodes_frozen.json'))
reg = json.load(open('crisis-registry.json'))

ANNOT = {
 ("2008-05", "gfc_2008"): "H1-2008 real-money contraction phase (oil/CPI spike crushing real balances) within the GFC crisis phase",
 ("2009-01", "gfc_2008"): "post-Lehman surge phase (deposit flight to safety + BOT cuts + disinflation) within the GFC crisis phase",
 ("2011-02", "floods_depositshift_2011"): "deposit-shift boom running BEFORE and through the Oct-Dec 2011 floods; spike precedes the flood trigger (registry has no crisis_pre phase by user design)",
 ("2020-04", "covid_2020"): "lockdown-era precautionary deposit surge + transfers, matching the covid crisis phase almost exactly",
 ("2022-07", "inflation_stall_2022"): "real contraction at the CPI peak (denominator effect + credit stall), core of the crisis phase",
}

out = {"_generated_from": {"script": "spike_detect.py", "config": "detect_config.json (frozen)",
       "series": "thailand_broad_money_regimes_monthly.csv:real_broad_money_yoy_pct"},
       "config_echo": det["config"], "episodes": [], "crises_without_episode": []}

linked_crises = set()
for ep in det["episodes"]:
    s, e = mkey(ep["start"]), mkey(ep["end"])
    links, notes = [], []
    for c in reg["crises"]:
        cs, ce = mkey(c["macro_window"]["start"]), mkey(c["macro_window"]["end"])
        if s <= ce and e >= cs:
            links.append(c["crisis_id"]); linked_crises.add(c["crisis_id"])
            notes.append(ANNOT.get((ep["start"], c["crisis_id"]), "date overlap with macro window; ANNOTATION MISSING - flag for review"))
    out["episodes"].append({"episode": ep, "linked_crises": links,
        "link_note": "; ".join(notes) if notes else "no overlap with any registry crisis",
        "case": "crisis_spike" if links else "noncrisis_spike"})

for c in reg["crises"]:
    if c["crisis_id"] not in linked_crises:
        out["crises_without_episode"].append({"crisis_id": c["crisis_id"],
            "note": "registry crisis produced no detected episode under frozen config"})

json.dump(out, open('episodes/episodes-broad-money.json', 'w'), indent=1)
cases = [e["case"] for e in out["episodes"]]
print("episodes:", len(cases), "| crisis_spike:", cases.count("crisis_spike"),
      "| noncrisis_spike:", cases.count("noncrisis_spike"),
      "| crises_without_episode:", len(out["crises_without_episode"]))
for e in out["episodes"]:
    print(" ", e["episode"]["start"], "->", e["episode"]["end"], e["episode"]["direction"], "->", e["linked_crises"])
missing = [e for e in out["episodes"] if "ANNOTATION MISSING" in e["link_note"]]
print("annotation gaps:", len(missing))
