from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Sequence

from flight_alert.config import Settings
from flight_alert.models import FlightLeg, FlightOffer
from flight_alert.providers.base import FlightProvider


@dataclass(frozen=True)
class SearchReport:
    offers: list[FlightOffer]
    destinations_checked: int
    queries_completed: int
    queries_skipped: int
    provider_errors: list[str]


def filter_round_trip_offers(offers: Sequence[FlightOffer], requested_nights: int, passengers: int) -> list[FlightOffer]:
    return [
        offer for offer in offers
        if offer.offer_type == "round_trip"
        and len(offer.legs) == 2
        and offer.nights == requested_nights
        and offer.passengers == passengers
    ]


def combine_one_way(
    outbound: Sequence[FlightOffer],
    inbound: Sequence[FlightOffer],
    min_nights: int,
    max_nights: int,
    passengers: int = 2,
    outbound_before: date | None = None,
    inbound_after: date | None = None,
) -> list[FlightOffer]:
    combined: list[FlightOffer] = []
    for out in outbound:
        if len(out.legs) != 1:
            continue
        out_leg = out.legs[0]
        if outbound_before and out_leg.departure.date() >= outbound_before:
            continue
        for back in inbound:
            if len(back.legs) != 1:
                continue
            back_leg = back.legs[0]
            if inbound_after and back_leg.departure.date() <= inbound_after:
                continue
            nights = (back_leg.departure.date() - out_leg.departure.date()).days
            if (
                out_leg.destination != back_leg.origin
                or out_leg.origin != back_leg.destination
                or not min_nights <= nights <= max_nights
                or out.passengers != passengers
                or back.passengers != passengers
                or back_leg.departure <= out_leg.arrival
            ):
                continue
            combined.append(
                FlightOffer(
                    legs=(out_leg, back_leg),
                    nights=nights,
                    passengers=min(out.passengers, back.passengers),
                    total_mandatory_eur=(out.total_mandatory_eur + back.total_mandatory_eur).quantize(Decimal("0.01")),
                    offer_type="separate_one_way",
                    source=f"{out.source}+{back.source}",
                    retrieved_at=max(out.retrieved_at, back.retrieved_at),
                    booking_url=f"{out.booking_url or out_leg.booking_url}\n{back.booking_url or back_leg.booking_url}",
                    verification_note="separate tickets; verify each booking independently",
                )
            )
    return combined


class SearchEngine:
    def __init__(self, provider: FlightProvider, settings: Settings):
        self.provider = provider
        self.settings = settings

    def run_cycle(self) -> SearchReport:
        destinations = self.provider.destinations(self.settings.origins)
        offers: list[FlightOffer] = []
        errors: list[str] = []
        completed = 0
        skipped = 0
        start = date.today()
        end = self.settings.search_until
        query_cache: dict[tuple[str, str, int], list[FlightOffer]] = {}

        def query(origin: str, destination: str, nights: int) -> list[FlightOffer]:
            key = (origin, destination, nights)
            if key not in query_cache:
                query_cache[key] = self.provider.search(
                    origin, destination, start, end, nights, self.settings.passengers
                )
            return query_cache[key]

        london_origins = set(self.settings.london_origins)

        # --- Ricerca standard: origini non londinesi, soglia 100 € ---
        for destination in destinations:
            for origin in self.settings.origins:
                if origin in london_origins:
                    continue
                for nights in range(self.settings.min_nights, self.settings.max_nights + 1):
                    try:
                        direct = query(origin, destination, nights)
                        completed += 1
                        offers.extend(
                            offer for offer in filter_round_trip_offers(direct, nights, self.settings.passengers)
                            if offer.total_mandatory_eur <= self.settings.max_total_eur
                        )
                        outbound = query(origin, destination, 1)
                        inbound = query(destination, origin, 1)
                        completed += 2
                        offers.extend(
                            offer
                            for offer in combine_one_way(
                                outbound, inbound,
                                self.settings.min_nights, self.settings.max_nights,
                                self.settings.passengers,
                            )
                            if offer.nights == nights and offer.total_mandatory_eur <= self.settings.max_total_eur
                        )
                    except Exception as exc:
                        errors.append(f"{self.provider.name}:{origin}->{destination}:{exc}")
                        skipped += 1

        # --- Ricerca Londra: andata entro outbound_before, ritorno dopo inbound_after ---
        # Nessuna soglia di prezzo: invia sempre la combinazione più economica per destinazione.
        if london_origins and self.settings.london_outbound_before:
            london_best: dict[str, FlightOffer] = {}
            outbound_before = self.settings.london_outbound_before
            inbound_after = self.settings.london_inbound_after
            for destination in destinations:
                for origin in london_origins:
                    try:
                        outbound = query(origin, destination, 1)
                        inbound = query(destination, origin, 1)
                        completed += 2
                        candidates = combine_one_way(
                            outbound, inbound,
                            self.settings.min_nights, self.settings.max_nights,
                            self.settings.passengers,
                            outbound_before=outbound_before,
                            inbound_after=inbound_after,
                        )
                        for offer in candidates:
                            key = f"{origin}:{destination}"
                            if key not in london_best or offer.total_mandatory_eur < london_best[key].total_mandatory_eur:
                                london_best[key] = offer
                    except Exception as exc:
                        errors.append(f"{self.provider.name}:LON:{origin}->{destination}:{exc}")
                        skipped += 1
            offers.extend(london_best.values())

        return SearchReport(offers, len(destinations), completed, skipped, errors)
