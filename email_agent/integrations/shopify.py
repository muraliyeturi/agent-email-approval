"""Shopify Admin GraphQL client: fetch today's orders (in the shop's own timezone)."""

from __future__ import annotations

import time
from datetime import datetime, time as dtime, timezone
from zoneinfo import ZoneInfo

import requests

ORDERS_QUERY = """
query Orders($cursor: String, $query: String!) {
  orders(first: 100, after: $cursor, query: $query, sortKey: CREATED_AT) {
    pageInfo { hasNextPage endCursor }
    nodes {
      name
      createdAt
      cancelledAt
      displayFinancialStatus
      displayFulfillmentStatus
      totalPriceSet { shopMoney { amount currencyCode } }
      customer { displayName }
      lineItems(first: 50) { nodes { title quantity } }
    }
  }
}
"""


class ShopifyClient:
    def __init__(
        self,
        shop: str,
        api_version: str,
        access_token: str = "",
        client_id: str = "",
        client_secret: str = "",
    ):
        self.shop = shop.removesuffix(".myshopify.com")
        self.base = f"https://{self.shop}.myshopify.com"
        self.api_version = api_version
        self._static_token = access_token
        self._client_id = client_id
        self._client_secret = client_secret
        self._token = ""
        self._token_expires = 0.0
        if not access_token and not (client_id and client_secret):
            raise ValueError("Set SHOPIFY_ACCESS_TOKEN, or SHOPIFY_CLIENT_ID and SHOPIFY_CLIENT_SECRET.")

    def _access_token(self) -> str:
        if self._static_token:
            return self._static_token
        # Dev Dashboard apps: exchange client credentials for a ~24h token, refresh before expiry.
        if time.time() > self._token_expires - 300:
            resp = requests.post(
                f"{self.base}/admin/oauth/access_token",
                data={
                    "grant_type": "client_credentials",
                    "client_id": self._client_id,
                    "client_secret": self._client_secret,
                },
                timeout=30,
            )
            resp.raise_for_status()
            body = resp.json()
            self._token = body["access_token"]
            self._token_expires = time.time() + int(body.get("expires_in", 86399))
        return self._token

    def graphql(self, query: str, variables: dict | None = None) -> dict:
        resp = requests.post(
            f"{self.base}/admin/api/{self.api_version}/graphql.json",
            json={"query": query, "variables": variables or {}},
            headers={"X-Shopify-Access-Token": self._access_token()},
            timeout=60,
        )
        resp.raise_for_status()
        body = resp.json()
        if body.get("errors"):
            raise RuntimeError(f"Shopify GraphQL error: {body['errors']}")
        return body["data"]

    def shop_info(self) -> dict:
        return self.graphql("{ shop { name ianaTimezone currencyCode } }")["shop"]

    def todays_orders(self) -> tuple[dict, str, list[dict]]:
        """Return (shop info, the shop-local date, every order created since local midnight)."""
        shop = self.shop_info()
        tz = ZoneInfo(shop["ianaTimezone"])
        today = datetime.now(tz).date()
        start_utc = datetime.combine(today, dtime.min, tz).astimezone(timezone.utc)
        search = f"created_at:>='{start_utc.strftime('%Y-%m-%dT%H:%M:%SZ')}'"

        orders, cursor = [], None
        while True:
            page = self.graphql(ORDERS_QUERY, {"cursor": cursor, "query": search})["orders"]
            orders.extend(page["nodes"])
            if not page["pageInfo"]["hasNextPage"]:
                break
            cursor = page["pageInfo"]["endCursor"]
        return shop, today.isoformat(), orders
