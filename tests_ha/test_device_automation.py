"""Device triggers and conditions for charge stage and faults."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
import voluptuous as vol
from homeassistant.components import automation
from homeassistant.components.device_automation import DeviceAutomationType
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    async_fire_time_changed,
    async_get_device_automations,
)

from custom_components.bougerv_mppt import device_condition, device_trigger
from custom_components.bougerv_mppt.const import DOMAIN

from .test_integration import ADDRESS
from .test_paths import _entry, _setup


@pytest.fixture
async def ids(hass: HomeAssistant) -> dict[str, str]:
    """Set up one controller; return its device ID and the two entities' IDs."""
    await _setup(hass, _entry(hass))
    ent = er.async_get(hass)
    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, ADDRESS)})
    assert device is not None
    stage = ent.async_get_entity_id("sensor", DOMAIN, f"{ADDRESS}_charge_stage")
    faults = ent.async_get_entity_id("sensor", DOMAIN, f"{ADDRESS}_faults")
    assert stage and faults
    return {
        "device": device.id,
        "stage": stage,
        "stage_uuid": ent.async_get(stage).id,  # type: ignore[union-attr]
        "faults": faults,
        "faults_uuid": ent.async_get(faults).id,  # type: ignore[union-attr]
    }


def _faults(hass: HomeAssistant, entity_id: str, *names: str) -> None:
    hass.states.async_set(
        entity_id, ", ".join(names) or "none", {"faults": list(names), "fault_code": 0}
    )


async def _automations(hass: HomeAssistant, ids: dict[str, str], *triggers: dict[str, Any]) -> None:
    """One automation per trigger; each records its alias and the trigger data."""
    await async_setup_component(
        hass,
        automation.DOMAIN,
        {
            automation.DOMAIN: [
                {
                    "alias": f"a{i}",
                    "triggers": {
                        "platform": "device",
                        "domain": DOMAIN,
                        "device_id": ids["device"],
                        **trigger,
                    },
                    "actions": {
                        "action": "test.automation",
                        "data_template": {
                            "alias": f"a{i}",
                            "faults": "{{ trigger.faults | default([]) | join(',') }}",
                        },
                    },
                }
                for i, trigger in enumerate(triggers)
            ]
        },
    )


def _fired(calls: list[ServiceCall]) -> list[tuple[str, str]]:
    out = [(c.data["alias"], c.data["faults"]) for c in calls if c.domain == "test"]
    calls.clear()
    return out


async def test_lists_triggers_and_conditions(hass: HomeAssistant, ids: dict[str, str]) -> None:
    triggers = await async_get_device_automations(hass, DeviceAutomationType.TRIGGER, ids["device"])
    # Home Assistant's own sensor triggers (battery level and so on) are listed too.
    assert any(t["domain"] == "sensor" and t["type"] == "battery_level" for t in triggers)
    ours = [t for t in triggers if t["domain"] == DOMAIN]
    assert sorted((t["type"], t["entity_id"]) for t in ours) == sorted(
        [
            ("charge_stage_changed", ids["stage_uuid"]),
            ("fault_cleared", ids["faults_uuid"]),
            ("fault_raised", ids["faults_uuid"]),
        ]
    )
    conditions = await async_get_device_automations(
        hass, DeviceAutomationType.CONDITION, ids["device"]
    )
    ours = [c for c in conditions if c["domain"] == DOMAIN]
    assert sorted((c["type"], c["entity_id"]) for c in ours) == sorted(
        [("charge_stage_is", ids["stage_uuid"]), ("fault_active", ids["faults_uuid"])]
    )


async def test_capabilities(hass: HomeAssistant) -> None:
    def fields(caps: dict[str, vol.Schema]) -> set[str]:
        return {str(key) for key in caps["extra_fields"].schema}

    cap = device_trigger.async_get_trigger_capabilities
    assert fields(await cap(hass, {"type": "charge_stage_changed"})) == {"from", "to", "for"}
    assert fields(await cap(hass, {"type": "fault_raised"})) == {"fault"}
    cond = device_condition.async_get_condition_capabilities
    assert fields(await cond(hass, {"type": "charge_stage_is"})) == {"stage", "for"}
    assert fields(await cond(hass, {"type": "fault_active"})) == {"fault"}


