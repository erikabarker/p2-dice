"""Read public package prices from the catalog product pages on request."""

import json
import math
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from html.parser import HTMLParser
from http.client import HTTPException
from importlib.resources import files
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


class _ProductPage(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.meta: dict[str, str] = {}
        self.product_data = ""
        self._in_data = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "meta":
            self.meta[values.get("property") or ""] = values.get("content") or ""
        if tag == "script":
            self._in_data = values.get("id") == "__NEXT_DATA__"

    def handle_endtag(self, tag: str) -> None:
        if tag == "script":
            self._in_data = False

    def handle_data(self, data: str) -> None:
        if self._in_data:
            self.product_data += data


def package_price(html: str, url: str) -> float:
    page = _ProductPage()
    page.feed(html)
    target = urlsplit(url)
    canonical = urlsplit(page.meta.get("og:url", ""))
    if canonical.hostname != target.hostname:
        raise ValueError("Different product page")
    if target.hostname == "www.walmart.com":
        item = target.path.rsplit("/", 1)[-1]
        if canonical.path.rsplit("/", 1)[-1] != item:
            raise ValueError("Different item")
        product = json.loads(page.product_data)["props"]["pageProps"]["initialData"]["data"][
            "product"
        ]
        if str(product.get("usItemId")) != item:
            raise ValueError("Different pack")
        quote = product["priceInfo"]["currentPrice"]
        currency, amount = quote["currencyUnit"], quote["price"]
    else:
        if canonical.path.rstrip("/") != target.path.rstrip("/"):
            raise ValueError("Different listing")
        currency, amount = page.meta["product:price:currency"], page.meta["product:price:amount"]
    usd = float(amount)
    if currency != "USD" or not math.isfinite(usd) or usd <= 0:
        raise ValueError("No USD package price")
    return usd


def _lookup(offer: dict) -> tuple[str, float | None]:
    url = offer["url"]
    try:
        request = Request(url, headers={"User-Agent": "XC70-Workbench/0.1 price check"})
        with urlopen(request, timeout=8) as response:  # URLs come only from the bundled catalog.
            if urlsplit(response.geturl()).hostname != urlsplit(url).hostname:
                raise ValueError("Retailer changed")
            raw = response.read(6_000_001)
        if len(raw) > 6_000_000:
            raise ValueError("Listing too large")
        return url, package_price(raw.decode("utf-8", "replace"), url)
    except (OSError, HTTPException, ValueError, KeyError, TypeError):
        return url, None


def parts_catalog() -> list[dict]:
    return json.loads(files("p2_dice").joinpath("parts.json").read_text())


def case_prices(archive: Path, scratch: Path, refresh_code: str | None) -> list[dict]:
    rows = parts_catalog()
    path = archive / "retailer-prices.json"
    saved = json.loads(path.read_bytes()) if path.exists() else {}
    if refresh_code is not None:
        row = next((row for row in rows if row["code"] == refresh_code), None)
        if row is None:
            raise ValueError("Unknown part")
        with ThreadPoolExecutor(max_workers=4) as pool:
            for offer, (url, amount) in zip(
                row["offers"], pool.map(_lookup, row["offers"]), strict=True
            ):
                if amount is None:
                    print(
                        f"{offer['retailer']}: current price unavailable; showing previous listing.",
                        file=sys.stderr,
                    )
                    continue
                saved[url] = {
                    "usd": amount,
                    "checked": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
                }
                print(f"{offer['retailer']}: verified USD {amount:.2f} per package.")
        staged = scratch / "prices.json"
        staged.write_text(json.dumps(saved))
        staged.chmod(0o600)
        staged.replace(path)
    for row in rows:
        for offer in row["offers"]:
            cached = saved.get(offer["url"])
            if cached:
                offer.update(usd=cached["usd"], checked=cached["checked"])
    return rows
