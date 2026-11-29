"""Load the companion workbook into clean pandas frames (and mirror them into SQLite)."""
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from app import config

SHEETS = [
    "README", "Retailer_Master", "Product_Master", "Purchase_History",
    "Distributor_Inventory", "Retailer_Preferences", "Call_Scenarios",
]

REQUIRED_COLUMNS = {
    "Retailer_Master": ["Retailer_ID", "Retailer_Name", "City", "State", "Preferred_Language",
                        "Outlet_Type", "Retailer_Segment", "Distributor_ID"],
    "Product_Master": ["SKU_ID", "Brand", "Product_Name", "Pack_Size", "Category", "MRP_INR",
                       "Distributor_Billing_Price_INR", "Selling_Unit"],
    "Purchase_History": ["Retailer_ID", "SKU_ID", "Order_Date", "Last_Order_Quantity_Units",
                         "Previous_Order_Quantity_Units", "Average_Monthly_Quantity_Units",
                         "Days_Since_Last_Order"],
    "Distributor_Inventory": ["Distributor_ID", "SKU_ID", "Available_Stock_Units", "Stock_Status",
                              "Last_Updated"],
    "Retailer_Preferences": ["Retailer_ID", "Preferred_Calling_Window", "Preferred_Language",
                             "Preferred_Brands", "Purchase_Frequency_Days", "Typical_Order_Value_INR",
                             "Cross_Sell_Opportunity", "Do_Not_Call_Flag"],
}

ID_COLUMNS = ["Retailer_ID", "SKU_ID", "Distributor_ID", "Transaction_ID", "Scenario_ID"]


@dataclass
class RawData:
    readme: pd.DataFrame
    retailers: pd.DataFrame
    products: pd.DataFrame
    history: pd.DataFrame
    inventory: pd.DataFrame
    preferences: pd.DataFrame
    scenarios: pd.DataFrame


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    for c in df.columns:
        if df[c].dtype == object or str(df[c].dtype).startswith("string"):
            df[c] = df[c].astype("string").str.strip()
    for c in ID_COLUMNS:
        if c in df.columns:
            df[c] = df[c].str.upper()
    return df


def load_workbook(path: Path | None = None) -> RawData:
    path = Path(path or config.DATA_PATH)
    if not path.exists():
        raise FileNotFoundError(f"Workbook not found: {path}. Set DATA_PATH in .env")
    frames = {s: _clean(pd.read_excel(path, sheet_name=s)) for s in SHEETS}
    for sheet, cols in REQUIRED_COLUMNS.items():
        missing = [c for c in cols if c not in frames[sheet].columns]
        if missing:
            raise ValueError(f"Sheet {sheet} is missing columns {missing}")

    frames["Retailer_Preferences"]["Do_Not_Call"] = (
        frames["Retailer_Preferences"]["Do_Not_Call_Flag"].str.lower().isin(["yes", "y", "true", "1"])
    )
    for c in ["Last_Order_Quantity_Units", "Previous_Order_Quantity_Units",
              "Average_Monthly_Quantity_Units", "Days_Since_Last_Order"]:
        frames["Purchase_History"][c] = pd.to_numeric(frames["Purchase_History"][c], errors="coerce")
    frames["Distributor_Inventory"]["Available_Stock_Units"] = pd.to_numeric(
        frames["Distributor_Inventory"]["Available_Stock_Units"], errors="coerce").fillna(0).astype(int)

    return RawData(
        readme=frames["README"],
        retailers=frames["Retailer_Master"],
        products=frames["Product_Master"],
        history=frames["Purchase_History"],
        inventory=frames["Distributor_Inventory"],
        preferences=frames["Retailer_Preferences"],
        scenarios=frames["Call_Scenarios"],
    )


def export_sqlite(raw: RawData, db_path: Path | None = None) -> Path:
    """Mirror the workbook into SQLite so downstream systems can query it with SQL."""
    db_path = Path(db_path or config.PROCESSED_DB)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as con:
        for name, df in [("retailer_master", raw.retailers), ("product_master", raw.products),
                         ("purchase_history", raw.history), ("distributor_inventory", raw.inventory),
                         ("retailer_preferences", raw.preferences), ("call_scenarios", raw.scenarios)]:
            df.astype(object).where(df.notna(), None).to_sql(name, con, if_exists="replace", index=False)
    return db_path
