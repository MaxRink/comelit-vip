"""Who holds the call, and what happened to it: one timeline built from the hub's own events.

The panel says little about the other stations. What is known: a ring
taken at the wall monitor or in another app ends Home Assistant's part with
cause 10; the panel answers a command with cause 8 while another station
holds a call; a ring nobody answers ends by itself after about a minute.
When the other station hangs up is not told, so "elsewhere" is kept for
``ELSEWHERE_HOLD`` seconds, or until something shows the panel is free: sound
in a live view of our own (seen 2026-12-07 on HA1, 30 s after the wall
monitor took the ring) means nobody else has the entrance any more.
"""

from __future__ import annotations

import asyncio
from collections import deque
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from .viper.ctp import CAUSE_ANSWERED_ELSEWHERE, CAUSE_BUSY

if TYPE_CHECKING:
    from .hub import ComelitVipHub

HOLDER_NOBODY = "nobody"
HOLDER_RINGING = "ringing"
HOLDER_HERE = "home_assistant"
HOLDER_ELSEWHERE = "elsewhere"
HOLDER_LIVE = "live_view"
HOLDERS = [HOLDER_NOBODY, HOLDER_RINGING, HOLDER_HERE, HOLDER_ELSEWHERE, HOLDER_LIVE]

# The timeline's kinds: the event types of the call activity entity.
ACTIVITY_TYPES = [
    "ring",
    "floor_call",
    "answered",
    "answered_elsewhere",
    "taken_over",
    "taken_over_here",
    "ended_elsewhere",
    "missed",
    "hung_up",
    "live_view_started",
    "live_view_ended",
    "no_sound",
    "door_opened",
    "door_refused",
    "door_elsewhere",
    "action_failed",
]
ELSEWHERE_HOLD = 90.0  # s that a call taken by another station is taken to last; the panel does not say
# An unanswered ring that ends sooner than this with cause 0 was ended by somebody; later, the panel gave up.
RING_GIVE_UP = 50.0
KEPT = 30
# Events of the hub that are taken into the timeline as they are, by their type.
_AS_IS = {"ring", "floor_call", "answered", "answered_elsewhere", "live_view_started", "live_view_ended", "no_sound"}


