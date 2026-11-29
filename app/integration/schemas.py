"""Structured records handed to the distributor's order management system (OMS)."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class OrderLine(BaseModel):
    sku: str
    product_name: str
    brand: str
    pack_size: str
    qty_units: int = Field(gt=0)
    selling_unit: str
    unit_billing_price_inr: float
    line_value_inr: float
    mrp_inr: float
    source: Literal["retailer_request", "recommendation", "cross_sell", "upsell", "substitute"]
    recommended_units: int | None = None


class OrderRecord(BaseModel):
    order_id: str
    call_id: str
    channel: str = "ai_telecall"
    retailer_id: str
    retailer_name: str
    distributor_id: str
    created_at: datetime
    language: str
    lines: list[OrderLine]
    total_units: int
    order_value_inr: float
    currency: str = "INR"
    price_basis: str = "Distributor_Billing_Price_INR"
    confirmation_status: Literal["CONFIRMED", "PENDING", "CANCELLED"]
    confirmation_utterance: str
    readback_text: str
    cross_sell_lines: int = 0
    stock_validated_at: str = ""


class CallOutcome(BaseModel):
    call_id: str
    retailer_id: str
    retailer_name: str
    outcome: str
    started_at: datetime
    ended_at: datetime | None = None
    summary: str = ""
    languages_used: list[str] = []
    order_id: str | None = None
    order_value_inr: float = 0.0
    callback: dict | None = None
    complaints: list[dict] = []
    escalation: dict | None = None
    do_not_call_requested: bool = False
    market_insights: list[dict] = []
    offers: list[dict] = []
    transcript: list[dict] = []
