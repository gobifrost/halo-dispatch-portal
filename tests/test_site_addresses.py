import asyncio
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import yaml
from functions import site_addresses

from modules import dispatch_site_addresses as addresses


@pytest.fixture
def halo_transport(monkeypatch):
    async def integration(name):
        assert name == "HaloPSA"
        return SimpleNamespace(
            config={"base_url": "https://halo.example/api"},
            oauth=SimpleNamespace(access_token="synthetic-test-token"),
        )

    monkeypatch.setattr(addresses.integrations, "get", integration)
    client = httpx.AsyncClient

    def install(handler):
        def connect(**kwargs):
            return client(transport=httpx.MockTransport(handler), **kwargs)

        monkeypatch.setattr(addresses.httpx, "AsyncClient", connect)

    return install


def test_site_addresses_reads_deduplicates_and_skips_missing_sites(halo_transport):
    requested: list[str] = []

    async def get_site(request):
        assert request.url.host == "halo.example"
        assert request.headers["Authorization"] == "Bearer synthetic-test-token"
        site_id = request.url.path.removeprefix("/api/Site/")
        requested.append(site_id)
        if site_id == "7":
            return httpx.Response(200, json={
                "name": "HQ",
                "address_1": "1 Main St",
                "city": "Chicago",
                "state": "IL",
                "postcode": "60601",
                "geocoord1": 41.88,
                "geocoord2": -87.63,
            })
        if site_id == "8":
            return httpx.Response(200, json=[])
        return httpx.Response(404)

    halo_transport(get_site)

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


def test_site_addresses_drops_out_of_range_coordinates(halo_transport):
    async def get_site(request):
        return httpx.Response(200, json={
            "name": "Field",
            "address_1": "9 South St",
            "geocoord1": 1234.5,
            "geocoord2": -87.0,
        })

    halo_transport(get_site)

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
    assert row["requested_permissions"] == {
        "mode": "restricted",
        "grants": [{"permission": "integrations.read"}, {"permission": "secrets.read"}],
    }
    assert addresses.SITE_LOOKUP_DEADLINE < row["timeout_seconds"]


def test_site_addresses_uses_halo_delivery_fields_when_map_pin_is_unset(halo_transport):
    async def get_site(request):
        return httpx.Response(200, json={
            "id": 18,
            "delivery_address_line1": " 1 Main St ",
            "delivery_address_line3": "Indianapolis",
            "delivery_address_line5": "46204",
            "geocoord1": 0,
            "geocoord2": 0,
        })

    halo_transport(get_site)

    result = asyncio.run(site_addresses.site_addresses(site_ids=[18]))

    assert result["sites"][0]["address"] == "1 Main St, Indianapolis, 46204"
    assert result["sites"][0]["lat"] is None
    assert result["sites"][0]["lon"] is None


def test_site_addresses_hides_vendor_error_body(halo_transport):
    async def get_site(request):
        return httpx.Response(403, text="private response detail")

    halo_transport(get_site)

    with pytest.raises(
        RuntimeError,
        match="^Halo site lookup failed[.] Check the HaloPSA connection[.]$",
    ):
        asyncio.run(site_addresses.site_addresses(site_ids=[18]))


def test_site_addresses_bounds_concurrency_at_the_batch_limit(halo_transport):
    active = peak = 0

    async def get_site(request):
        nonlocal active, peak
        active += 1
        peak = max(active, peak)
        await asyncio.sleep(0)
        active -= 1
        return httpx.Response(200, json={"id": int(request.url.path.rsplit("/", 1)[1])})

    halo_transport(get_site)
    ids = list(range(1, 21))
    sites = asyncio.run(addresses.read_site_addresses(ids))
    assert [site["site_id"] for site in sites] == ids
    assert peak == 4


def test_site_address_deadline_cancels_active_and_queued_requests(halo_transport, monkeypatch):
    started = cancelled = 0

    async def get_site(request):
        nonlocal started, cancelled
        started += 1
        try:
            await asyncio.Event().wait()
        finally:
            cancelled += 1

    halo_transport(get_site)
    monkeypatch.setattr(addresses, "SITE_LOOKUP_DEADLINE", 0.1)
    with pytest.raises(RuntimeError, match="Halo site lookup failed"):
        asyncio.run(addresses.read_site_addresses(list(range(1, 21))))

    assert started == cancelled == 4


def test_site_lookup_without_oauth_token_fails_before_http(monkeypatch):
    async def integration(name):
        return SimpleNamespace(
            config={"base_url": "https://halo.example/api"},
            oauth=SimpleNamespace(access_token=None),
        )

    def unexpected_client(**kwargs):
        pytest.fail("An unavailable OAuth token must prevent HTTP access")

    monkeypatch.setattr(addresses.integrations, "get", integration)
    monkeypatch.setattr(addresses.httpx, "AsyncClient", unexpected_client)
    with pytest.raises(RuntimeError, match="Halo site lookup failed"):
        asyncio.run(addresses.read_site_addresses([1]))
