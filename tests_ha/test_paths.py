"""Error, repair, reconfigure, action and diagnostics paths inside Home Assistant."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from bleak import BleakError
from homeassistant.config_entries import SOURCE_BLUETOOTH, SOURCE_USER, ConfigEntryState
from homeassistant.const import CONF_ADDRESS, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.bougerv_mppt.const import CONF_FORCE_SINGLE_LAYOUT, DOMAIN
from custom_components.bougerv_mppt.coordinator import async_open_client
from custom_components.bougerv_mppt.core.models import UnsupportedDevice
from custom_components.bougerv_mppt.diagnostics import async_get_config_entry_diagnostics

from .test_integration import ADDRESS, BLE_DEVICE, SERVICE_INFO, _fake_open

FLOW = "custom_components.bougerv_mppt.config_flow"
COORD = "custom_components.bougerv_mppt.coordinator"
PREFIX = "mppt_40a_ee_ff"


@pytest.fixture
def ble_present() -> Iterator[None]:
    with (
        patch(f"{FLOW}.bluetooth.async_ble_device_from_address", return_value=BLE_DEVICE),
        patch(f"{FLOW}.bluetooth.async_discovered_service_info", return_value=[SERVICE_INFO]),
        patch("custom_components.bougerv_mppt.async_setup_entry", return_value=True),
    ):
        yield


def _entry(hass: HomeAssistant, **data: Any) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=ADDRESS,
        data={CONF_ADDRESS: ADDRESS, **data},
        title="MPPT-40A (EE:FF)",
    )
    entry.add_to_hass(hass)
    return entry


async def _setup(hass: HomeAssistant, entry: MockConfigEntry, opener: Any = None) -> None:
    with (
        patch(f"{COORD}.bluetooth.async_ble_device_from_address", return_value=BLE_DEVICE),
        patch(f"{COORD}.async_open_client", opener or _fake_open()),
        patch("homeassistant.setup.async_process_deps_reqs", AsyncMock()),
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()


# --- config flow -------------------------------------------------------------------


async def test_bluetooth_confirm_shows_connection_errors(
    hass: HomeAssistant, ble_present: None
) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_BLUETOOTH}, data=SERVICE_INFO
    )
    with patch(f"{FLOW}.async_open_client", _fake_open(BleakError("busy"))):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_bluetooth_discovery_of_configured_device_aborts(
    hass: HomeAssistant, ble_present: None
) -> None:
    _entry(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_BLUETOOTH}, data=SERVICE_INFO
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_manual_entry_of_configured_device_aborts(
    hass: HomeAssistant, ble_present: None
) -> None:
    _entry(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    # The configured controller isn't listed, so the flow goes straight to the address form.
    assert result["step_id"] == "manual"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ADDRESS: ADDRESS}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


@pytest.mark.parametrize(
    ("ble_device", "error", "key"),
    [
        (None, None, "device_not_found"),
        (BLE_DEVICE, RuntimeError("bug"), "unknown"),
        (BLE_DEVICE, TimeoutError(), "not_chargepro"),
    ],
)
async def test_manual_errors(
    hass: HomeAssistant, ble_present: None, ble_device: Any, error: Exception | None, key: str
) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ADDRESS: "manual"}
    )
    with (
        patch(f"{FLOW}.bluetooth.async_ble_device_from_address", return_value=ble_device),
        patch(f"{FLOW}.async_open_client", _fake_open(error)),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_ADDRESS: ADDRESS}
        )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": key}


async def test_bluetooth_status_never_breaks_the_form(
    hass: HomeAssistant, ble_present: None
) -> None:
    with patch(f"{FLOW}.bluetooth.async_scanner_count", side_effect=RuntimeError("no bt")):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_ADDRESS: "manual"}
        )
    assert set(result["description_placeholders"].values()) == {"?"}


async def test_reconfigure_sets_the_layout_override(hass: HomeAssistant) -> None:
    entry = _entry(hass)
    calls: list[bool] = []
    with (
        patch(f"{FLOW}.bluetooth.async_ble_device_from_address", return_value=BLE_DEVICE),
        patch("custom_components.bougerv_mppt.async_setup_entry", return_value=True),
    ):
        result = await entry.start_reconfigure_flow(hass)
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "reconfigure"
        with patch(f"{FLOW}.async_open_client", _fake_open(UnsupportedDevice("dual"))):
            result = await hass.config_entries.flow.async_configure(
                result["flow_id"], {CONF_FORCE_SINGLE_LAYOUT: False}
            )
        assert result["errors"] == {"base": "unsupported_model"}
        with patch(f"{FLOW}.async_open_client", _fake_open(calls=calls)):
            result = await hass.config_entries.flow.async_configure(
                result["flow_id"], {CONF_FORCE_SINGLE_LAYOUT: True}
            )
    assert calls == [True]
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data == {CONF_ADDRESS: ADDRESS, CONF_FORCE_SINGLE_LAYOUT: True}


# --- connection helper ---------------------------------------------------------------


async def test_open_client_connects_and_starts(hass: HomeAssistant) -> None:
    bleak_client = MagicMock(disconnect=AsyncMock())
    client = MagicMock(start=AsyncMock())
    with (
        patch(f"{COORD}.establish_connection", AsyncMock(return_value=bleak_client)) as connect,
        patch(f"{COORD}.ChargeProClient", return_value=client),
        patch(f"{COORD}.bluetooth.async_ble_device_from_address", return_value=None),
    ):
        result = await async_open_client(hass, BLE_DEVICE, ADDRESS, force_single_layout=True)
        # The retry callback falls back to the original device when nothing newer is known.
        assert connect.call_args.kwargs["ble_device_callback"]() is BLE_DEVICE
    assert result == (bleak_client, client)
    client.start.assert_awaited_once_with(force_single_layout=True)


async def test_open_client_disconnects_when_start_fails(hass: HomeAssistant) -> None:
    bleak_client = MagicMock(disconnect=AsyncMock())
    client = MagicMock(start=AsyncMock(side_effect=TimeoutError()))
    with (
        patch(f"{COORD}.establish_connection", AsyncMock(return_value=bleak_client)),
        patch(f"{COORD}.ChargeProClient", return_value=client),
        pytest.raises(TimeoutError),
    ):
        await async_open_client(hass, BLE_DEVICE, ADDRESS)
    bleak_client.disconnect.assert_awaited_once()


# --- coordinator: unavailable, reconnect, repairs ------------------------------------


async def test_read_errors_make_entities_unavailable_then_recover(hass: HomeAssistant) -> None:
    entry = _entry(hass)
    opener = _fake_open()
    await _setup(hass, entry, opener)
    coordinator = entry.runtime_data.coordinator
    sensor = f"sensor.{PREFIX}_battery_voltage"
    assert hass.states.get(sensor).state == "13.2"

    # The poll fails: the connection is dropped (even if disconnect itself fails).
    coordinator._client.poll.side_effect = BleakError("lost")
    coordinator._bleak_client.disconnect.side_effect = BleakError("already gone")
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=11))
    await hass.async_block_till_done()
    assert hass.states.get(sensor).state == STATE_UNAVAILABLE
    assert coordinator.last_error == "BleakError: lost"
    assert coordinator._client is None

    # Next poll reconnects.
    with (
        patch(f"{COORD}.bluetooth.async_ble_device_from_address", return_value=BLE_DEVICE),
        patch(f"{COORD}.async_open_client", _fake_open()),
    ):
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=22))
        await hass.async_block_till_done()
    assert hass.states.get(sensor).state == "13.2"
    assert coordinator.connects == 2


async def test_passive_only_raises_and_clears_a_repair(hass: HomeAssistant) -> None:
    entry = _entry(hass)
    issue_id = f"passive_only_{entry.entry_id}"
    with (
        patch(
            f"{COORD}.bluetooth.async_ble_device_from_address",
            side_effect=lambda _h, _a, connectable: None if connectable else BLE_DEVICE,
        ),
        patch("homeassistant.setup.async_process_deps_reqs", AsyncMock()),
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY
    issue = ir.async_get(hass).async_get_issue(DOMAIN, issue_id)
    assert issue is not None
    assert issue.translation_key == "passive_only"

    with (
        patch(f"{COORD}.bluetooth.async_ble_device_from_address", return_value=BLE_DEVICE),
        patch(f"{COORD}.async_open_client", _fake_open()),
    ):
        await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is None


async def test_unsupported_layout_repair_is_removed_with_the_entry(hass: HomeAssistant) -> None:
    entry = _entry(hass)
    await _setup(hass, entry, _fake_open(UnsupportedDevice("dual")))
    assert entry.state is ConfigEntryState.SETUP_ERROR
    issue_id = f"unsupported_layout_{entry.entry_id}"
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is not None
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is None


# --- read_registers action ---------------------------------------------------------


async def test_action_errors(hass: HomeAssistant) -> None:
    entry = _entry(hass)
    await _setup(hass, entry)
    other = MockConfigEntry(domain="other")
    other.add_to_hass(hass)

    async def call(entry_id: str) -> Any:
        return await hass.services.async_call(
            DOMAIN,
            "read_registers",
            {"config_entry_id": entry_id, "address": 0x0101},
            blocking=True,
            return_response=True,
        )

    with pytest.raises(ServiceValidationError) as err:
        await call(other.entry_id)
    assert err.value.translation_key == "entry_not_found"

    coordinator = entry.runtime_data.coordinator
    coordinator._client.read_registers.side_effect = TimeoutError()
    with pytest.raises(HomeAssistantError) as err:
        await call(entry.entry_id)
    assert err.value.translation_key == "read_failed"
    assert coordinator._client is None  # dropped so the next call reconnects

    await hass.config_entries.async_unload(entry.entry_id)
    with pytest.raises(ServiceValidationError) as err:
        await call(entry.entry_id)
    assert err.value.translation_key == "entry_not_loaded"


# --- diagnostics -------------------------------------------------------------------


async def test_diagnostics_redact_the_address_and_record_read_errors(hass: HomeAssistant) -> None:
    entry = _entry(hass)
    await _setup(hass, entry)
    coordinator = entry.runtime_data.coordinator
    coordinator._client.read_registers.side_effect = TimeoutError()
    with patch(
        "custom_components.bougerv_mppt.diagnostics.bluetooth.async_last_service_info",
        side_effect=lambda _h, _a, connectable: None if connectable else SERVICE_INFO,
    ):
        diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["address"] == "**REDACTED**"
    assert diag["advertisement"]["source"] == "**REDACTED**"
    assert diag["advertisement"]["service_uuids"] == list(SERVICE_INFO.service_uuids)
    assert ADDRESS not in str(diag)
    assert all("error" in block for block in diag["fresh_reads"].values())


async def test_diagnostics_without_an_advertisement(hass: HomeAssistant) -> None:
    entry = _entry(hass)
    await _setup(hass, entry)
    with patch(
        "custom_components.bougerv_mppt.diagnostics.bluetooth.async_last_service_info",
        return_value=None,
    ):
        diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["advertisement"] is None
