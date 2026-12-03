"""Order report: every figure and the CSV are computed here, in code, never by the model."""

from __future__ import annotations

import csv
import io
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal


@dataclass
class Report:
    date: str
    shop_name: str
    filename: str
    csv_bytes: bytes
    summary: dict = field(default_factory=dict)


def build_report(shop: dict, date: str, orders: list[dict]) -> Report:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        ["Order", "Created at", "Customer", "Items", "Total", "Currency", "Payment", "Fulfillment", "Cancelled"]
    )
    total = Decimal("0")
    products: Counter[str] = Counter()
    cancelled = unfulfilled = 0
    currency = shop.get("currencyCode", "")
    for o in orders:
        money = o["totalPriceSet"]["shopMoney"]
        currency = money["currencyCode"]
        items = o["lineItems"]["nodes"]
        is_cancelled = bool(o.get("cancelledAt"))
        if is_cancelled:
            cancelled += 1
        else:
            total += Decimal(money["amount"])
            for li in items:
                products[li["title"]] += li["quantity"]
            if o.get("displayFulfillmentStatus") != "FULFILLED":
                unfulfilled += 1
        writer.writerow([
            o["name"],
            o["createdAt"],
            (o.get("customer") or {}).get("displayName", ""),
            "; ".join(f'{li["quantity"]} x {li["title"]}' for li in items),
            money["amount"],
            money["currencyCode"],
            o.get("displayFinancialStatus", ""),
            o.get("displayFulfillmentStatus", ""),
            "yes" if is_cancelled else "",
        ])

    summary = {
        "shop": shop.get("name"),
        "date": date,
        "timezone": shop.get("ianaTimezone"),
        "order_count": len(orders),
        "cancelled_orders": cancelled,
        "unfulfilled_orders": unfulfilled,
        "total_sales_excluding_cancelled": f"{total:.2f} {currency}",
        "average_order_value": f"{(total / (len(orders) - cancelled)):.2f} {currency}"
        if len(orders) > cancelled else None,
        "top_products": [{"title": t, "units": q} for t, q in products.most_common(5)],
    }
    return Report(
        date=date,
        shop_name=shop.get("name", ""),
        filename=f"orders-{date}.csv",
        csv_bytes=buf.getvalue().encode("utf-8"),
        summary=summary,
    )
