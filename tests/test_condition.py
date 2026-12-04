import pytest
from homeassistant.core import Context, HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry, MockUser


async def _setup(hass: HomeAssistant, automations):
    entry = MockConfigEntry(domain="whodid")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert await async_setup_component(hass, "input_boolean", {"input_boolean": {"a": {}, "b": {}}})
    assert await async_setup_component(hass, "automation", {"automation": automations})
    await hass.async_block_till_done()


def _chain(guard):
    """a -> automation 'first' turns on b -> automation 'second' (guarded)."""
    second = {
        "id": "second",
        "alias": "second",
        "triggers": [{"trigger": "state", "entity_id": "input_boolean.b", "to": "on"}],
        "actions": [{"event": "allowed"}],
    }
    second.update(guard)
    return [
        {
            "id": "first",
            "alias": "first",
            "triggers": [{"trigger": "state", "entity_id": "input_boolean.a", "to": "on"}],
            "actions": [{"action": "input_boolean.turn_on", "target": {"entity_id": "input_boolean.b"}}],
        },
        second,
    ]


CONDITION = {"condition": "whodid.started_by", "options": {"persons": ["person.admin"]}}


@pytest.mark.parametrize(
    "guard",
    [
        {"conditions": [CONDITION]},  # "And if" section
        {"actions": [CONDITION, {"event": "allowed"}]},  # condition inside actions
    ],
    ids=["and_if", "in_actions"],
)
@pytest.mark.parametrize("as_admin,expected", [(True, 1), (False, 0)], ids=["admin", "other_user"])
async def test_started_by(hass: HomeAssistant, hass_admin_user, guard, as_admin, expected):
    other_user = MockUser(name="Other").add_to_hass(hass)
    hass.states.async_set("person.admin", "home", {"user_id": hass_admin_user.id})
    hass.states.async_set("person.other", "home", {"user_id": other_user.id})
    await _setup(hass, _chain(guard))
    events = []
    hass.bus.async_listen("allowed", lambda e: events.append(e))

    user = hass_admin_user if as_admin else other_user
    # Like the user toggling it in the UI.
    hass.states.async_set("input_boolean.a", "on", context=Context(user_id=user.id))
    await hass.async_block_till_done()
    assert len(events) == expected


async def test_started_by_device_is_false(hass: HomeAssistant, hass_admin_user):
    hass.states.async_set("person.admin", "home", {"user_id": hass_admin_user.id})
    await _setup(hass, _chain({"conditions": [CONDITION]}))
    events = []
    hass.bus.async_listen("allowed", lambda e: events.append(e))
    hass.states.async_set("input_boolean.a", "on")  # no user, like a device
    await hass.async_block_till_done()
    assert events == []