class CallActivity:
    """Keeps who holds the call and the last ``KEPT`` things that happened; each goes out as ``comelit_vip_activity``."""

    def __init__(self, hub: ComelitVipHub) -> None:
        self.hub = hub
        self.holder = HOLDER_NOBODY
        self.since = datetime.now(UTC)
        self.ring_id: str | None = None
        self.until: datetime | None = None  # end of the assumed hold by another station
        self.reason = ""
        self.recent: deque[dict] = deque(maxlen=KEPT)
        self._timer = None

    # ------------------------------------------------------------------ the holder
    def _hold(self, holder: str, reason: str, ring_id: str | None = None) -> None:
        self.stop()
        self.until = None
        if holder == HOLDER_ELSEWHERE:
            self.until = datetime.now(UTC) + timedelta(seconds=ELSEWHERE_HOLD)
            self._timer = self.hub._spawn(self._elsewhere_over(), "comelit_vip.elsewhere")
        changed = holder != self.holder or reason != self.reason
        previous = self.holder
        if changed:
            self.holder, self.reason = holder, reason
            self.since = datetime.now(UTC)
            if ring_id is not None or holder in (HOLDER_NOBODY, HOLDER_LIVE):
                self.ring_id = ring_id
        # Also a refresh (a new "until"): the sensor shows it. Not "activity": that is the event entity's.
        self.hub._notify("holder", {"holder": holder})
        if changed:
            self.hub.fire_activity(
                {"type": "call_holder", "holder": holder, "previous": previous, "reason": reason, "ring_id": self.ring_id}
            )

    async def _elsewhere_over(self) -> None:
        await asyncio.sleep(ELSEWHERE_HOLD)
        self._timer = None
        if self.holder == HOLDER_ELSEWHERE:
            self._hold(HOLDER_NOBODY, "the other station's call is taken to be over")

    def stop(self) -> None:
        """Cancel the timer of an assumed hold, at unload."""
        timer, self._timer = self._timer, None
        if timer is not None and not timer.done() and timer is not asyncio.current_task():
            timer.cancel()

    @property
    def elsewhere(self) -> bool:
        """Return whether another station is taken to hold the entrance now."""
        return self.holder == HOLDER_ELSEWHERE

    # ------------------------------------------------------------------ the events
    def note(self, data: dict) -> None:
        """Take one event of the hub: move the holder, and add what it means to the timeline."""
        kind = data.get("type")
        ring_id = data.get("ring_id")
        if kind == "ring":
            self._hold(HOLDER_RINGING, "a visitor rings", ring_id)
        elif kind == "answered":
            self._hold(HOLDER_HERE, f"answered by {data.get('by') or 'Home Assistant'}", self.ring_id)
        elif kind == "answered_elsewhere":
            self._hold(HOLDER_ELSEWHERE, "another station took the ring", ring_id)
        elif kind == "live_view_started":
            if self.elsewhere:
                # Seen 2026-12-04: picture, but no sound, and door releases refused as busy.
                data = {**data, "reason": "another station holds the entrance: picture only while it talks"}
            else:
                self._hold(HOLDER_LIVE, f"live view, started by {data.get('by')}")
        elif kind == "live_view_ended":
            if self.holder == HOLDER_LIVE:
                self._hold(HOLDER_NOBODY, f"live view ended: {data.get('ended_by')}")
        elif kind == "call_ended":
            self._call_ended(data)
            return
        elif kind == "door_released":
            self._door(data)
            return
        elif kind in ("door_status", "open_door_request"):
            self._add("door_elsewhere", {"message": kind, "source": data.get("source")})
            return
        if kind in _AS_IS:
            self._add(kind, data)

    def _call_ended(self, data: dict) -> None:
        cause, ring_id, seconds = data.get("cause"), data.get("ring_id"), data.get("duration") or 0
        base = {"ring_id": ring_id, "cause": cause, "reason": data.get("reason"), "seconds": seconds}
        if data.get("call_type") != "ring":
            return  # the bell at the flat door, an internal call: nothing of the entrance's call changes
        # The late end of an older ring, while a newer one rings or is answered: on the timeline only.
        moves = not (ring_id and self.ring_id and ring_id != self.ring_id and self.holder in (HOLDER_RINGING, HOLDER_HERE))
        if data.get("answered"):
            if cause == CAUSE_ANSWERED_ELSEWHERE:
                if moves:
                    self._hold(HOLDER_ELSEWHERE, "another station took over the call", ring_id)
                self._derive("taken_over", base)
                return
            here = bool(data.get("hung_up_here"))
            if moves:
                self._hold(HOLDER_NOBODY, "hung up here" if here else "hung up at the entrance or another station")
            self._derive("hung_up", {**base, "side": "home_assistant" if here else "other", "by": data.get("hung_up_by")})
            return
        if cause == CAUSE_ANSWERED_ELSEWHERE:
            return  # answered_elsewhere was added when it came
        if moves and not self.elsewhere:
            self._hold(HOLDER_NOBODY, "the ring ended")
        self._derive("ended_elsewhere" if cause == 0 and seconds < RING_GIVE_UP else "missed", base)

    def _door(self, data: dict) -> None:
        who = data.get("by_name") or data.get("by")
        if data.get("ok"):
            self._add("door_opened", {"by": who, "target": data.get("target"), "path": data.get("path")})
            return
        busy = f"cause {CAUSE_BUSY}" in (data.get("error") or "") and self.holder in (HOLDER_NOBODY, HOLDER_ELSEWHERE)
        # During or right after a call of our own the panel is busy with us: busy then says nothing about others.
        # Seen 2026-12-04 21:28 and 21:33 on HA1: both refusals came during our own live view.
        if busy and self.hub._live is None and self.hub.hass.loop.time() >= self.hub._teardown_until:
            # The panel is busy and not with us: another station holds a call.
            self._hold(HOLDER_ELSEWHERE, "the panel is busy with another station's call", self.ring_id)
        self._add("door_refused", {"by": who, "target": data.get("target"), "reason": data.get("error")})

    def own_call_has_sound(self, by: str | None) -> None:
        """Our live view has the entrance's sound while another station was taken to hold it: it is ours now."""
        if self.holder != HOLDER_ELSEWHERE:
            return
        self._hold(HOLDER_LIVE, f"the other station is done; live view with sound, started by {by}")
        self._add("taken_over_here", {"by": by})

    def failed(self, action: str, error: str, by: str | None) -> None:
        """Add a command of Home Assistant that did not work."""
        self._derive("action_failed", {"action": action, "reason": error, "by": by})

    # ------------------------------------------------------------------ the timeline
    def _derive(self, kind: str, data: dict) -> None:
        """Add an end of a call or a failed command, as it is told apart here."""
        self._add(kind, data)

    def _add(self, kind: str, data: dict) -> dict:
        entry = {
            "at": datetime.now(UTC).isoformat(timespec="seconds"),
            "type": kind,
            "holder": self.holder,
            **{
                key: value
                for key, value in data.items()
                if key
                in ("ring_id", "by", "side", "cause", "reason", "seconds", "action", "target", "path", "message", "source")
                and value not in (None, "")
            },
        }
        self.recent.append(entry)
        self.hub.activity_added(entry)
        return entry

    def report(self) -> dict:
        """Return the state for the diagnostics."""
        return {
            "holder": self.holder,
            "since": self.since.isoformat(),
            "until": self.until.isoformat() if self.until else None,
            "reason": self.reason,
            "recent": list(self.recent),
        }