async def test_charge_stage_trigger(
    hass: HomeAssistant, ids: dict[str, str], service_calls: list[ServiceCall]
) -> None:
    hass.states.async_set(ids["stage"], "mppt")
    await _automations(
        hass,
        ids,
        {"type": "charge_stage_changed", "entity_id": ids["stage_uuid"], "to": "float"},
        {"type": "charge_stage_changed", "entity_id": ids["stage"]},
    )
    hass.states.async_set(ids["stage"], "boost")
    await hass.async_block_till_done()
    assert _fired(service_calls) == [("a1", "")]

    hass.states.async_set(ids["stage"], "float")
    await hass.async_block_till_done()
    assert sorted(_fired(service_calls)) == [("a0", ""), ("a1", "")]

    # Going unavailable and coming back isn't a stage change.
    hass.states.async_set(ids["stage"], STATE_UNAVAILABLE)
    hass.states.async_set(ids["stage"], "float")
    await hass.async_block_till_done()
    assert _fired(service_calls) == []


async def test_charge_stage_trigger_with_duration(
    hass: HomeAssistant, ids: dict[str, str], service_calls: list[ServiceCall]
) -> None:
    hass.states.async_set(ids["stage"], "mppt")
    await _automations(
        hass,
        ids,
        {
            "type": "charge_stage_changed",
            "entity_id": ids["stage"],
            "from": "mppt",
            "to": "float",
            "for": {"minutes": 5},
        },
    )
    hass.states.async_set(ids["stage"], "float")
    await hass.async_block_till_done()
    assert _fired(service_calls) == []
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=6))
    await hass.async_block_till_done()
    assert _fired(service_calls) == [("a0", "")]


async def test_fault_triggers(
    hass: HomeAssistant, ids: dict[str, str], service_calls: list[ServiceCall]
) -> None:
    eid = ids["faults"]
    _faults(hass, eid)
    await _automations(
        hass,
        ids,
        {"type": "fault_raised", "entity_id": ids["faults_uuid"]},
        {"type": "fault_raised", "entity_id": eid, "fault": "pv_over_voltage"},
        {"type": "fault_cleared", "entity_id": eid},
        {"type": "fault_cleared", "entity_id": eid, "fault": "load_overload"},
    )
    _faults(hass, eid, "load_overload")
    await hass.async_block_till_done()
    assert _fired(service_calls) == [("a0", "load_overload")]

    _faults(hass, eid, "load_overload", "pv_over_voltage")
    await hass.async_block_till_done()
    assert sorted(_fired(service_calls)) == [("a0", "pv_over_voltage"), ("a1", "pv_over_voltage")]

    _faults(hass, eid, "load_overload")
    await hass.async_block_till_done()
    assert _fired(service_calls) == [("a2", "pv_over_voltage")]

    # Unavailable neither clears a fault nor raises it again afterwards.
    hass.states.async_set(eid, STATE_UNAVAILABLE)
    _faults(hass, eid, "load_overload")
    await hass.async_block_till_done()
    assert _fired(service_calls) == []

    _faults(hass, eid)
    await hass.async_block_till_done()
    assert sorted(_fired(service_calls)) == [("a2", "load_overload"), ("a3", "load_overload")]


async def test_conditions(hass: HomeAssistant, ids: dict[str, str]) -> None:
    def check(**config: Any) -> bool:
        config = device_condition.CONDITION_SCHEMA(
            {"condition": "device", "domain": DOMAIN, "device_id": ids["device"], **config}
        )
        return device_condition.async_condition_from_config(hass, config)(hass, None)

    hass.states.async_set(ids["stage"], "float")
    assert check(type="charge_stage_is", entity_id=ids["stage_uuid"], stage="float")
    assert not check(type="charge_stage_is", entity_id=ids["stage"], stage="mppt")

    fault = {"type": "fault_active", "entity_id": ids["faults"]}
    _faults(hass, ids["faults"])
    assert not check(**fault)
    _faults(hass, ids["faults"], "pv_overload")
    assert check(**fault)
    assert check(**fault, fault="pv_overload")
    assert not check(**fault, fault="load_overload")
    hass.states.async_set(ids["faults"], STATE_UNAVAILABLE)
    assert not check(**fault)


async def test_condition_schema_needs_a_stage(hass: HomeAssistant) -> None:
    base = {"condition": "device", "domain": DOMAIN, "device_id": "x", "entity_id": "sensor.x"}
    with pytest.raises(vol.Invalid):
        device_condition.CONDITION_SCHEMA({**base, "type": "charge_stage_is"})
    with pytest.raises(vol.Invalid):
        device_condition.CONDITION_SCHEMA({**base, "type": "fault_active", "for": {"seconds": 5}})
