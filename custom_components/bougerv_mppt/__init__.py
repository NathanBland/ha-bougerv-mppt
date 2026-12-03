"""BougeRV / ChargePro MPPT solar charge controller over Bluetooth LE (read-only).

Home Assistant imports stay inside the functions so ``core`` (and the CLI) can be used
without Home Assistant installed.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.typing import ConfigType

    from .coordinator import BougeRVConfigEntry

DOMAIN = "bougerv_mppt"
PLATFORMS = ["sensor", "binary_sensor"]


try:
    from homeassistant.helpers import config_validation as cv
except ImportError:  # pragma: no cover - core/CLI used without Home Assistant installed
    cv = None  # type: ignore[assignment]

# Top-level assignment so hassfest sees it; None when Home Assistant isn't installed.
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN) if cv is not None else None


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    from .services import async_register_services

    async_register_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: BougeRVConfigEntry) -> bool:
    from .coordinator import BougeRVCoordinator, BougeRVRuntimeData

    coordinator = BougeRVCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = BougeRVRuntimeData(coordinator=coordinator)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_remove_entry(hass: HomeAssistant, entry: BougeRVConfigEntry) -> None:
    """Drop any repair issues left behind by a removed controller."""
    from homeassistant.helpers import issue_registry as ir

    from .const import ISSUE_PASSIVE_ONLY, ISSUE_UNSUPPORTED_LAYOUT

    for key in (ISSUE_PASSIVE_ONLY, ISSUE_UNSUPPORTED_LAYOUT):
        ir.async_delete_issue(hass, DOMAIN, f"{key}_{entry.entry_id}")


async def async_unload_entry(hass: HomeAssistant, entry: BougeRVConfigEntry) -> bool:
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.coordinator.async_shutdown()
    return unload_ok
