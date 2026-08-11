#!/usr/bin/env python3
"""Phase 0: cluster the ~30k-series catalog into series families.

Method: normalize the `category` column (table-level grouping supplied by the
source), merging cosmetic variants (punctuation/apostrophes/spacing, THB vs US$
units, data vintages like "(2002-present)", ISIC revision tags, regional
sub-tables). Then assign each normalized table to a thematic family via ordered
keyword rules. Output: series_families.json (family id, label, theme, example
codes, count, frequencies, member tables).
"""
import csv, json, re, sys
from collections import defaultdict, Counter

SRC = sys.argv[1] if len(sys.argv) > 1 else "series_index_full_catalog.csv"

def norm_cat(c):
    c = c.replace("’", "'").replace("‘", "'").strip()
    c = re.sub(r"\s+", " ", c)
    c = c.split("|")[0].strip()                      # regional sub-table variants
    c = re.sub(r"\s*\((?:in )?(?:Millions? of )?(?:US\$|USD|US Dollars?|Baht)\)\s*$", "", c, flags=re.I)
    c = re.sub(r"\s*\(US\$\)\s*$", "", c)
    c = re.sub(r"\s*\(\d{4}\s*-\s*(present|\d{4})\)\s*$", "", c, flags=re.I)
    c = re.sub(r"\(\s*\d{4}\s*-\s*present\s*\)", "", c, flags=re.I)
    c = re.sub(r"_?\(?ISIC(\s*Rev\.?\s*[\d.]+)?\)?", "", c, flags=re.I)
    c = re.sub(r"\(New Series\s*\)", "", c, flags=re.I)
    c = c.replace("' s ", "'s ").replace("s' ", "s ").replace("'s ", "s ").replace("Banks'", "Banks")
    c = re.sub(r"\s+", " ", c).strip(" _-")
    return c.lower()

# ordered (pattern, theme) rules — first match wins
THEME_RULES = [
    (r"monetary base|monetary aggregates|money supply|narrow money|broad money|monetary survey|depository corporations survey|currency in circulation", "monetary_aggregates"),
    (r"central bank sectoral balance sheet|bank of thailand.*(balance|assets)|^bot ", "bot_balance_sheet"),
    (r"other depository|depository specialized|other financial corporations|sectoral balance sheet|financial corporations survey", "sectoral_balance_sheets"),
    (r"international reserves|reserve.*(position|assets)|forward obligations", "fx_reserves"),
    (r"exchange rate|rates of exchange|effective exchange|reer|neer|spot rate|swap point", "exchange_rates"),
    (r"interest rate|policy rate|interbank|bibor|thor|repurchase", "interest_rates"),
    (r"balance of payments|financial account|current account", "balance_of_payments"),
    (r"foreign direct investment|thai direct investment|foreign affiliates", "direct_investment"),
    (r"portfolio investment", "portfolio_flows"),
    (r"external debt|international investment position|iip", "external_position"),
    (r"export|import|^mports|trade classified|trade balance|terms of trade|foreign trade|customs houses|trade indices", "foreign_trade"),
    (r"tourism|tourist|hotel occupancy", "tourism"),
    (r"government (revenue|expense|expenditure|finance|debt|deposit|saving bond)|fiscal|treasury|budget|public sector|government domestic debt|state enterprise.*debt|sources and uses of cash", "fiscal"),
    (r"debt securities|\bbonds?\b|bills? (issued|outstanding)|securities (sale|registration|issue)|issuances? of securities|outstanding of securities", "debt_securities"),
    (r"stock exchange|set index|stock market|equity", "equity_market"),
    (r"credit card|personal loan|consumer loan", "consumer_credit"),
    (r"loans? to|credits? classified|credits in thailand|smes credits|total credits|npl|non-?performing|loans classified", "bank_credit"),
    (r"deposits classified|deposits and loans|foreign currency deposit", "bank_deposits_loans"),
    (r"commercial bank|foreign bank branches|peer group|financial institutions|specialized financial|asset management compan|liquidity coverage|capital fund|bis ratio|financial soundness", "banking_system"),
    (r"payment|cheque|ict card|e-money|funds transfer|clearing|mobile banking|internet banking|retail transactions", "payment_systems"),
    (r"consumer price|producer price|price index|inflation|\bcpi\b|\bppi\b", "prices"),
    (r"wage|labour|labor|employ|unemploy", "labour_market"),
    (r"manufacturing production|industrial|capacity utili[sz]ation|service production index", "industrial_activity"),
    (r"business sentiment|consumer confidence|economic sentiment|expectation|leading economic index|coincident", "sentiment_surveys"),
    (r"private consumption|private investment|\bpci\b|\bpii\b|retail sales index|wholesales? index", "domestic_demand_indicators"),
    (r"property|real estate|housing|land and building|construction area", "property"),
    (r"agricultur|farm|crop|rice|rubber", "agriculture"),
    (r"gdp|national income|national accounts|macro ?economic", "national_accounts"),
    (r"oil|energy|fuel|petroleum|electricity consumption", "energy"),
    (r"regional|provinces|province", "regional_activity"),
]

def theme_for(cat):
    for pat, theme in THEME_RULES:
        if re.search(pat, cat):
            return theme
    return "other"

rows = list(csv.DictReader(open(SRC, encoding="utf-8-sig")))
tables = defaultdict(list)
for r in rows:
    tables[norm_cat(r["category"])].append(r)

# family = theme + normalized table, but merge tiny tables (<8 series) into theme-level pools
families = defaultdict(lambda: {"codes": [], "freq": Counter(), "tables": set()})
for cat, members in tables.items():
    theme = theme_for(cat)
    key = (theme, cat) if len(members) >= 8 else (theme, "_small_tables_pool")
    f = families[key]
    f["tables"].add(cat)
    for m in members:
        f["codes"].append(m["series_code"])
        f["freq"][m["frequency"] or "unknown"] += 1

out = []
for i, ((theme, cat), f) in enumerate(sorted(families.items()), 1):
    label = cat if cat != "_small_tables_pool" else f"{theme}: assorted small tables"
    out.append({
        "family_id": f"F{i:03d}",
        "theme": theme,
        "label": label,
        "n_series": len(f["codes"]),
        "n_tables_merged": len(f["tables"]),
        "frequencies": dict(f["freq"]),
        "example_codes": sorted(f["codes"])[:5],
        "member_tables": sorted(f["tables"])[:12],
    })
out.sort(key=lambda x: (x["theme"], -x["n_series"]))
for i, fam in enumerate(out, 1):
    fam["family_id"] = f"F{i:03d}"

json.dump({"n_source_series": len(rows), "n_families": len(out),
           "method": "normalized category -> keyword theme; tables <8 series pooled per theme",
           "families": out},
          open("series_families.json", "w"), indent=1)
print(f"{len(rows)} series -> {len(tables)} normalized tables -> {len(out)} families")
tc = Counter(f["theme"] for f in out)
sc = Counter()
for f in out: sc[f["theme"]] += f["n_series"]
for t, n in sc.most_common(): print(f"{sc[t]:6d} series {tc[t]:3d} families  {t}")
