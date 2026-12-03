"""Device conditions: the current charge stage, and whether a fault is active."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.const import (
    CONF_CONDITION,
    CONF_DEVICE_ID,
    CONF_DOMAIN,
    CONF_ENTITY_ID,
    CONF_FOR,
    CONF_TYPE,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import condition
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.config_validation import DEVICE_CONDITION_BASE_SCHEMA
from homeassistant.helpers.typing import ConfigType, TemplateVarsType

from .automation_helpers import (
    CONF_FAULT,
    CONF_STAGE,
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

CONDITION_STAGE_IS = "charge_stage_is"
CONDITION_FAULT_ACTIVE = "fault_active"


def _require_stage(config: ConfigType) -> ConfigType:
    if config[CONF_TYPE] == CONDITION_STAGE_IS and CONF_STAGE not in config:
        raise vol.Invalid("A charge stage is required")
    return config


CONDITION_SCHEMA = vol.All(
    DEVICE_CONDITION_BASE_SCHEMA.extend(
        {
            vol.Required(CONF_ENTITY_ID): cv.entity_id_or_uuid,
            vol.Required(CONF_TYPE): vol.In([CONDITION_STAGE_IS, CONDITION_FAULT_ACTIVE]),
            vol.Optional(CONF_STAGE): vol.In(CHARGE_STAGE_OPTIONS),
            vol.Optional(CONF_FOR): cv.positive_time_period_dict,
            vol.Optional(CONF_FAULT): vol.In(FAULT_OPTIONS),
        }
    ),
    cv.key_dependency(CONF_FOR, CONF_STAGE),
    _require_stage,
)


async def async_get_conditions(hass: HomeAssistant, device_id: str) -> list[dict[str, str]]:
    """List the conditions for a controller."""
    base = {CONF_CONDITION: "device", CONF_DEVICE_ID: device_id, CONF_DOMAIN: DOMAIN}
    return [
        {**base, CONF_ENTITY_ID: entry.id, CONF_TYPE: kind}
        for key, kind in (
            (KEY_CHARGE_STAGE, CONDITION_STAGE_IS),
            (KEY_FAULTS, CONDITION_FAULT_ACTIVE),
        )
        for entry in device_entities(hass, device_id, key)
    ]


async def async_get_condition_capabilities(
    hass: HomeAssistant, config: ConfigType
) -> dict[str, vol.Schema]:
    """The extra fields each condition type offers in the editor."""
    if config[CONF_TYPE] == CONDITION_STAGE_IS:
        fields: dict[Any, Any] = {
            vol.Required(CONF_STAGE): STAGE_SELECTOR,
            vol.Optional(CONF_FOR): cv.positive_time_period_dict,
        }
    else:
        fields = {vol.Optional(CONF_FAULT): FAULT_SELECTOR}
    return {"extra_fields": vol.Schema(fields)}


@callback
def async_condition_from_config(
    hass: HomeAssistant, config: ConfigType
) -> condition.ConditionCheckerType:
    """Build the checker for a condition."""
    entity_id = er.async_validate_entity_id(er.async_get(hass), config[CONF_ENTITY_ID])

    if config[CONF_TYPE] == CONDITION_STAGE_IS:

        @callback
        def stage_is(hass: HomeAssistant, variables: TemplateVarsType = None) -> bool:
            return condition.state(hass, entity_id, config[CONF_STAGE], config.get(CONF_FOR))

        return stage_is

    wanted: str | None = config.get(CONF_FAULT)

    @callback
    def fault_active(hass: HomeAssistant, variables: TemplateVarsType = None) -> bool:
        faults = active_faults(hass.states.get(entity_id))
        if not faults:
            return False
        return wanted is None or wanted in faults

    return fault_active
