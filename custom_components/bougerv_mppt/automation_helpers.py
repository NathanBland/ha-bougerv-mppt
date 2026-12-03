"""Shared pieces of the device triggers and conditions."""

from __future__ import annotations

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.selector import (
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .const import DOMAIN
from .core.models import CHARGE_STAGE_OPTIONS, FAULT_BITS

CONF_FAULT = "fault"
CONF_STAGE = "stage"

# Entity keys (the unique ID suffix) the automations attach to.
KEY_CHARGE_STAGE = "charge_stage"
KEY_FAULTS = "faults"

FAULT_OPTIONS = list(FAULT_BITS.values())

STAGE_SELECTOR = SelectSelector(
    SelectSelectorConfig(
        options=CHARGE_STAGE_OPTIONS,
        mode=SelectSelectorMode.DROPDOWN,
        translation_key="charge_stage",
    )
)
FAULT_SELECTOR = SelectSelector(
    SelectSelectorConfig(
        options=FAULT_OPTIONS,
        mode=SelectSelectorMode.DROPDOWN,
        translation_key="fault",
    )
)


def device_entities(hass: HomeAssistant, device_id: str, key: str) -> list[er.RegistryEntry]:
    """This integration's entities on a device whose unique ID ends with ``_<key>``."""
    registry = er.async_get(hass)
    return [
        entry
        for entry in er.async_entries_for_device(registry, device_id)
        if entry.platform == DOMAIN and entry.unique_id.endswith(f"_{key}")
    ]


def active_faults(state: State | None) -> set[str] | None:
    """Fault names in a faults-sensor state, or None while it has no reading."""
    if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        return None
    return set(state.attributes.get("faults") or ())
