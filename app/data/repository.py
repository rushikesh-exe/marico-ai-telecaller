"""Read-side access to retailers, catalogue, history and distributor stock."""
import re
from dataclasses import dataclass, field
from functools import cached_property

import pandas as pd

from app import config
from app.data.loader import RawData, load_workbook

LANG_LOCALE = {
    "hindi": "hi-IN", "english": "en-IN", "tamil": "ta-IN", "gujarati": "gu-IN", "marathi": "mr-IN",
    "telugu": "te-IN", "kannada": "kn-IN", "malayalam": "ml-IN", "bengali": "bn-IN", "odia": "or-IN",
    "assamese": "as-IN", "punjabi": "pa-IN",
}


def parse_pack(pack: str) -> tuple[float, str]:
    """'500 ml' -> (500, 'ml'); '1 litre' -> (1000, 'ml'); '1 kg' -> (1000, 'g')."""
    m = re.match(r"\s*([\d.]+)\s*([a-zA-Z]+)", str(pack))
    if not m:
        return (0.0, "")
    v, u = float(m.group(1)), m.group(2).lower()
    if u in ("l", "litre", "liter", "litres", "liters", "ltr"):
        return (v * 1000, "ml")
    if u in ("kg", "kilo", "kgs"):
        return (v * 1000, "g")
    if u in ("ml",):
        return (v, "ml")
    if u in ("g", "gm", "gms", "gram", "grams"):
        return (v, "g")
    return (v, u)


@dataclass
class Product:
    sku: str
    brand: str
    name: str
    pack_size: str
    category: str
    mrp: float
    price: float
    selling_unit: str
    moq: int
    pack_amount: float = 0.0
    pack_base_unit: str = ""

    @property
    def label(self) -> str:
        return f"{self.name} {self.pack_size}"

    def to_dict(self) -> dict:
        return {"sku": self.sku, "brand": self.brand, "product_name": self.name,
                "pack_size": self.pack_size, "category": self.category, "mrp_inr": self.mrp,
                "billing_price_inr": self.price, "selling_unit": self.selling_unit, "moq_units": self.moq}


@dataclass
class Retailer:
    retailer_id: str
    name: str
    city: str
    state: str
    language: str
    outlet_type: str
    segment: str
    distributor_id: str
    contact_id: str
    est_monthly_sales: float
    calling_window: str
    preferred_brands: list[str]
    purchase_frequency_days: int
    typical_order_value: float
    cross_sell_opportunity: str
    do_not_call: bool
    extra: dict = field(default_factory=dict)

    @property
    def locale(self) -> str:
        return LANG_LOCALE.get(self.language.lower(), "hi-IN")

    def to_dict(self) -> dict:
        d = {k: v for k, v in self.__dict__.items() if k != "extra"}
        d["locale"] = self.locale
        return d


class Repository:
    def __init__(self, raw: RawData | None = None):
        self.raw = raw or load_workbook()
        self.products: dict[str, Product] = {}
        for r in self.raw.products.itertuples(index=False):
            amt, base = parse_pack(r.Pack_Size)
            self.products[r.SKU_ID] = Product(
                sku=r.SKU_ID, brand=r.Brand, name=r.Product_Name, pack_size=r.Pack_Size,
                category=r.Category, mrp=float(r.MRP_INR), price=float(r.Distributor_Billing_Price_INR),
                selling_unit=r.Selling_Unit, moq=int(getattr(r, "MOQ_Units", 1) or 1),
                pack_amount=amt, pack_base_unit=base)

        prefs = self.raw.preferences.set_index("Retailer_ID")
        self.retailers: dict[str, Retailer] = {}
        for r in self.raw.retailers.itertuples(index=False):
            p = prefs.loc[r.Retailer_ID] if r.Retailer_ID in prefs.index else None
            lang = (p["Preferred_Language"] if p is not None and pd.notna(p["Preferred_Language"])
                    else r.Preferred_Language)
            self.retailers[r.Retailer_ID] = Retailer(
                retailer_id=r.Retailer_ID, name=r.Retailer_Name, city=r.City, state=r.State,
                language=str(lang), outlet_type=r.Outlet_Type, segment=r.Retailer_Segment,
                distributor_id=r.Distributor_ID, contact_id=str(getattr(r, "Synthetic_Contact_ID", "")),
                est_monthly_sales=float(getattr(r, "Estimated_Monthly_Sales_INR", 0) or 0),
                calling_window=str(p["Preferred_Calling_Window"]) if p is not None else "10:00-19:00",
                preferred_brands=[b.strip() for b in str(p["Preferred_Brands"]).split(",")] if p is not None else [],
                purchase_frequency_days=int(p["Purchase_Frequency_Days"]) if p is not None else 15,
                typical_order_value=float(p["Typical_Order_Value_INR"]) if p is not None else 0.0,
                cross_sell_opportunity=str(p["Cross_Sell_Opportunity"]) if p is not None else "",
                do_not_call=bool(p["Do_Not_Call"]) if p is not None else False,
            )

        inv = self.raw.inventory
        self._stock = {(r.Distributor_ID, r.SKU_ID): (int(r.Available_Stock_Units), str(r.Stock_Status),
                                                      str(r.Last_Updated))
                       for r in inv.itertuples(index=False)}

    @cached_property
    def as_of(self) -> pd.Timestamp:
        """Snapshot date: Order_Date + Days_Since_Last_Order (consistent across the workbook)."""
        if config.AS_OF_DATE:
            return pd.Timestamp(config.AS_OF_DATE)
        h = self.raw.history
        d = pd.to_datetime(h["Order_Date"]) + pd.to_timedelta(h["Days_Since_Last_Order"], unit="D")
        return d.mode().iloc[0]

    def retailer(self, retailer_id: str) -> Retailer:
        rid = retailer_id.strip().upper()
        if rid not in self.retailers:
            raise KeyError(f"Unknown retailer {retailer_id}")
        return self.retailers[rid]

    def product(self, sku: str) -> Product:
        s = sku.strip().upper()
        if s not in self.products:
            raise KeyError(f"Unknown SKU {sku}")
        return self.products[s]

    def history(self, retailer_id: str) -> pd.DataFrame:
        h = self.raw.history
        return h[h["Retailer_ID"] == retailer_id.upper()].copy()

    def stock(self, distributor_id: str, sku: str) -> dict:
        units, status, updated = self._stock.get((distributor_id, sku), (0, "Not stocked", ""))
        return {"distributor_id": distributor_id, "sku": sku, "available_units": units,
                "stock_status": status if units > 0 else "Out of stock", "last_updated": updated}

    def stock_for_retailer(self, retailer_id: str, sku: str) -> dict:
        return self.stock(self.retailer(retailer_id).distributor_id, sku)
