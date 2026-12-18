"""Read only the Halo site fields needed to plan a dispatch route."""

import asyncio
from typing import Any

import httpx
from bifrost import integrations

SITE_LOOKUP_LIMIT = 20
SITE_LOOKUP_CONCURRENCY = 4
SITE_LOOKUP_DEADLINE = 45
SITE_LOOKUP_ERROR = "Halo site lookup failed. Check the HaloPSA connection."


def _join_address(values: list[Any]) -> str:
    return ", ".join(
        value.strip() for value in values if isinstance(value, str) and value.strip()
    )


def _site_address(row: dict[str, Any]) -> str:
    lines = [row.get(f"delivery_address_line{number}") for number in range(1, 6)]
    if address := _join_address(lines):
        return address
    delivery = row.get("delivery_address")
    if isinstance(delivery, dict):
        keys = ("line1", "line2", "line3", "line4", "postcode")
        if address := _join_address([delivery.get(key) for key in keys]):
            return address
    region = " ".join(
        str(row.get(key) or "").strip() for key in ("state", "postcode")
    ).strip()
    return _join_address(
        [row.get("address_1"), row.get("address_2"), row.get("city"), region]
    )


def _coordinate(value: Any, bound: int) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if -bound <= number <= bound else None


async def _read_site(
    client: httpx.AsyncClient, slots: asyncio.Semaphore, site_id: int
) -> dict[str, Any] | None:
    async with slots:
        response = await client.get(f"Site/{site_id}")
        if response.status_code == 404:
            return None
        response.raise_for_status()
        row = response.json()
    if not isinstance(row, dict) or row.get("id", site_id) != site_id:
        return None
    lat = _coordinate(row.get("geocoord1"), 90)
    lon = _coordinate(row.get("geocoord2"), 180)
    if lat is None or lon is None or (lat == 0 and lon == 0):
        lat = lon = None
    return {
        "site_id": site_id,
        "name": str(row.get("name") or ""),
        "address": _site_address(row),
        "lat": lat,
        "lon": lon,
    }


async def read_site_addresses(site_ids: list[int]) -> list[dict[str, Any]]:
    """Read at most 20 explicit site IDs from this install's HaloPSA connection."""
    if len(site_ids) > SITE_LOOKUP_LIMIT:
        raise ValueError(f"Request at most {SITE_LOOKUP_LIMIT} sites per call")
    if any(
        type(site_id) is not int or not 0 < site_id <= 2_147_483_647
        for site_id in site_ids
    ):
        raise ValueError("site_ids entries must be positive Halo site id integers")

    if not site_ids:
        return []

    slots = asyncio.Semaphore(SITE_LOOKUP_CONCURRENCY)
    try:
        # Reserve time below the workflow timeout for teardown and its response.
        async with asyncio.timeout(SITE_LOOKUP_DEADLINE):
            integration = await integrations.get("HaloPSA")
            if not integration or not integration.oauth or not integration.oauth.access_token:
                raise RuntimeError(SITE_LOOKUP_ERROR)
            config = integration.config or {}
            base_url = config.get("base_url")
            if not base_url:
                raise RuntimeError(SITE_LOOKUP_ERROR)

            async with httpx.AsyncClient(
                base_url=base_url.rstrip("/") + "/",
                headers={"Authorization": f"Bearer {integration.oauth.access_token}"},
                timeout=float(config.get("timeout", 30.0)),
            ) as client:
                sites = await asyncio.gather(
                    *(_read_site(client, slots, site_id) for site_id in dict.fromkeys(site_ids)),
                    return_exceptions=True,
                )
    except (TimeoutError, httpx.HTTPError, ValueError):
        raise RuntimeError(SITE_LOOKUP_ERROR) from None

    if any(isinstance(site, BaseException) for site in sites):
        raise RuntimeError(SITE_LOOKUP_ERROR)
    return [site for site in sites if isinstance(site, dict)]
