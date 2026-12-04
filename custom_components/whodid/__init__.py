"""WhoDid: find out which user (if any) started an automation or script,
following the chain through other automations and scripts."""

from __future__ import annotations

import logging

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from hawhodid import WhoDid

_LOGGER = logging.getLogger(__name__)

DOMAIN = "whodid"
SERVICE_RESOLVE = "resolve"
ATTR_CONTEXT_ID = "context_id"

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

RESOLVE_SCHEMA = vol.Schema({vol.Optional(ATTR_CONTEXT_ID): cv.string})


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    # Start tracking contexts as early as possible.
    WhoDid(hass=hass)

    async def handle_resolve(call: ServiceCall) -> ServiceResponse:
        whodid = WhoDid(hass=hass)

        context_id = call.data.get(ATTR_CONTEXT_ID)
        if context_id:
            origin = await whodid.getOriginById(context_id)
        else:
            # Called from an automation/script: call.context is that run's
            # context, whose parent chain leads back to what triggered it.
            origin = await whodid.getOrigin(call.context)

        user_name = None
        person = None
        if origin.user_id is not None:
            user = await hass.auth.async_get_user(origin.user_id)
            if user is not None:
                user_name = user.name
            for state in hass.states.async_all("person"):
                if state.attributes.get("user_id") == origin.user_id:
                    person = state.entity_id
                    break

        return {
            "kind": origin.kind,
            "user_id": origin.user_id,
            "user_name": user_name,
            "person": person,
            "chain": origin.chain,
        }

    hass.services.async_register(
        DOMAIN,
        SERVICE_RESOLVE,
        handle_resolve,
        schema=RESOLVE_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return True
