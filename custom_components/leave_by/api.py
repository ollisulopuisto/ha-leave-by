"""Async client for the Digitransit geocoding and journey planning APIs."""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any

from aiohttp import ClientTimeout

from .const import (
    DIGITRANSIT_GEOCODE_URL,
    DIGITRANSIT_ROUTE_URL_TEMPLATE,
    ERROR_ADDRESS_NOT_FOUND,
    ERROR_API_ERROR,
    ERROR_NO_ROUTE,
)
from .logic import parse_itinerary_result

GEOCODE_TIMEOUT = ClientTimeout(total=15)
ROUTE_TIMEOUT = ClientTimeout(total=20)


class DigitransitError(Exception):
    """Base exception for Digitransit API errors."""


class DigitransitAuthError(DigitransitError):
    """Raised when the Digitransit subscription key is rejected."""


class DigitransitClient:
    """Thin aiohttp-based client for Digitransit v1 geocoding and v2 routing."""

    def __init__(self, session: Any, api_key: str) -> None:
        self._session = session
        self._api_key = api_key

    @property
    def _headers(self) -> dict[str, str]:
        return {"digitransit-subscription-key": self._api_key}

    async def async_validate_key(self, lat: float = 60.1699, lon: float = 24.9384) -> None:
        """Perform a lightweight geocoding call to verify API key validity."""
        await self.async_geocode("Helsinki", lat=lat, lon=lon)

    async def async_geocode(
        self,
        address: str,
        lat: float,
        lon: float,
    ) -> tuple[float, float] | None:
        """Resolve an address to (lat, lon) biased toward the given home point."""
        params = {
            "text": address.replace("\n", ", ").strip(),
            "size": "1",
            "boundary.country": "FIN",
            "focus.point.lat": str(lat),
            "focus.point.lon": str(lon),
        }
        try:
            async with self._session.get(
                DIGITRANSIT_GEOCODE_URL,
                params=params,
                headers=self._headers,
                timeout=GEOCODE_TIMEOUT,
            ) as resp:
                if resp.status in (401, 403):
                    raise DigitransitAuthError(f"Digitransit auth failed ({resp.status})")
                if resp.status >= 400:
                    raise DigitransitError(f"Geocoding HTTP {resp.status}")
                data = await resp.json()
        except DigitransitError:
            raise
        except Exception as err:
            raise DigitransitError(f"Geocoding request failed: {type(err).__name__}") from err

        features = data.get("features") or []
        if not features:
            return None
        coords = features[0].get("geometry", {}).get("coordinates") or []
        if len(coords) < 2:
            return None
        dest_lon, dest_lat = float(coords[0]), float(coords[1])
        return dest_lat, dest_lon

    async def async_route(
        self,
        router: str,
        mode: str,
        lat1: float,
        lon1: float,
        lat2: float,
        lon2: float,
        date_str: str,
        time_str: str,
    ) -> dict[str, Any]:
        """Query Digitransit OTP v2 for a transit or bicycle itinerary arriving by date/time."""
        modes = "{mode: WALK}, {mode: TRANSIT}" if mode == "TRANSIT" else "{mode: BICYCLE}"
        query = (
            "{ plan("
            f"from: {{lat: {lat1}, lon: {lon1}}}, "
            f"to: {{lat: {lat2}, lon: {lon2}}}, "
            f'date: "{date_str}", time: "{time_str}", '
            f"arriveBy: true, transportModes: [{modes}], numItineraries: 1"
            ") { itineraries { duration start end "
            "legs { mode from { name } start { scheduledTime } route { shortName } } } } }"
        )
        url = DIGITRANSIT_ROUTE_URL_TEMPLATE.format(router=router)
        try:
            async with self._session.post(
                url,
                json={"query": query},
                headers=self._headers,
                timeout=ROUTE_TIMEOUT,
            ) as resp:
                if resp.status in (401, 403):
                    raise DigitransitAuthError(f"Digitransit auth failed ({resp.status})")
                if resp.status >= 400:
                    raise DigitransitError(f"Routing HTTP {resp.status}")
                return await resp.json()
        except DigitransitError:
            raise
        except Exception as err:
            raise DigitransitError(f"Routing request failed: {type(err).__name__}") from err

    async def async_travel_time(
        self,
        address: str,
        arrival_local: datetime,
        home_lat: float,
        home_lon: float,
        prefer: str = "auto",
        router: str = "hsl",
        bike_factor: float = 1.0,
    ) -> dict[str, Any]:
        """Geocode address and fetch transit + bike travel times concurrently."""
        try:
            coords = await self.async_geocode(address, lat=home_lat, lon=home_lon)
        except DigitransitError:
            return {"error": ERROR_API_ERROR}

        if coords is None:
            return {"error": ERROR_ADDRESS_NOT_FOUND}

        dest_lat, dest_lon = coords
        date_str = arrival_local.strftime("%Y-%m-%d")
        time_str = arrival_local.strftime("%H:%M:%S")

        transit_res, bike_res = await asyncio.gather(
            self.async_route(
                router, "TRANSIT", home_lat, home_lon, dest_lat, dest_lon, date_str, time_str
            ),
            self.async_route(
                router, "BICYCLE", home_lat, home_lon, dest_lat, dest_lon, date_str, time_str
            ),
            return_exceptions=True,
        )

        transit_data = None if isinstance(transit_res, BaseException) else transit_res
        bike_data = None if isinstance(bike_res, BaseException) else bike_res

        transit_err = isinstance(transit_res, DigitransitError)
        bike_err = isinstance(bike_res, DigitransitError)
        if transit_err and bike_err:
            return {"error": ERROR_API_ERROR, "dest_lat": dest_lat, "dest_lon": dest_lon}

        result = parse_itinerary_result(
            arrival_local=arrival_local,
            transit_response=transit_data,
            bike_response=bike_data,
            prefer=prefer,
            dest_lat=dest_lat,
            dest_lon=dest_lon,
            bike_factor=bike_factor,
        )
        if result.get("error") == ERROR_NO_ROUTE and (transit_err or bike_err):
            return {"error": ERROR_API_ERROR, "dest_lat": dest_lat, "dest_lon": dest_lon}
        return result
