"""Device triggers: charge stage changes and faults being raised or cleared.

Numeric sensors and the binary sensors already get Home Assistant's built-in device
triggers. These cover what those can't: an enum stage, and individual fault bits.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components.device_automation import DEVICE_TRIGGER_BASE_SCHEMA
from homeassistant.components.homeassistant.triggers.state import (
    CONF_FROM,
    CONF_TO,
)
from homeassistant.components.homeassistant.triggers.state import (
    async_attach_trigger as async_attach_state_trigger,
)
from homeassistant.components.homeassistant.triggers.state import (
    async_validate_trigger_config as async_validate_state_trigger_config,
)
from homeassistant.const import (
    CONF_DEVICE_ID,
    CONF_DOMAIN,
    CONF_ENTITY_ID,
    CONF_FOR,
    CONF_PLATFORM,
    CONF_TYPE,
)
from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    EventStateChangedData,
    HassJob,
    HomeAssistant,
    callback,
)
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.trigger import TriggerActionType, TriggerInfo
from homeassistant.helpers.typing import ConfigType

from .automation_helpers import (
    CONF_FAULT,
    FAULT_OPTIONS,
    FAULT_SELECTOR,
    KEY_CHARGE_STAGE,
    KEY_FAULTS,
    STAGE_SELECTOR,
    active_faults,
    device_entities,
)
from .const import DOMAIN
from .core.models import CHARGE_STAGE_OPTIONS

TRIGGER_STAGE_CHANGED = "charge_stage_changed"
TRIGGER_FAULT_RAISED = "fault_raised"
TRIGGER_FAULT_CLEARED = "fault_cleared"

TRIGGER_SCHEMA = DEVICE_TRIGGER_BASE_SCHEMA.extend(
    {
        vol.Required(CONF_ENTITY_ID): cv.entity_id_or_uuid,
        vol.Required(CONF_TYPE): vol.In(
            [TRIGGER_STAGE_CHANGED, TRIGGER_FAULT_RAISED, TRIGGER_FAULT_CLEARED]
        ),
        vol.Optional(CONF_FROM): vol.In(CHARGE_STAGE_OPTIONS),
        vol.Optional(CONF_TO): vol.In(CHARGE_STAGE_OPTIONS),
        vol.Optional(CONF_FOR): cv.positive_time_period_dict,
        vol.Optional(CONF_FAULT): vol.In(FAULT_OPTIONS),
    }
)


async def async_get_triggers(hass: HomeAssistant, device_id: str) -> list[dict[str, str]]:
    """List the triggers for a controller."""
    base = {CONF_PLATFORM: "device", CONF_DEVICE_ID: device_id, CONF_DOMAIN: DOMAIN}
    triggers = [
        {**base, CONF_ENTITY_ID: entry.id, CONF_TYPE: TRIGGER_STAGE_CHANGED}
        for entry in device_entities(hass, device_id, KEY_CHARGE_STAGE)
    ]
    for entry in device_entities(hass, device_id, KEY_FAULTS):
        triggers += [
            {**base, CONF_ENTITY_ID: entry.id, CONF_TYPE: kind}
            for kind in (TRIGGER_FAULT_RAISED, TRIGGER_FAULT_CLEARED)
        ]
    return triggers


async def async_get_trigger_capabilities(
    hass: HomeAssistant, config: ConfigType
) -> dict[str, vol.Schema]:
    """The extra fields each trigger type offers in the editor."""
    if config[CONF_TYPE] == TRIGGER_STAGE_CHANGED:
        fields: dict[Any, Any] = {
            vol.Optional(CONF_FROM): STAGE_SELECTOR,
            vol.Optional(CONF_TO): STAGE_SELECTOR,
            vol.Optional(CONF_FOR): cv.positive_time_period_dict,
        }
    else:
        fields = {vol.Optional(CONF_FAULT): FAULT_SELECTOR}
    return {"extra_fields": vol.Schema(fields)}


async def async_attach_trigger(
    hass: HomeAssistant,
    config: ConfigType,
    action: TriggerActionType,
    trigger_info: TriggerInfo,
) -> CALLBACK_TYPE:
    """Attach a trigger."""
    if config[CONF_TYPE] == TRIGGER_STAGE_CHANGED:
        state_config: dict[str, Any] = {
            CONF_PLATFORM: "state",
            CONF_ENTITY_ID: config[CONF_ENTITY_ID],
            # Without a target stage, still fire only on real stage changes, not on the
            # sensor going unavailable and back.
            CONF_TO: config.get(CONF_TO, CHARGE_STAGE_OPTIONS),
            CONF_FROM: config.get(CONF_FROM, CHARGE_STAGE_OPTIONS),
        }
        if CONF_FOR in config:
            state_config[CONF_FOR] = config[CONF_FOR]
        state_config = await async_validate_state_trigger_config(hass, state_config)
        return await async_attach_state_trigger(
            hass, state_config, action, trigger_info, platform_type="device"
        )
    return _attach_fault_trigger(hass, config, action, trigger_info)


def _attach_fault_trigger(
    hass: HomeAssistant,
    config: ConfigType,
    action: TriggerActionType,
    trigger_info: TriggerInfo,
) -> CALLBACK_TYPE:
    entity_id = er.async_validate_entity_id(er.async_get(hass), config[CONF_ENTITY_ID])
    raised = config[CONF_TYPE] == TRIGGER_FAULT_RAISED
    wanted: str | None = config.get(CONF_FAULT)
    job = HassJob(action, f"bougerv_mppt device trigger {trigger_info}")

    @callback
    def _changed(event: Event[EventStateChangedData]) -> None:
        before = active_faults(event.data["old_state"])
        after = active_faults(event.data["new_state"])
        # A reading after unavailable isn't a new fault, and going unavailable doesn't
        # clear one.
        if before is None or after is None:
            return
        changed = after - before if raised else before - after
        if wanted is not None:
            changed &= {wanted}
        if not changed:
            return
        hass.async_run_hass_job(
            job,
            {
                "trigger": {
                    **trigger_info["trigger_data"],
                    CONF_PLATFORM: "device",
                    CONF_DOMAIN: DOMAIN,
                    CONF_DEVICE_ID: config[CONF_DEVICE_ID],
                    CONF_TYPE: config[CONF_TYPE],
                    CONF_ENTITY_ID: entity_id,
                    "faults": sorted(changed),
                    "from_state": event.data["old_state"],
                    "to_state": event.data["new_state"],
                    "description": f"{config[CONF_TYPE]} on {entity_id}",
                }
            },
            event.context,
        )

    return async_track_state_change_event(hass, entity_id, _changed)
