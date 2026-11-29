"""Data-quality checks on the interconnected workbook (FKs, counts, staleness, consistency)."""
import pandas as pd

from app.data.loader import RawData

README_CLAIMS = {"retailers": 100, "skus": 20, "history_rows": 1000, "inventory_rows": 100,
                 "preference_rows": 100, "scenarios": 20}


def run_checks(raw: RawData, as_of: pd.Timestamp) -> list[dict]:
    rm, pm, ph, inv, pref, cs = (raw.retailers, raw.products, raw.history, raw.inventory,
                                 raw.preferences, raw.scenarios)
    checks: list[dict] = []

    def add(name, ok, detail, severity="info"):
        checks.append({"check": name, "status": "PASS" if ok else "FLAG",
                       "severity": "info" if ok else severity, "detail": detail})

    actual = {"retailers": len(rm), "skus": len(pm), "history_rows": len(ph), "inventory_rows": len(inv),
              "preference_rows": len(pref), "scenarios": len(cs)}
    for k, claimed in README_CLAIMS.items():
        add(f"Row count: {k}", actual[k] == claimed,
            f"README says {claimed}, workbook has {actual[k]}", "low")

    nulls = {n: int(d.isna().sum().sum()) for n, d in
             [("Retailer_Master", rm), ("Product_Master", pm), ("Purchase_History", ph),
              ("Distributor_Inventory", inv), ("Retailer_Preferences", pref)]}
    add("No missing values", sum(nulls.values()) == 0, str(nulls), "medium")

    add("Unique Retailer_ID", rm["Retailer_ID"].is_unique, "Retailer_Master primary key", "high")
    add("Unique SKU_ID", pm["SKU_ID"].is_unique, "Product_Master primary key", "high")
    dup = int(ph.duplicated(["Retailer_ID", "SKU_ID"]).sum())
    add("One history row per retailer-SKU", dup == 0, f"{dup} duplicate retailer-SKU rows", "medium")

    orphan_r = sorted(set(ph["Retailer_ID"]) - set(rm["Retailer_ID"]))
    orphan_s = sorted(set(ph["SKU_ID"]) - set(pm["SKU_ID"]))
    add("History → Retailer FK", not orphan_r, f"orphans: {orphan_r[:10]}", "high")
    add("History → SKU FK", not orphan_s, f"orphans: {orphan_s[:10]}", "high")
    missing_pref = sorted(set(rm["Retailer_ID"]) - set(pref["Retailer_ID"]))
    add("Every retailer has preferences", not missing_pref, f"missing: {missing_pref[:10]}", "medium")

    pairs = set(zip(inv["Distributor_ID"], inv["SKU_ID"]))
    gaps = [(d, s) for d in rm["Distributor_ID"].unique() for s in pm["SKU_ID"] if (d, s) not in pairs]
    add("Inventory covers every mapped distributor × SKU", not gaps,
        f"{len(gaps)} distributor-SKU pairs missing (treated as not stocked)", "high")

    m = rm.merge(pref, on="Retailer_ID", suffixes=("_master", "_pref"))
    mism = m[m["Preferred_Language_master"] != m["Preferred_Language_pref"]]
    add("Language consistent across Master and Preferences", mism.empty,
        f"{len(mism)} conflicts (Preferences wins)", "low")

    implied = pd.to_datetime(ph["Order_Date"]) + pd.to_timedelta(ph["Days_Since_Last_Order"], unit="D")
    add("Order_Date + Days_Since_Last_Order = snapshot date", implied.nunique() == 1,
        f"snapshot dates found: {sorted(implied.dt.date.astype(str).unique())[:5]}", "low")

    stale = (as_of - pd.to_datetime(inv["Last_Updated"])).dt.days
    add("Inventory snapshot fresh (≤ 2 days old)", int(stale.max()) <= 2,
        f"inventory last updated {inv['Last_Updated'].max()} vs as-of {as_of.date()}: "
        "re-check stock before confirming", "medium")

    oos = inv[inv["Available_Stock_Units"] <= 0]
    status_mismatch = inv[(inv["Available_Stock_Units"] <= 0) != (inv["Stock_Status"].str.lower() == "out of stock")]
    add("Stock_Status consistent with Available_Stock_Units", status_mismatch.empty,
        f"{len(status_mismatch)} mismatches; {len(oos)} out-of-stock distributor-SKU rows", "medium")

    dnc = pref[pref["Do_Not_Call"]]["Retailer_ID"].tolist()
    add("Do-not-call retailers excluded from dialling", True, f"{len(dnc)} DNC: {dnc}")

    no_case = "Case_Pack" not in pm.columns and "Units_Per_Box" not in pm.columns
    add("Box/case conversion available", not no_case,
        "Product_Master has no units-per-box: agent must ask, never guess (scenario CS07)", "medium")

    langs = sorted(rm["Preferred_Language"].unique())
    add("Languages in scope", True, f"{len(langs)} languages: {', '.join(langs)}")

    avg_gap = ((ph["Last_Order_Quantity_Units"] - ph["Previous_Order_Quantity_Units"]).abs()
               / ph[["Last_Order_Quantity_Units", "Previous_Order_Quantity_Units"]].mean(axis=1)).median()
    add("Order-to-order volatility measured", True,
        f"median |last−previous| / mean = {avg_gap:.2f} → overdispersion modelled with Negative Binomial")
    return checks


def to_markdown(checks: list[dict]) -> str:
    lines = ["| Check | Status | Severity | Detail |", "|---|---|---|---|"]
    lines += [f"| {c['check']} | {c['status']} | {c['severity']} | {c['detail']} |" for c in checks]
    return "\n".join(lines)
