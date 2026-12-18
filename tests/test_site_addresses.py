import asyncio
from pathlib import Path

import pytest
import yaml
from functions import site_addresses

from modules import dispatch_site_addresses as addresses


def test_site_addresses_reads_deduplicates_and_skips_missing_sites(monkeypatch):
    requested: list[str] = []

    async def get_site(site_id, **kwargs):
        requested.append(str(site_id))
        if site_id == "7":
            return {
                "name": "HQ",
                "address_1": "1 Main St",
                "city": "Chicago",
                "state": "IL",
                "postcode": "60601",
                "geocoord1": 41.88,
                "geocoord2": -87.63,
            }
        if site_id == "8":
            return []
        raise addresses.halopsa.SDKError("Not found", status_code=404)

    monkeypatch.setattr(addresses.halopsa, "get_site", get_site)

    result = asyncio.run(site_addresses.site_addresses(site_ids=[7, 8, 9, 7]))

    assert requested == ["7", "8", "9"]
    sites = result["sites"]
    assert len(sites) == 1
    assert sites[0] == {
        "site_id": 7,
        "name": "HQ",
        "address": "1 Main St, Chicago, IL 60601",
        "lat": 41.88,
        "lon": -87.63,
    }


def test_site_addresses_drops_out_of_range_coordinates(monkeypatch):
    async def get_site(site_id, **kwargs):
        return {
            "name": "Field",
            "address_1": "9 South St",
            "geocoord1": 1234.5,
            "geocoord2": -87.0,
        }

    monkeypatch.setattr(addresses.halopsa, "get_site", get_site)

    result = asyncio.run(site_addresses.site_addresses(site_ids=[11]))

    assert result["sites"][0]["lat"] is None
    assert result["sites"][0]["lon"] is None
    assert result["sites"][0]["address"] == "9 South St"


def test_site_addresses_rejects_invalid_and_oversized_requests():
    with pytest.raises(ValueError, match="positive Halo site id"):
        asyncio.run(site_addresses.site_addresses(site_ids=[-1]))
    with pytest.raises(ValueError, match="positive Halo site id"):
        asyncio.run(site_addresses.site_addresses(site_ids=["7"]))
    with pytest.raises(ValueError, match="at most"):
        asyncio.run(
            site_addresses.site_addresses(
                site_ids=list(range(1, addresses.SITE_LOOKUP_LIMIT + 2))
            )
        )


def test_site_addresses_manifest_row_uses_shared_dispatch_role():
    root = Path(__file__).resolve().parents[1]
    workflows = yaml.safe_load((root / ".bifrost/workflows.yaml").read_text())[
        "workflows"
    ]
    row = next(
        item for item in workflows.values() if item["function_name"] == "site_addresses"
    )
    assert row["name"] == "halo_dispatch_site_addresses"
    assert row["path"] == "functions/site_addresses.py"
    assert row["access_level"] == "role_based"
    assert row["role_names"] == ["PSA Users"]


def test_site_addresses_uses_halo_delivery_fields_when_map_pin_is_unset(monkeypatch):
    async def get_site(site_id):
        return {
            "id": 18,
            "delivery_address_line1": " 1 Main St ",
            "delivery_address_line3": "Indianapolis",
            "delivery_address_line5": "46204",
            "geocoord1": 0,
            "geocoord2": 0,
        }

    monkeypatch.setattr(addresses.halopsa, "get_site", get_site)

    result = asyncio.run(site_addresses.site_addresses(site_ids=[18]))

    assert result["sites"][0]["address"] == "1 Main St, Indianapolis, 46204"
    assert result["sites"][0]["lat"] is None
    assert result["sites"][0]["lon"] is None


def test_site_addresses_hides_vendor_error_body(monkeypatch):
    async def get_site(site_id):
        raise addresses.halopsa.SDKError("private response detail", status_code=403)

    monkeypatch.setattr(addresses.halopsa, "get_site", get_site)

    with pytest.raises(
        RuntimeError,
        match="^Halo site lookup failed[.] Check the HaloPSA connection[.]$",
    ):
        asyncio.run(site_addresses.site_addresses(site_ids=[18]))
