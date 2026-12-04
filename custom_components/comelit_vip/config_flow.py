"""Config and options flow."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from aiohttp import ClientError
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
)

from .capture import DEFAULT_BUNDLE_HOURS, DEFAULT_MAX_MB, MAX_DAYS
from .const import (
    CONF_AUTO_ANSWER_SECONDS,
    CONF_CALL_BUDGET,
    CONF_CALL_COOLDOWN,
    CONF_CALL_COOLDOWN_MIN,
    CONF_CALL_TRANSCRIPTS,
    CONF_CAPTURE_BUNDLE_HOURS,
    CONF_CAPTURE_DAYS,
    CONF_CAPTURE_MAX_MB,
    CONF_CONVERSATION_SECONDS,
    CONF_DOOR_HOLD,
    CONF_DOOR_HOLD_INTERVAL,
    CONF_EXPERIMENT,
    CONF_EXPOSE_STREAM,
    CONF_KEEPALIVE_INTERVAL,
    CONF_LIVE_TRANSCRIPT,
    CONF_LIVE_VIEW,
    CONF_LIVE_VIEW_SECONDS,
    CONF_LIVE_VIEW_SOUND,
    CONF_LOG_LEVEL,
    CONF_LOG_SUBSYSTEMS,
    CONF_MEDIA_DAYS,
    CONF_MONITOR_MODE,
    CONF_PREVIEW_CLIP_SECONDS,
    CONF_PREVIEW_ON_RING,
    CONF_PROBE_INTERVAL,
    CONF_QUICK_REPLIES,
    CONF_RECONNECT_MAX,
    CONF_RECORD_ANSWERED,
    CONF_RECORD_ON_RING,
    CONF_RECORD_PATH,
    CONF_RECORD_SECONDS,
    CONF_RTSP_HOST,
    CONF_RTSP_PORT,
    CONF_SNAPSHOT_ON_RING,
    CONF_SPEAK_AUTO_ANSWER,
    CONF_SPEAKER_ID_URL,
    CONF_TALK_GAIN,
    CONF_TOKEN,
    CONF_TRACE_FILE,
    CONF_TRACE_MINUTES,
    CONF_TRANSCRIPT_CLOUD_OK,
    CONF_TRANSCRIPT_DAYS,
    CONF_TRANSCRIPT_INTERIM,
    CONF_TRANSCRIPT_STT,
    CONF_TRANSCRIPT_VAD,
    CONF_TRANSCRIPT_VAD_MS,
    CONF_TRANSCRIPTS,
    CONF_USER_SLOT,
    CONF_VIDEO_BITRATE,
    CONF_VIDEO_FPS,
    CONF_VIDEO_HD,
    CONF_VIDEO_KEY_SECONDS,
    CONF_VIDEO_SIZE,
    CONF_WEB_PORT,
    DEFAULT_CALL_BUDGET,
    DEFAULT_CALL_COOLDOWN,
    DEFAULT_CALL_COOLDOWN_MIN,
    DEFAULT_CONVERSATION_SECONDS,
    DEFAULT_DOOR_HOLD_INTERVAL,
    DEFAULT_LIVE_VIEW_SECONDS,
    DEFAULT_PORT,
    DEFAULT_PREVIEW_CLIP_SECONDS,
    DEFAULT_QUICK_REPLIES,
    DEFAULT_RECORD_SECONDS,
    DEFAULT_RTSP_PORT,
    DEFAULT_TALK_GAIN,
    DEFAULT_TRACE_MINUTES,
    DEFAULT_TRANSCRIPT_DAYS,
    DEFAULT_TRANSCRIPT_VAD_MS,
    DEFAULT_VIDEO_FPS,
    DEFAULT_VIDEO_SIZE,
    DEFAULT_WEB_PASSWORD,
    DEFAULT_WEB_PORT,
    DOMAIN,
    MAX_AUTO_ANSWER_SECONDS,
    MAX_CALL_BUDGET,
    MAX_CALL_COOLDOWN,
    MAX_CONVERSATION_SECONDS,
    MAX_DOOR_HOLD,
    MAX_KEEPALIVE_INTERVAL,
    MAX_LIVE_VIEW_SECONDS,
    MAX_MEDIA_DAYS,
    MAX_PREVIEW_CLIP_SECONDS,
    MAX_PROBE_INTERVAL,
    MAX_RECONNECT_MAX,
    MAX_VIDEO_KEY_SECONDS,
    MIN_CALL_BUDGET,
    MIN_KEEPALIVE_INTERVAL,
    MIN_LIVE_VIEW_SECONDS,
    MIN_PROBE_INTERVAL,
    MIN_RECONNECT_MAX,
    MODE_AUTO,
    MODE_BUILDING,
    MODE_KIT,
    PROBE_INTERVAL,
    VIDEO_BITRATES,
    VIDEO_SIZES,
)
from .debug import DEFAULT_LEVEL, SUBSYSTEMS
from .experiment import parse_variant
from .hub import default_record_path
from .speaker_id import require_local
from .transcript import is_local
from .viper import PanelUser, PanelWebClient, ViperSession, async_discover
from .viper.session import ViperAuthError, ViperError
from .viper.web import PanelWebAuthError, PanelWebError

STEP_USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): TextSelector(),
        vol.Optional(CONF_PASSWORD, default=DEFAULT_WEB_PASSWORD): TextSelector(),
        vol.Optional(CONF_TOKEN): TextSelector(),
        vol.Optional(CONF_WEB_PORT, default=DEFAULT_WEB_PORT): vol.Coerce(int),
        vol.Optional(CONF_PORT, default=DEFAULT_PORT): vol.Coerce(int),
    }
)

STEP_REAUTH_SCHEMA = vol.Schema(
    {
        vol.Optional(CONF_PASSWORD, default=DEFAULT_WEB_PASSWORD): TextSelector(),
        vol.Optional(CONF_TOKEN): TextSelector(),
    }
)


def _error_for(err: Exception) -> str:
    """Return the form error key for a failure."""
    if isinstance(err, PanelWebAuthError):
        return "invalid_password"
    if isinstance(err, PanelWebError):
        return "no_token"
    if isinstance(err, ViperAuthError):
        return "invalid_token"
    return "cannot_connect"


class ComelitVipConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the config flow for a Comelit ViP panel."""

    VERSION = 2

    def __init__(self) -> None:
        self._reauth_entry: ConfigEntry | None = None
        self._pending: dict[str, Any] = {}
        self._users: list[PanelUser] = []

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            token = (user_input.get(CONF_TOKEN) or "").strip().lower()
            password = user_input.get(CONF_PASSWORD) or ""
            web_port = int(user_input.get(CONF_WEB_PORT, DEFAULT_WEB_PORT))
            port = int(user_input.get(CONF_PORT, DEFAULT_PORT))

            self._pending = {CONF_HOST: host, CONF_PORT: port, CONF_WEB_PORT: web_port}
            if not host:
                errors["base"] = "cannot_connect"
                return self.async_show_form(step_id="user", data_schema=STEP_USER_SCHEMA, errors=errors)
            try:
                if not token:
                    self._users = await self._users_from_web(host, password, web_port)
                    return await self.async_step_pick_user()
                await self._verify(host, port, token)
            except (PanelWebError, ViperError, OSError, ClientError, ValueError) as err:
                errors["base"] = _error_for(err)
            else:
                return await self._finish(token)
        return self.async_show_form(step_id="user", data_schema=STEP_USER_SCHEMA, errors=errors)

    async def _finish(self, token: str) -> ConfigFlowResult:
        """Store the token on a new entry, or on the entry being reauthenticated."""
        if self._reauth_entry is not None:
            return self.async_update_reload_and_abort(self._reauth_entry, data={**self._reauth_entry.data, CONF_TOKEN: token})
        data = {**self._pending, CONF_TOKEN: token}
        host = data[CONF_HOST]
        info = await async_discover(host)
        await self.async_set_unique_id(info.mac if info else host)
        self._abort_if_unique_id_configured(updates={CONF_HOST: host})
        return self.async_create_entry(title=info.model if info else "Comelit intercom", data=data)

    async def async_step_pick_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask which app user to authenticate as, even when there is only one."""
        errors: dict[str, str] = {}
        if user_input is not None:
            slot = int(user_input[CONF_USER_SLOT])
            token = next(user.token for user in self._users if user.slot == slot)
            try:
                await self._verify(self._pending[CONF_HOST], self._pending[CONF_PORT], token)
            except (ViperError, OSError, ClientError) as err:
                errors["base"] = _error_for(err)
            else:
                return await self._finish(token)
        return self.async_show_form(
            step_id="pick_user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_USER_SLOT): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                SelectOptionDict(
                                    value=str(user.slot),
                                    label=f"{user.slot}: {user.description or user.email or 'unnamed'}",
                                )
                                for user in self._users
                            ],
                            mode=SelectSelectorMode.LIST,
                        )
                    )
                }
            ),
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        """Start again after a rejected token."""
        self._reauth_entry = self._get_reauth_entry()
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for a new token; the address is not editable here."""
        entry = self._reauth_entry
        if entry is None:
            return self.async_abort(reason="reauth_failed")
        errors: dict[str, str] = {}
        host = entry.data[CONF_HOST]
        port = entry.data.get(CONF_PORT, DEFAULT_PORT)
        web_port = entry.data.get(CONF_WEB_PORT, DEFAULT_WEB_PORT)
        self._pending = {CONF_HOST: host, CONF_PORT: port, CONF_WEB_PORT: web_port}
        if user_input is not None:
            token = (user_input.get(CONF_TOKEN) or "").strip().lower()
            password = user_input.get(CONF_PASSWORD) or ""
            try:
                if not token:
                    self._users = await self._users_from_web(host, password, web_port)
                    return await self.async_step_pick_user()
                await self._verify(host, port, token)
            except (PanelWebError, ViperError, OSError, ClientError, ValueError) as err:
                errors["base"] = _error_for(err)
            else:
                return await self._finish(token)
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=STEP_REAUTH_SCHEMA,
            description_placeholders={"host": host},
            errors=errors,
        )

    async def _users_from_web(self, host: str, password: str, web_port: int) -> list[PanelUser]:
        """Read the app users from a fresh backup."""
        client = PanelWebClient(async_get_clientsession(self.hass), host, password, port=web_port)
        backup = await client.fetch_config(fresh=True)
        return backup.users

    async def _verify(self, host: str, port: int, token: str) -> None:
        """Check that the token authenticates."""
        session = ViperSession(host, port)
        await session.connect()
        try:
            await session.authenticate(token)
            await session.get_configuration("none")
        finally:
            await session.close()

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> ComelitVipOptionsFlow:
        """Return the options flow."""
        return ComelitVipOptionsFlow()


