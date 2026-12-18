"""Map and routing context for Halo sites used by Dispatch Portal."""

from typing import Any

from bifrost import workflow
from modules.dispatch_site_addresses import read_site_addresses


@workflow(category="Halo Dispatch Portal")
async def site_addresses(site_ids: list[int]) -> dict[str, Any]:
    """Read HaloPSA site addresses and map pins for up to 20 requested site IDs."""
    return {"sites": await read_site_addresses(site_ids)}
