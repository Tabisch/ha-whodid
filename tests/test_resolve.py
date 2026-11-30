from homeassistant.core import Context, HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

DOMAIN = "whodid"


async def _setup(hass: HomeAssistant, automations):
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert await async_setup_component(hass, "input_boolean", {"input_boolean": {"a": {}, "b": {}}})
    assert await async_setup_component(hass, "automation", {"automation": automations})
    await hass.async_block_till_done()


async def test_resolve_through_automation_chain(hass: HomeAssistant, hass_admin_user):
    hass.states.async_set("person.admin", "home", {"user_id": hass_admin_user.id})
    await _setup(
        hass,
        [
            {
                "id": "first",
                "alias": "first",
                "triggers": [{"trigger": "state", "entity_id": "input_boolean.a", "to": "on"}],
                "actions": [{"action": "input_boolean.turn_on", "target": {"entity_id": "input_boolean.b"}}],
            },
            {
                "id": "second",
                "alias": "second",
                "triggers": [{"trigger": "state", "entity_id": "input_boolean.b", "to": "on"}],
                "actions": [
                    {"action": "whodid.resolve", "response_variable": "who"},
                    {"event": "who_result", "event_data": {"who": "{{ who }}"}},
                ],
            },
        ],
    )
    events = []
    hass.bus.async_listen("who_result", lambda e: events.append(e))

    await hass.services.async_call(
        "input_boolean", "turn_on", {"entity_id": "input_boolean.a"},
        blocking=True, context=Context(user_id=hass_admin_user.id),
    )
    await hass.async_block_till_done()

    who = events[0].data["who"]
    assert who["kind"] == "user"
    assert who["user_id"] == hass_admin_user.id
    assert who["person"] == "person.admin"
    assert who["chain"] == ["automation.second", "automation.first"]


async def test_resolve_without_user(hass: HomeAssistant):
    await _setup(
        hass,
        [
            {
                "id": "only",
                "triggers": [{"trigger": "state", "entity_id": "input_boolean.a", "to": "on"}],
                "actions": [
                    {"action": "whodid.resolve", "response_variable": "who"},
                    {"event": "who_result", "event_data": {"who": "{{ who }}"}},
                ],
            }
        ],
    )
    events = []
    hass.bus.async_listen("who_result", lambda e: events.append(e))
    hass.states.async_set("input_boolean.a", "on")  # like a device, no user
    await hass.async_block_till_done()

    who = events[0].data["who"]
    assert who["kind"] == "system"
    assert who["user_id"] is None


async def test_resolve_by_context_id(hass: HomeAssistant, hass_admin_user):
    await _setup(hass, [])
    ctx = Context(user_id=hass_admin_user.id)
    hass.states.async_set("input_boolean.a", "on", context=ctx)
    await hass.async_block_till_done()

    resp = await hass.services.async_call(
        DOMAIN, "resolve", {"context_id": ctx.id}, blocking=True, return_response=True
    )
    assert resp["kind"] == "user"
    assert resp["user_name"] == hass_admin_user.name

    resp = await hass.services.async_call(
        DOMAIN, "resolve", {"context_id": "doesnotexist"}, blocking=True, return_response=True
    )
    assert resp["kind"] == "unknown"


async def test_resolve_through_script(hass: HomeAssistant, hass_admin_user):
    assert await async_setup_component(
        hass,
        "script",
        {
            "script": {
                "notify_who": {
                    "sequence": [
                        {"action": "whodid.resolve", "response_variable": "who"},
                        {"event": "who_result", "event_data": {"who": "{{ who }}"}},
                    ]
                }
            }
        },
    )
    await _setup(
        hass,
        [
            {
                "id": "caller",
                "alias": "caller",
                "triggers": [{"trigger": "state", "entity_id": "input_boolean.a", "to": "on"}],
                "actions": [{"action": "script.notify_who"}],
            }
        ],
    )
    events = []
    hass.bus.async_listen("who_result", lambda e: events.append(e))

    await hass.services.async_call(
        "input_boolean", "turn_on", {"entity_id": "input_boolean.a"},
        blocking=True, context=Context(user_id=hass_admin_user.id),
    )
    await hass.async_block_till_done()

    who = events[0].data["who"]
    assert who["user_id"] == hass_admin_user.id
    assert who["chain"] == ["script.notify_who", "automation.caller"]