def _replies_text(options: Mapping[str, Any]) -> str:
    """Return the quick replies as the form shows them: one a line. Stored as text, or as a list by an older version."""
    raw = options.get(CONF_QUICK_REPLIES)
    if raw is None:
        return "\n".join(DEFAULT_QUICK_REPLIES)
    return "\n".join(str(line) for line in raw) if isinstance(raw, (list, tuple)) else str(raw)


def video_size(options: Mapping[str, Any]) -> str:
    """Return the picture size asked for; before 0.3.3 it was a switch for the larger picture."""
    size = options.get(CONF_VIDEO_SIZE)
    if size in VIDEO_SIZES:
        return size
    return "800x480" if options.get(CONF_VIDEO_HD) else DEFAULT_VIDEO_SIZE


# The form in groups: name, collapsed when the form opens, the fields. What a normal owner never needs is in
# the groups called advanced, which open collapsed. Home Assistant's own advanced mode is not used: it is
# deprecated and goes in 2027.6, in favour of exactly such groups.
# The options stay stored flat, as before 0.3.6: the groups are how the form looks, nothing more.
SECTIONS: tuple[tuple[str, bool, tuple[str, ...]], ...] = (
    ("group_live_view", False, (CONF_LIVE_VIEW, CONF_LIVE_VIEW_SECONDS, CONF_LIVE_VIEW_SOUND)),
    ("group_picture", True, (CONF_VIDEO_SIZE, CONF_VIDEO_FPS, CONF_VIDEO_BITRATE)),
    ("group_picture_advanced", True, (CONF_VIDEO_KEY_SECONDS,)),
    (
        "group_talk",
        True,
        (
            CONF_QUICK_REPLIES,
            CONF_TALK_GAIN,
            CONF_SPEAK_AUTO_ANSWER,
            CONF_CONVERSATION_SECONDS,
            CONF_LIVE_TRANSCRIPT,
            CONF_TRANSCRIPT_STT,
            CONF_TRANSCRIPT_CLOUD_OK,
            CONF_TRANSCRIPTS,
            CONF_CALL_TRANSCRIPTS,
            CONF_TRANSCRIPT_DAYS,
        ),
    ),
    (
        "group_talk_advanced",
        True,
        (CONF_TRANSCRIPT_VAD_MS, CONF_TRANSCRIPT_INTERIM, CONF_TRANSCRIPT_VAD, CONF_SPEAKER_ID_URL),
    ),
    ("group_door", True, (CONF_DOOR_HOLD, CONF_DOOR_HOLD_INTERVAL)),
    (
        "group_ring",
        True,
        (
            CONF_PREVIEW_ON_RING,
            CONF_PREVIEW_CLIP_SECONDS,
            CONF_RECORD_ANSWERED,
            CONF_MEDIA_DAYS,
            CONF_AUTO_ANSWER_SECONDS,
            CONF_SNAPSHOT_ON_RING,
            CONF_RECORD_ON_RING,
            CONF_RECORD_SECONDS,
            CONF_RECORD_PATH,
        ),
    ),
    ("group_debug", True, (CONF_CAPTURE_DAYS, CONF_LOG_SUBSYSTEMS)),
    (
        "group_debug_advanced",
        True,
        (CONF_TRACE_MINUTES, CONF_TRACE_FILE, CONF_CAPTURE_MAX_MB, CONF_CAPTURE_BUNDLE_HOURS, CONF_EXPERIMENT),
    ),
    ("group_connection", True, (CONF_RTSP_PORT, CONF_EXPOSE_STREAM, CONF_RTSP_HOST, CONF_MONITOR_MODE)),
    (
        "group_connection_advanced",
        True,
        (
            CONF_KEEPALIVE_INTERVAL,
            CONF_RECONNECT_MAX,
            CONF_PROBE_INTERVAL,
            CONF_CALL_BUDGET,
            CONF_CALL_COOLDOWN,
            CONF_CALL_COOLDOWN_MIN,
        ),
    ),
)
_WHOLE = (
    CONF_MEDIA_DAYS,
    CONF_AUTO_ANSWER_SECONDS,
    CONF_RECORD_SECONDS,
    CONF_RTSP_PORT,
    CONF_PROBE_INTERVAL,
    CONF_CALL_BUDGET,
    CONF_TALK_GAIN,
    CONF_TRACE_MINUTES,
    CONF_TRANSCRIPT_DAYS,
    CONF_TRANSCRIPT_VAD_MS,
    CONF_CONVERSATION_SECONDS,
    CONF_DOOR_HOLD,
    CONF_CALL_COOLDOWN,
    CONF_CALL_COOLDOWN_MIN,
    CONF_VIDEO_KEY_SECONDS,
    CONF_CAPTURE_DAYS,
    CONF_CAPTURE_MAX_MB,
    CONF_CAPTURE_BUNDLE_HOURS,
    CONF_VIDEO_FPS,
    CONF_PREVIEW_CLIP_SECONDS,
    CONF_LIVE_VIEW_SECONDS,
)


