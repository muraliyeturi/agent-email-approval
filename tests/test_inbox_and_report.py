import os
from unittest.mock import MagicMock

from email_agent.inbox import classify, find_candidates
from email_agent.reports import build_report

from .conftest import make_email


def test_config_keeps_secrets_out_of_environ(cfg):
    assert "SHOPIFY_CLIENT_SECRET" not in os.environ
    assert "topsecret" not in repr(cfg)


def test_classify(cfg):
    assert classify(cfg, "Order Report please", True) == "order_report"
    assert classify(cfg, "Order report approval", True) == "order_report"
    assert classify(cfg, "Approval needed", True) == "approval"
    assert classify(cfg, "order report", False) is None


def test_find_candidates_filters(cfg):
    gmail = MagicMock(processed_label_id="L", my_address="me@x.com")
    gmail.search.return_value = [
        make_email("a", "Approval", "", "boss@x.com"),
        make_email("b", "Approval", "", "eve@evil.com"),       # not allowed
        make_email("c", "Approval", "", "me@x.com"),           # own mail
        make_email("d", "Hello", "", "boss@x.com"),            # subject mismatch
        make_email("e", "Order report", "", "ann@corp.com"),   # domain allowed
        make_email("f", "Approval", "", "boss@x.com"),         # over MAX_EMAILS_PER_POLL=2
    ]
    got = find_candidates(cfg, gmail, True, skip_ids=set())
    assert list(got) == ["a", "e"] and got["e"]["kind"] == "order_report"


def test_report_figures():
    orders = [
        {"name": "#1", "createdAt": "t", "cancelledAt": None, "displayFinancialStatus": "PAID",
         "displayFulfillmentStatus": "UNFULFILLED", "customer": {"displayName": "A"},
         "totalPriceSet": {"shopMoney": {"amount": "40.00", "currencyCode": "USD"}},
         "lineItems": {"nodes": [{"title": "Mug", "quantity": 2}]}},
        {"name": "#2", "createdAt": "t", "cancelledAt": "t", "displayFinancialStatus": "REFUNDED",
         "displayFulfillmentStatus": "UNFULFILLED", "customer": None,
         "totalPriceSet": {"shopMoney": {"amount": "10.00", "currencyCode": "USD"}},
         "lineItems": {"nodes": [{"title": "Cap", "quantity": 1}]}},
    ]
    s = build_report({"name": "S", "currencyCode": "USD"}, "2026-12-03", orders).summary
    assert s["order_count"] == 2 and s["cancelled_orders"] == 1 and s["unfulfilled_orders"] == 1
    assert s["total_sales_excluding_cancelled"] == "40.00 USD"
    assert s["top_products"] == [{"title": "Mug", "units": 2}]
