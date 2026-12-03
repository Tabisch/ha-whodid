from __future__ import annotations

import asyncio
import logging
from collections import OrderedDict
from dataclasses import dataclass, field
from threading import Lock
from typing import Optional

from homeassistant.core import Context, Event, HomeAssistant, callback

_LOGGER = logging.getLogger(__name__)

# Events that announce which automation / script a context belongs to.
_ORIGIN_EVENTS = ("automation_triggered", "script_started")

DEFAULT_MAX_CONTEXTS = 20000
MAX_CHAIN_DEPTH = 32


class SingletonMeta(type):
    _instances = {}

    _lock: Lock = Lock()

    def __call__(cls, *args, **kwargs):
        with cls._lock:
            if cls not in cls._instances:
                instance = super().__call__(*args, **kwargs)
                cls._instances[cls] = instance
        return cls._instances[cls]


@dataclass
class _ContextInfo:
    user_id: Optional[str] = None
    parent_id: Optional[str] = None
    # entity_ids of the automations/scripts that ran in this context, in the
    # order they started (a script called from an automation shares its context)
    origins: list = field(default_factory=list)


@dataclass
class Origin:
    """Root cause of a context.

    kind is one of:
      "user"     - a person (UI, app, API) started the chain, see user_id
      "system"   - the chain ends in a device/integration (no user, no parent)
      "unknown"  - the chain could not be followed to its end (context evicted
                   or never seen, e.g. started before WhoDid was created)
    chain lists the automations/scripts (entity_ids) that were passed through,
    from the given context back towards the root.
    """

    kind: str
    user_id: Optional[str] = None
    chain: list = field(default_factory=list)


class WhoDid(metaclass=SingletonMeta):
    def __init__(self, hass: HomeAssistant, max_contexts: int = DEFAULT_MAX_CONTEXTS):
        self.hass = hass
        self._max_contexts = max_contexts
        # context id -> _ContextInfo, oldest first, bounded in size
        self._contexts: OrderedDict[str, _ContextInfo] = OrderedDict()

        hass.bus.async_listen("*", self._handle_event)

    @callback
    def _handle_event(self, event: Event) -> None:
        self._remember(event.context)

        if event.event_type in _ORIGIN_EVENTS:
            entity_id = (event.data or {}).get("entity_id")
            info = self._contexts[event.context.id]
            if entity_id is not None and entity_id not in info.origins:
                info.origins.append(entity_id)

    def _remember(self, context: Context) -> None:
        info = self._contexts.get(context.id)
        if info is None:
            info = _ContextInfo(user_id=context.user_id, parent_id=context.parent_id)
            self._contexts[context.id] = info
            while len(self._contexts) > self._max_contexts:
                self._contexts.popitem(last=False)
        else:
            self._contexts.move_to_end(context.id)
            if info.user_id is None and context.user_id is not None:
                info.user_id = context.user_id
            if info.parent_id is None and context.parent_id is not None:
                info.parent_id = context.parent_id

    async def _wait_for(self, context_id: str) -> Optional[_ContextInfo]:
        """Return the info for context_id, waiting briefly in case its event
        has not been processed yet."""
        for _ in range(10):
            info = self._contexts.get(context_id)
            if info is not None:
                return info
            _LOGGER.debug("%s not yet in context cache", context_id)
            await asyncio.sleep(0.1)
        _LOGGER.debug("%s - not found in context cache", context_id)
        return None

    async def getOrigin(self, context: Context) -> Origin:
        """Follow the parent_id chain of context back to its root cause."""
        if context.id not in self._contexts:
            # Home Assistant queues events fired while another event is being
            # dispatched (e.g. automation_triggered for an automation started
            # by a state change). Yield once so those get recorded.
            await asyncio.sleep(0)
        info = self._contexts.get(context.id) or _ContextInfo(
            user_id=context.user_id, parent_id=context.parent_id
        )
        return await self._walk(context.id, info)

    def getOriginNow(self, context: Context) -> Origin:
        """Synchronous getOrigin for callers that can't await (e.g. automation
        conditions). Only uses what is already recorded, without waiting."""
        info = self._contexts.get(context.id) or _ContextInfo(
            user_id=context.user_id, parent_id=context.parent_id
        )
        chain = []
        seen = set()
        current_id = context.id
        for _ in range(MAX_CHAIN_DEPTH):
            seen.add(current_id)
            chain.extend(reversed(info.origins))
            if info.user_id is not None:
                return Origin(kind="user", user_id=info.user_id, chain=chain)
            if info.parent_id is None:
                return Origin(kind="system", chain=chain)
            if info.parent_id in seen:
                break
            current_id = info.parent_id
            info = self._contexts.get(current_id)
            if info is None:
                break
        return Origin(kind="unknown", chain=chain)

    async def getOriginById(self, context_id: str) -> Origin:
        """Like getOrigin, but for a context id only (e.g. from a template:
        trigger.to_state.context.id). Returns kind "unknown" if the id was
        never seen by WhoDid."""
        info = await self._wait_for(context_id)
        if info is None:
            return Origin(kind="unknown")
        return await self._walk(context_id, info)

    async def _walk(self, current_id: str, info: _ContextInfo) -> Origin:
        chain = []
        seen = set()

        for _ in range(MAX_CHAIN_DEPTH):
            seen.add(current_id)
            chain.extend(reversed(info.origins))
            if info.user_id is not None:
                return Origin(kind="user", user_id=info.user_id, chain=chain)
            if info.parent_id is None:
                return Origin(kind="system", chain=chain)
            if info.parent_id in seen:
                break

            current_id = info.parent_id
            info = await self._wait_for(current_id)
            if info is None:
                break

        return Origin(kind="unknown", chain=chain)

    async def getUserId(self, context: Context) -> Optional[str]:
        """Return the user who (directly or through automations/scripts)
        caused this context, or None if it was not a user."""
        if context.user_id is not None:
            return context.user_id
        return (await self.getOrigin(context)).user_id
