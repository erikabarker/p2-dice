import json
from pathlib import Path

import pytest

from p2_dice import prices


def test_refresh_retains_prior_offer_when_a_retailer_is_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = tmp_path / "archive"
    archive.mkdir()
    initial = prices.case_prices(archive, tmp_path, None)
    old = next(p for p in initial if p["code"] == "engine-air")["offers"]
    monkeypatch.setattr(
        prices,
        "_lookup",
        lambda offer: (offer["url"], 17.25 if offer["retailer"] == "FCP Euro" else None),
    )
    updated = prices.case_prices(archive, tmp_path, "engine-air")
    result = next(p for p in updated if p["code"] == "engine-air")["offers"]
    assert result[0]["usd"] == 17.25
    assert result[0]["checked"] != old[0]["checked"]
    assert result[1] == old[1]
    assert updated == prices.case_prices(archive, tmp_path, None)


def test_marketplace_price_must_belong_to_requested_pack() -> None:
    url = "https://www.walmart.com/ip/123"
    product = {
        "usItemId": "123",
        "priceInfo": {"currentPrice": {"price": 9.5, "currencyUnit": "USD"}},
    }
    data = {"props": {"pageProps": {"initialData": {"data": {"product": product}}}}}
    html = f'<meta property="og:url" content="{url}"><script id="__NEXT_DATA__">{json.dumps(data)}</script>'
    assert prices.package_price(html, url) == 9.5
    with pytest.raises(ValueError, match="Different item"):
        prices.package_price(html, url + "4")


def test_retailer_currency_and_canonical_url_must_match() -> None:
    url = "https://store.example/filter"
    html = f'<meta property="og:url" content="{url}"><meta property="product:price:amount" content="15.00"><meta property="product:price:currency" content="USD">'
    assert prices.package_price(html, url) == 15
    with pytest.raises(ValueError, match="No USD"):
        prices.package_price(html.replace("USD", "CAD"), url)
    with pytest.raises(ValueError, match="Different listing"):
        prices.package_price(html, url + "/similar")