class ComelitVipOptionsFlow(OptionsFlow):
    """Streaming and recording options."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show and store the options."""
        if user_input is not None:
            # The form comes in its groups; the options are stored flat, as before 0.3.6.
            user_input = {key: value for group in user_input.values() for key, value in group.items()}
            for key in _WHOLE:
                if key in user_input:
                    user_input[key] = int(user_input[key])
            # The level has a select entity of its own; keep what it set.
            user_input[CONF_LOG_LEVEL] = self.config_entry.options.get(CONF_LOG_LEVEL, DEFAULT_LEVEL)
            engine = user_input.get(CONF_TRANSCRIPT_STT)
            wanted = user_input.get(CONF_LIVE_TRANSCRIPT) and engine and not user_input.get(CONF_TRANSCRIPT_CLOUD_OK)
            error = None
            if wanted and not is_local(self.hass, engine):
                # Visitors' speech goes nowhere outside the house without an explicit yes.
                error = "stt_not_local"
            if url := (user_input.get(CONF_SPEAKER_ID_URL) or "").strip():
                try:
                    require_local(url)
                except ViperError:
                    error = "not_local"
            try:
                parse_variant(user_input.get(CONF_EXPERIMENT) or "", option=True)
            except ValueError:
                error = "bad_experiment"
            if error is not None:
                # On the form as a whole: a field inside a group cannot carry an error on every release.
                return self.async_show_form(step_id="init", data_schema=self._schema(user_input), errors={"base": error})
            if CONF_DOOR_HOLD_INTERVAL in user_input:
                user_input[CONF_DOOR_HOLD_INTERVAL] = float(user_input[CONF_DOOR_HOLD_INTERVAL])
            user_input.pop(CONF_VIDEO_HD, None)  # the picture size says it now
            # Left empty, these two take the default of the monitor's mode.
            for key in (CONF_KEEPALIVE_INTERVAL, CONF_RECONNECT_MAX):
                if user_input.get(key) is None:
                    user_input.pop(key, None)
                else:
                    user_input[key] = int(user_input[key])
            return self.async_create_entry(data=user_input)

        return self.async_show_form(step_id="init", data_schema=self._schema(self.config_entry.options))

    def _schema(self, options: Mapping[str, Any]) -> vol.Schema:
        """Build the form, filled from ``options``: one collapsible group per entry of ``SECTIONS``."""
        fields = self._fields(options)
        by_key = {str(marker): marker for marker in fields}
        return vol.Schema(
            {
                vol.Required(name): section(
                    vol.Schema({by_key[key]: fields[by_key[key]] for key in keys}), {"collapsed": collapsed}
                )
                for name, collapsed, keys in SECTIONS
            }
        )

    def _fields(self, options: Mapping[str, Any]) -> dict[vol.Marker, Any]:
        """Return every field of the form, filled from ``options``."""
        return {
            vol.Optional(CONF_RTSP_PORT, default=options.get(CONF_RTSP_PORT, DEFAULT_RTSP_PORT)): NumberSelector(
                NumberSelectorConfig(min=1024, max=65535, step=1, mode=NumberSelectorMode.BOX)
            ),
            vol.Optional(CONF_EXPOSE_STREAM, default=options.get(CONF_EXPOSE_STREAM, False)): BooleanSelector(),
            vol.Optional(CONF_RTSP_HOST, default=options.get(CONF_RTSP_HOST, "")): TextSelector(),
            vol.Optional(CONF_PREVIEW_ON_RING, default=options.get(CONF_PREVIEW_ON_RING, True)): BooleanSelector(),
            vol.Optional(
                CONF_PREVIEW_CLIP_SECONDS, default=options.get(CONF_PREVIEW_CLIP_SECONDS, DEFAULT_PREVIEW_CLIP_SECONDS)
            ): NumberSelector(
                NumberSelectorConfig(
                    min=0, max=MAX_PREVIEW_CLIP_SECONDS, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement="s"
                )
            ),
            vol.Optional(CONF_RECORD_ANSWERED, default=options.get(CONF_RECORD_ANSWERED, False)): BooleanSelector(),
            vol.Optional(CONF_MEDIA_DAYS, default=options.get(CONF_MEDIA_DAYS, 0)): NumberSelector(
                NumberSelectorConfig(min=0, max=MAX_MEDIA_DAYS, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement="d")
            ),
            vol.Optional(CONF_AUTO_ANSWER_SECONDS, default=options.get(CONF_AUTO_ANSWER_SECONDS, 0)): NumberSelector(
                NumberSelectorConfig(
                    min=0, max=MAX_AUTO_ANSWER_SECONDS, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement="s"
                )
            ),
            # A default, not a suggestion: the form saved as it is shown keeps the replies.
            vol.Optional(CONF_QUICK_REPLIES, default=_replies_text(options)): TextSelector(TextSelectorConfig(multiline=True)),
            vol.Optional(CONF_DOOR_HOLD, default=options.get(CONF_DOOR_HOLD, 0)): NumberSelector(
                NumberSelectorConfig(min=0, max=MAX_DOOR_HOLD, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement="s")
            ),
            vol.Optional(
                CONF_DOOR_HOLD_INTERVAL, default=options.get(CONF_DOOR_HOLD_INTERVAL, DEFAULT_DOOR_HOLD_INTERVAL)
            ): NumberSelector(
                NumberSelectorConfig(min=1, max=10, step=0.5, mode=NumberSelectorMode.BOX, unit_of_measurement="s")
            ),
            vol.Optional(
                CONF_CONVERSATION_SECONDS, default=options.get(CONF_CONVERSATION_SECONDS, DEFAULT_CONVERSATION_SECONDS)
            ): NumberSelector(
                NumberSelectorConfig(
                    min=10, max=MAX_CONVERSATION_SECONDS, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement="s"
                )
            ),
            vol.Optional(CONF_LOG_SUBSYSTEMS, default=list(options.get(CONF_LOG_SUBSYSTEMS, []))): SelectSelector(
                SelectSelectorConfig(
                    options=[name for name in SUBSYSTEMS if name != "viper.wire"],
                    multiple=True,
                    mode=SelectSelectorMode.DROPDOWN,
                )
            ),
            vol.Optional(CONF_TRACE_MINUTES, default=options.get(CONF_TRACE_MINUTES, DEFAULT_TRACE_MINUTES)): NumberSelector(
                NumberSelectorConfig(min=1, max=240, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement="min")
            ),
            vol.Optional(CONF_TRACE_FILE, default=options.get(CONF_TRACE_FILE, False)): BooleanSelector(),
            vol.Optional(CONF_CAPTURE_DAYS, default=options.get(CONF_CAPTURE_DAYS, 0)): NumberSelector(
                NumberSelectorConfig(min=0, max=MAX_DAYS, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement="d")
            ),
            vol.Optional(CONF_CAPTURE_MAX_MB, default=options.get(CONF_CAPTURE_MAX_MB, DEFAULT_MAX_MB)): NumberSelector(
                NumberSelectorConfig(min=50, max=20000, step=50, mode=NumberSelectorMode.BOX, unit_of_measurement="MB")
            ),
            vol.Optional(
                CONF_CAPTURE_BUNDLE_HOURS, default=options.get(CONF_CAPTURE_BUNDLE_HOURS, DEFAULT_BUNDLE_HOURS)
            ): NumberSelector(
                NumberSelectorConfig(min=0, max=168, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement="h")
            ),
            vol.Optional(CONF_LIVE_TRANSCRIPT, default=options.get(CONF_LIVE_TRANSCRIPT, False)): BooleanSelector(),
            vol.Optional(
                CONF_TRANSCRIPT_STT, description={"suggested_value": options.get(CONF_TRANSCRIPT_STT)}
            ): EntitySelector(EntitySelectorConfig(domain="stt")),
            vol.Optional(CONF_TRANSCRIPT_CLOUD_OK, default=options.get(CONF_TRANSCRIPT_CLOUD_OK, False)): BooleanSelector(),
            vol.Optional(
                CONF_TRANSCRIPT_VAD_MS, default=options.get(CONF_TRANSCRIPT_VAD_MS, DEFAULT_TRANSCRIPT_VAD_MS)
            ): NumberSelector(
                NumberSelectorConfig(min=300, max=1500, step=50, mode=NumberSelectorMode.SLIDER, unit_of_measurement="ms")
            ),
            vol.Optional(CONF_TRANSCRIPT_INTERIM, default=options.get(CONF_TRANSCRIPT_INTERIM, True)): BooleanSelector(),
            vol.Optional(CONF_TRANSCRIPT_VAD, default=options.get(CONF_TRANSCRIPT_VAD, True)): BooleanSelector(),
            vol.Optional(CONF_TRANSCRIPTS, default=options.get(CONF_TRANSCRIPTS, False)): BooleanSelector(),
            vol.Optional(CONF_CALL_TRANSCRIPTS, default=options.get(CONF_CALL_TRANSCRIPTS, False)): BooleanSelector(),
            vol.Optional(
                CONF_TRANSCRIPT_DAYS, default=options.get(CONF_TRANSCRIPT_DAYS, DEFAULT_TRANSCRIPT_DAYS)
            ): NumberSelector(NumberSelectorConfig(min=1, max=365, step=1, mode=NumberSelectorMode.BOX)),
            vol.Optional(
                CONF_SPEAKER_ID_URL, description={"suggested_value": options.get(CONF_SPEAKER_ID_URL, "")}
            ): TextSelector(),
            vol.Optional(CONF_SPEAK_AUTO_ANSWER, default=options.get(CONF_SPEAK_AUTO_ANSWER, True)): BooleanSelector(),
            vol.Optional(CONF_TALK_GAIN, default=min(options.get(CONF_TALK_GAIN, DEFAULT_TALK_GAIN), 200)): NumberSelector(
                NumberSelectorConfig(min=0, max=200, step=5, mode=NumberSelectorMode.SLIDER, unit_of_measurement="%")
            ),
            vol.Optional(CONF_SNAPSHOT_ON_RING, default=options.get(CONF_SNAPSHOT_ON_RING, False)): BooleanSelector(),
            vol.Optional(CONF_RECORD_ON_RING, default=options.get(CONF_RECORD_ON_RING, False)): BooleanSelector(),
            vol.Optional(
                CONF_RECORD_SECONDS, default=options.get(CONF_RECORD_SECONDS, DEFAULT_RECORD_SECONDS)
            ): NumberSelector(NumberSelectorConfig(min=5, max=120, step=1, mode=NumberSelectorMode.BOX)),
            vol.Optional(
                CONF_RECORD_PATH, default=options.get(CONF_RECORD_PATH) or default_record_path(self.hass)
            ): TextSelector(),
            vol.Optional(CONF_MONITOR_MODE, default=options.get(CONF_MONITOR_MODE, MODE_AUTO)): SelectSelector(
                SelectSelectorConfig(
                    options=[MODE_AUTO, MODE_BUILDING, MODE_KIT],
                    mode=SelectSelectorMode.DROPDOWN,
                    translation_key=CONF_MONITOR_MODE,
                )
            ),
            vol.Optional(CONF_LIVE_VIEW, default=options.get(CONF_LIVE_VIEW, False)): BooleanSelector(),
            vol.Optional(
                CONF_LIVE_VIEW_SECONDS, default=options.get(CONF_LIVE_VIEW_SECONDS, DEFAULT_LIVE_VIEW_SECONDS)
            ): NumberSelector(
                NumberSelectorConfig(
                    min=MIN_LIVE_VIEW_SECONDS,
                    max=MAX_LIVE_VIEW_SECONDS,
                    step=1,
                    mode=NumberSelectorMode.BOX,
                    unit_of_measurement="s",
                )
            ),
            vol.Optional(CONF_VIDEO_SIZE, default=video_size(options)): SelectSelector(
                SelectSelectorConfig(options=VIDEO_SIZES, mode=SelectSelectorMode.DROPDOWN)
            ),
            vol.Optional(CONF_VIDEO_FPS, default=options.get(CONF_VIDEO_FPS, DEFAULT_VIDEO_FPS)): NumberSelector(
                NumberSelectorConfig(min=1, max=30, step=1, mode=NumberSelectorMode.BOX)
            ),
            vol.Optional(CONF_VIDEO_BITRATE, default=options.get(CONF_VIDEO_BITRATE, "auto")): SelectSelector(
                SelectSelectorConfig(options=VIDEO_BITRATES, mode=SelectSelectorMode.DROPDOWN)
            ),
            vol.Optional(CONF_VIDEO_KEY_SECONDS, default=options.get(CONF_VIDEO_KEY_SECONDS, 0)): NumberSelector(
                NumberSelectorConfig(
                    min=0, max=MAX_VIDEO_KEY_SECONDS, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement="s"
                )
            ),
            vol.Optional(CONF_CALL_COOLDOWN, default=options.get(CONF_CALL_COOLDOWN, DEFAULT_CALL_COOLDOWN)): NumberSelector(
                NumberSelectorConfig(
                    min=0, max=MAX_CALL_COOLDOWN, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement="s"
                )
            ),
            vol.Optional(
                CONF_CALL_COOLDOWN_MIN, default=options.get(CONF_CALL_COOLDOWN_MIN, DEFAULT_CALL_COOLDOWN_MIN)
            ): NumberSelector(
                NumberSelectorConfig(
                    min=0, max=MAX_CALL_COOLDOWN, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement="s"
                )
            ),
            vol.Optional(CONF_LIVE_VIEW_SOUND, default=options.get(CONF_LIVE_VIEW_SOUND, True)): BooleanSelector(),
            vol.Optional(CONF_CALL_BUDGET, default=options.get(CONF_CALL_BUDGET, DEFAULT_CALL_BUDGET)): NumberSelector(
                NumberSelectorConfig(
                    min=MIN_CALL_BUDGET,
                    max=MAX_CALL_BUDGET,
                    step=1,
                    mode=NumberSelectorMode.BOX,
                    unit_of_measurement="s",
                )
            ),
            vol.Optional(CONF_PROBE_INTERVAL, default=options.get(CONF_PROBE_INTERVAL, int(PROBE_INTERVAL))): NumberSelector(
                NumberSelectorConfig(
                    min=MIN_PROBE_INTERVAL,
                    max=MAX_PROBE_INTERVAL,
                    step=1,
                    mode=NumberSelectorMode.BOX,
                    unit_of_measurement="s",
                )
            ),
            vol.Optional(
                CONF_KEEPALIVE_INTERVAL, description={"suggested_value": options.get(CONF_KEEPALIVE_INTERVAL)}
            ): NumberSelector(
                NumberSelectorConfig(
                    min=MIN_KEEPALIVE_INTERVAL,
                    max=MAX_KEEPALIVE_INTERVAL,
                    step=1,
                    mode=NumberSelectorMode.BOX,
                    unit_of_measurement="s",
                )
            ),
            vol.Optional(CONF_RECONNECT_MAX, description={"suggested_value": options.get(CONF_RECONNECT_MAX)}): NumberSelector(
                NumberSelectorConfig(
                    min=MIN_RECONNECT_MAX,
                    max=MAX_RECONNECT_MAX,
                    step=1,
                    mode=NumberSelectorMode.BOX,
                    unit_of_measurement="s",
                )
            ),
            vol.Optional(CONF_EXPERIMENT, default=options.get(CONF_EXPERIMENT, "")): TextSelector(),
        }
