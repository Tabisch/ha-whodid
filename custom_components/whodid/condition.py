"""Condition: was this automation/script started by one of these persons?

Usable in an automation's "And if" (conditions) section and as a condition
building block inside actions. Follows the chain through other automations
and scripts back to the user who started it.
"""

from __future__ import annotations

from typing import Any

try:  # Home Assistant 2026.x validates with probatio
    import probatio as vol
except ImportError:  # older releases use voluptuous
    import voluptuous as vol

from homeassistant.const import CONF_OPTIONS
from homeassistant.core import Context, Event, HomeAssistant, State
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.condition import (
    Condition,
    ConditionCheckParams,
    ConditionConfig,
    condition_trace_set_result,
)
from homeassistant.helpers.typing import ConfigType

from hawhodid import WhoDid

CONF_PERSONS = "persons"

_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_OPTIONS): {
            vol.Required(CONF_PERSONS): cv.entity_ids,
        }
    }
)


def _context_from_variables(variables: Any) -> Context | None:
    """Find the context to resolve.

    Inside actions, scripts expose their run context as `context`. In the
    automation's conditions section only the trigger is available, so use the
    context of the state change / event that triggered it.
    """
    if not variables:
        return None
    context = variables.get("context")
    if isinstance(context, Context):
        return context
    trigger = variables.get("trigger") or {}
    for key in ("to_state", "from_state"):
        state = trigger.get(key)
        if isinstance(state, State):
            return state.context
    event = trigger.get("event")
    if isinstance(event, Event):
        return event.context
    return None


class StartedByCondition(Condition):
    """True if one of the given persons started this (directly or through
    other automations/scripts)."""

    @classmethod
    async def async_validate_config(
        cls, hass: HomeAssistant, config: ConfigType
    ) -> ConfigType:
        return _SCHEMA(config)

    def __init__(self, hass: HomeAssistant, config: ConditionConfig) -> None:
        super().__init__(hass, config)
        assert config.options is not None
        self._persons: list[str] = config.options[CONF_PERSONS]

    def _async_check(self, **kwargs: ConditionCheckParams) -> bool:
        context = _context_from_variables(kwargs.get("variables"))
        if context is None:
            condition_trace_set_result(False, message="no context to resolve")
            return False

        origin = WhoDid(hass=self._hass).getOriginNow(context)
        if origin.user_id is None:
            condition_trace_set_result(
                False, message=f"not started by a user ({origin.kind})"
            )
            return False

        for entity_id in self._persons:
            state = self._hass.states.get(entity_id)
            if state is not None and state.attributes.get("user_id") == origin.user_id:
                condition_trace_set_result(True, message=f"started by {entity_id}")
                return True

        condition_trace_set_result(False, message="started by another user")
        return False


async def async_get_conditions(hass: HomeAssistant) -> dict[str, type[Condition]]:
    return {"started_by": StartedByCondition}
