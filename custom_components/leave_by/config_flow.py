"""Config flow and options flow for the Leave-by integration."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    ActionSelector,
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import DigitransitAuthError, DigitransitClient, DigitransitError
from .const import (
    CONF_ALWAYS_BIKE_ENTITY,
    CONF_ALWAYS_BIKE_KEYWORDS,
    CONF_API_KEY,
    CONF_BUFFER_ENTITY,
    CONF_BUFFER_MIN,
    CONF_CALENDARS,
    CONF_EXCLUDE_EXACT,
    CONF_EXCLUDE_KEYWORDS,
    CONF_HORIZON_ENTITY,
    CONF_HORIZON_MIN,
    CONF_IGNORE_ENTITY,
    CONF_IGNORE_LOCATIONS,
    CONF_LANGUAGE,
    CONF_NEVER_BIKE_ENTITY,
    CONF_NEVER_BIKE_KEYWORDS,
    CONF_NOTIFY_SERVICE,
    CONF_PERSON,
    CONF_PHONE_LEAD_ENTITY,
    CONF_PHONE_LEAD_MIN,
    CONF_REQUIRE_HOME,
    CONF_ROUTER,
    CONF_SPEECH_ACTION,
    CONF_SPEECH_LEAD_ENTITY,
    CONF_SPEECH_LEAD_MIN,
    CONF_TAG_BIKE,
    CONF_TAG_TRANSIT,
    DEFAULT_BUFFER_MIN,
    DEFAULT_HORIZON_MIN,
    DEFAULT_IGNORE_LOCATIONS,
    DEFAULT_LANGUAGE,
    DEFAULT_NAME,
    DEFAULT_PHONE_LEAD_MIN,
    DEFAULT_REQUIRE_HOME,
    DEFAULT_ROUTER,
    DEFAULT_SPEECH_LEAD_MIN,
    DEFAULT_TAG_BIKE,
    DEFAULT_TAG_TRANSIT,
    DIGITRANSIT_DEVELOPER_URL,
    DOMAIN,
    LANGUAGE_OPTIONS,
    ROUTER_OPTIONS,
)
from .scheduler import get_home_coordinates


def _number_selector(min_val: int, max_val: int) -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(
            min=min_val,
            max=max_val,
            step=1,
            mode=NumberSelectorMode.BOX,
            unit_of_measurement="min",
        )
    )


def _optional_number_entity(key: str, current: dict[str, Any]) -> tuple[Any, Any]:
    val = current.get(key)
    marker = vol.Optional(key, default=val) if val else vol.Optional(key)
    selector = EntitySelector(EntitySelectorConfig(domain=["input_number", "number"]))
    return marker, selector


def _optional_text_entity(key: str, current: dict[str, Any]) -> tuple[Any, Any]:
    val = current.get(key)
    marker = vol.Optional(key, default=val) if val else vol.Optional(key)
    selector = EntitySelector(EntitySelectorConfig(domain=["input_text"]))
    return marker, selector


def _build_notifications_schema(current: dict[str, Any], include_person: bool) -> vol.Schema:
    fields: dict[Any, Any] = {}
    if include_person:
        person_val = current.get(CONF_PERSON)
        fields[
            vol.Optional(CONF_PERSON, default=person_val)
            if person_val
            else vol.Optional(CONF_PERSON)
        ] = EntitySelector(EntitySelectorConfig(domain="person"))
        fields[
            vol.Optional(
                CONF_REQUIRE_HOME, default=current.get(CONF_REQUIRE_HOME, DEFAULT_REQUIRE_HOME)
            )
        ] = BooleanSelector()

    fields[
        vol.Optional(CONF_NOTIFY_SERVICE, default=str(current.get(CONF_NOTIFY_SERVICE) or ""))
    ] = TextSelector()
    fields[
        vol.Optional(
            CONF_PHONE_LEAD_MIN,
            default=int(current.get(CONF_PHONE_LEAD_MIN, DEFAULT_PHONE_LEAD_MIN)),
        )
    ] = _number_selector(0, 120)
    fields[vol.Optional(CONF_SPEECH_ACTION, default=current.get(CONF_SPEECH_ACTION) or [])] = (
        ActionSelector()
    )
    fields[
        vol.Optional(
            CONF_SPEECH_LEAD_MIN,
            default=int(current.get(CONF_SPEECH_LEAD_MIN, DEFAULT_SPEECH_LEAD_MIN)),
        )
    ] = _number_selector(0, 120)
    fields[
        vol.Optional(
            CONF_BUFFER_MIN,
            default=int(current.get(CONF_BUFFER_MIN, DEFAULT_BUFFER_MIN)),
        )
    ] = _number_selector(0, 120)
    fields[
        vol.Optional(
            CONF_HORIZON_MIN,
            default=int(current.get(CONF_HORIZON_MIN, DEFAULT_HORIZON_MIN)),
        )
    ] = _number_selector(15, 360)
    return vol.Schema(fields)


async def _async_test_api_key(hass: Any, api_key: str) -> str | None:
    """Validate a Digitransit API key, returning an error key or None on success."""
    session = async_get_clientsession(hass)
    client = DigitransitClient(session=session, api_key=api_key)
    coords = get_home_coordinates(hass)
    try:
        if coords is not None:
            await client.async_validate_key(lat=coords[0], lon=coords[1])
        else:
            await client.async_validate_key()
    except DigitransitAuthError:
        return "invalid_auth"
    except DigitransitError:
        return "cannot_connect"
    return None


class LeaveByConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the initial setup flow for Leave-by."""

    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Create the options flow."""
        return LeaveByOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Step 1: Digitransit API key, router, language, and calendars."""
        errors: dict[str, str] = {}

        if user_input is not None:
            api_key = str(user_input[CONF_API_KEY]).strip()
            error = await _async_test_api_key(self.hass, api_key)
            if error:
                errors["base"] = error
            else:
                self._data = {
                    CONF_NAME: str(user_input.get(CONF_NAME) or DEFAULT_NAME).strip()
                    or DEFAULT_NAME,
                    CONF_API_KEY: api_key,
                    CONF_ROUTER: user_input[CONF_ROUTER],
                    CONF_LANGUAGE: user_input[CONF_LANGUAGE],
                    CONF_CALENDARS: list(user_input.get(CONF_CALENDARS) or []),
                }
                return await self.async_step_notifications()

        schema = vol.Schema(
            {
                vol.Optional(CONF_NAME, default=DEFAULT_NAME): TextSelector(),
                vol.Required(CONF_API_KEY): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
                vol.Required(CONF_ROUTER, default=DEFAULT_ROUTER): SelectSelector(
                    SelectSelectorConfig(
                        options=ROUTER_OPTIONS,
                        mode=SelectSelectorMode.DROPDOWN,
                        translation_key="router",
                    )
                ),
                vol.Required(CONF_LANGUAGE, default=DEFAULT_LANGUAGE): SelectSelector(
                    SelectSelectorConfig(
                        options=LANGUAGE_OPTIONS,
                        mode=SelectSelectorMode.DROPDOWN,
                        translation_key="language",
                    )
                ),
                vol.Required(CONF_CALENDARS, default=[]): EntitySelector(
                    EntitySelectorConfig(domain="calendar", multiple=True)
                ),
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=schema,
            errors=errors,
            description_placeholders={"developer_url": DIGITRANSIT_DEVELOPER_URL},
        )

    async def async_step_notifications(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step 2: Person presence, phone notification, announcement, and lead times."""
        if user_input is not None:
            data = {
                **self._data,
                CONF_PERSON: str(user_input.get(CONF_PERSON) or ""),
                CONF_REQUIRE_HOME: bool(user_input.get(CONF_REQUIRE_HOME, DEFAULT_REQUIRE_HOME)),
                CONF_NOTIFY_SERVICE: str(user_input.get(CONF_NOTIFY_SERVICE) or "").strip(),
                CONF_PHONE_LEAD_MIN: int(
                    user_input.get(CONF_PHONE_LEAD_MIN, DEFAULT_PHONE_LEAD_MIN)
                ),
                CONF_SPEECH_ACTION: list(user_input.get(CONF_SPEECH_ACTION) or []),
                CONF_SPEECH_LEAD_MIN: int(
                    user_input.get(CONF_SPEECH_LEAD_MIN, DEFAULT_SPEECH_LEAD_MIN)
                ),
                CONF_BUFFER_MIN: int(user_input.get(CONF_BUFFER_MIN, DEFAULT_BUFFER_MIN)),
                CONF_HORIZON_MIN: int(user_input.get(CONF_HORIZON_MIN, DEFAULT_HORIZON_MIN)),
            }
            title = data.pop(CONF_NAME, DEFAULT_NAME)
            return self.async_create_entry(title=title, data=data)

        schema = _build_notifications_schema(self._data, include_person=True)
        return self.async_show_form(step_id="notifications", data_schema=schema)


class LeaveByOptionsFlow(OptionsFlow):
    """Handle options changes for Leave-by."""

    def _current(self) -> dict[str, Any]:
        return {**self.config_entry.data, **self.config_entry.options}

    def _save_step_options(self, updates: dict[str, Any]) -> ConfigFlowResult:
        new_options = {**self.config_entry.options, **updates}
        return self.async_create_entry(data=new_options)

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show the options menu."""
        return self.async_show_menu(
            step_id="init",
            menu_options=["general", "notifications", "filters", "helpers", "api_key"],
        )

    async def async_step_general(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit router, language, calendars, and presence."""
        current = self._current()
        if user_input is not None:
            return self._save_step_options(
                {
                    CONF_ROUTER: user_input[CONF_ROUTER],
                    CONF_LANGUAGE: user_input[CONF_LANGUAGE],
                    CONF_CALENDARS: list(user_input.get(CONF_CALENDARS) or []),
                    CONF_PERSON: str(user_input.get(CONF_PERSON) or ""),
                    CONF_REQUIRE_HOME: bool(
                        user_input.get(CONF_REQUIRE_HOME, DEFAULT_REQUIRE_HOME)
                    ),
                }
            )

        person_val = current.get(CONF_PERSON)
        schema = vol.Schema(
            {
                vol.Required(CONF_ROUTER, default=current.get(CONF_ROUTER, DEFAULT_ROUTER)): (
                    SelectSelector(
                        SelectSelectorConfig(
                            options=ROUTER_OPTIONS,
                            mode=SelectSelectorMode.DROPDOWN,
                            translation_key="router",
                        )
                    )
                ),
                vol.Required(
                    CONF_LANGUAGE, default=current.get(CONF_LANGUAGE, DEFAULT_LANGUAGE)
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=LANGUAGE_OPTIONS,
                        mode=SelectSelectorMode.DROPDOWN,
                        translation_key="language",
                    )
                ),
                vol.Required(
                    CONF_CALENDARS, default=list(current.get(CONF_CALENDARS) or [])
                ): EntitySelector(EntitySelectorConfig(domain="calendar", multiple=True)),
                (
                    vol.Optional(CONF_PERSON, default=person_val)
                    if person_val
                    else vol.Optional(CONF_PERSON)
                ): EntitySelector(EntitySelectorConfig(domain="person")),
                vol.Optional(
                    CONF_REQUIRE_HOME,
                    default=bool(current.get(CONF_REQUIRE_HOME, DEFAULT_REQUIRE_HOME)),
                ): BooleanSelector(),
            }
        )
        return self.async_show_form(step_id="general", data_schema=schema)

    async def async_step_notifications(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit phone notification, speech announcement, lead times, buffer, and horizon."""
        current = self._current()
        if user_input is not None:
            return self._save_step_options(
                {
                    CONF_NOTIFY_SERVICE: str(user_input.get(CONF_NOTIFY_SERVICE) or "").strip(),
                    CONF_PHONE_LEAD_MIN: int(
                        user_input.get(CONF_PHONE_LEAD_MIN, DEFAULT_PHONE_LEAD_MIN)
                    ),
                    CONF_SPEECH_ACTION: list(user_input.get(CONF_SPEECH_ACTION) or []),
                    CONF_SPEECH_LEAD_MIN: int(
                        user_input.get(CONF_SPEECH_LEAD_MIN, DEFAULT_SPEECH_LEAD_MIN)
                    ),
                    CONF_BUFFER_MIN: int(user_input.get(CONF_BUFFER_MIN, DEFAULT_BUFFER_MIN)),
                    CONF_HORIZON_MIN: int(user_input.get(CONF_HORIZON_MIN, DEFAULT_HORIZON_MIN)),
                }
            )

        schema = _build_notifications_schema(current, include_person=False)
        return self.async_show_form(step_id="notifications", data_schema=schema)

    async def async_step_filters(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit ignore/skip/bike keywords and event tags."""
        current = self._current()
        if user_input is not None:
            return self._save_step_options(
                {
                    CONF_IGNORE_LOCATIONS: str(user_input.get(CONF_IGNORE_LOCATIONS) or ""),
                    CONF_EXCLUDE_KEYWORDS: str(user_input.get(CONF_EXCLUDE_KEYWORDS) or ""),
                    CONF_EXCLUDE_EXACT: str(user_input.get(CONF_EXCLUDE_EXACT) or ""),
                    CONF_ALWAYS_BIKE_KEYWORDS: str(user_input.get(CONF_ALWAYS_BIKE_KEYWORDS) or ""),
                    CONF_NEVER_BIKE_KEYWORDS: str(user_input.get(CONF_NEVER_BIKE_KEYWORDS) or ""),
                    CONF_TAG_BIKE: str(user_input.get(CONF_TAG_BIKE) or ""),
                    CONF_TAG_TRANSIT: str(user_input.get(CONF_TAG_TRANSIT) or ""),
                }
            )

        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_IGNORE_LOCATIONS,
                    default=str(current.get(CONF_IGNORE_LOCATIONS, DEFAULT_IGNORE_LOCATIONS)),
                ): TextSelector(),
                vol.Optional(
                    CONF_EXCLUDE_KEYWORDS,
                    default=str(current.get(CONF_EXCLUDE_KEYWORDS) or ""),
                ): TextSelector(),
                vol.Optional(
                    CONF_EXCLUDE_EXACT,
                    default=str(current.get(CONF_EXCLUDE_EXACT) or ""),
                ): TextSelector(),
                vol.Optional(
                    CONF_ALWAYS_BIKE_KEYWORDS,
                    default=str(current.get(CONF_ALWAYS_BIKE_KEYWORDS) or ""),
                ): TextSelector(),
                vol.Optional(
                    CONF_NEVER_BIKE_KEYWORDS,
                    default=str(current.get(CONF_NEVER_BIKE_KEYWORDS) or ""),
                ): TextSelector(),
                vol.Optional(
                    CONF_TAG_BIKE,
                    default=str(current.get(CONF_TAG_BIKE, DEFAULT_TAG_BIKE)),
                ): TextSelector(),
                vol.Optional(
                    CONF_TAG_TRANSIT,
                    default=str(current.get(CONF_TAG_TRANSIT, DEFAULT_TAG_TRANSIT)),
                ): TextSelector(),
            }
        )
        return self.async_show_form(step_id="filters", data_schema=schema)

    async def async_step_helpers(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit optional helper entities that override fixed values from a dashboard."""
        current = self._current()
        if user_input is not None:
            return self._save_step_options(
                {
                    CONF_PHONE_LEAD_ENTITY: str(user_input.get(CONF_PHONE_LEAD_ENTITY) or ""),
                    CONF_SPEECH_LEAD_ENTITY: str(user_input.get(CONF_SPEECH_LEAD_ENTITY) or ""),
                    CONF_BUFFER_ENTITY: str(user_input.get(CONF_BUFFER_ENTITY) or ""),
                    CONF_HORIZON_ENTITY: str(user_input.get(CONF_HORIZON_ENTITY) or ""),
                    CONF_IGNORE_ENTITY: str(user_input.get(CONF_IGNORE_ENTITY) or ""),
                    CONF_ALWAYS_BIKE_ENTITY: str(user_input.get(CONF_ALWAYS_BIKE_ENTITY) or ""),
                    CONF_NEVER_BIKE_ENTITY: str(user_input.get(CONF_NEVER_BIKE_ENTITY) or ""),
                }
            )

        schema = vol.Schema(
            dict(
                [
                    _optional_number_entity(CONF_PHONE_LEAD_ENTITY, current),
                    _optional_number_entity(CONF_SPEECH_LEAD_ENTITY, current),
                    _optional_number_entity(CONF_BUFFER_ENTITY, current),
                    _optional_number_entity(CONF_HORIZON_ENTITY, current),
                    _optional_text_entity(CONF_IGNORE_ENTITY, current),
                    _optional_text_entity(CONF_ALWAYS_BIKE_ENTITY, current),
                    _optional_text_entity(CONF_NEVER_BIKE_ENTITY, current),
                ]
            )
        )
        return self.async_show_form(step_id="helpers", data_schema=schema)

    async def async_step_api_key(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Update and verify the Digitransit API key."""
        errors: dict[str, str] = {}
        if user_input is not None:
            api_key = str(user_input[CONF_API_KEY]).strip()
            error = await _async_test_api_key(self.hass, api_key)
            if error:
                errors["base"] = error
            else:
                self.hass.config_entries.async_update_entry(
                    self.config_entry,
                    data={**self.config_entry.data, CONF_API_KEY: api_key},
                )
                return self.async_create_entry(data=dict(self.config_entry.options))

        schema = vol.Schema(
            {
                vol.Required(CONF_API_KEY): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
            }
        )
        return self.async_show_form(step_id="api_key", data_schema=schema, errors=errors)
