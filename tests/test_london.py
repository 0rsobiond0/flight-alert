from datetime import date, datetime, timezone
from decimal import Decimal

from flight_alert.config import Settings
from flight_alert.models import FlightLeg, FlightOffer
from flight_alert.search import combine_one_way


LONDON_AIRPORTS = {"STN", "LGW", "LHR", "LTN", "LCY"}


def make_one_way(origin, destination, dep_date, price="40"):
    dep = datetime(dep_date.year, dep_date.month, dep_date.day, 10, tzinfo=timezone.utc)
    leg = FlightLeg(origin, destination, dep, dep.replace(hour=12), "FR", "1", Decimal(price), "small", f"https://x/{origin}-{destination}", "fixture", dep, True)
    return FlightOffer((leg,), 1, 2, Decimal(price), "separate_one_way", "fixture", dep, f"https://x/{origin}-{destination}")


def test_london_outbound_must_be_before_july_3():
    outbound_ok   = make_one_way("STN", "BCN", date(2027, 7, 2))
    outbound_late = make_one_way("STN", "BCN", date(2027, 7, 4))
    inbound       = make_one_way("BCN", "STN", date(2027, 7, 5))

    ok   = combine_one_way([outbound_ok],   [inbound], 2, 4, outbound_before=date(2027, 7, 3), inbound_after=date(2027, 7, 3))
    late = combine_one_way([outbound_late], [inbound], 2, 4, outbound_before=date(2027, 7, 3), inbound_after=date(2027, 7, 3))

    assert len(ok) == 1
    assert len(late) == 0


def test_london_inbound_must_be_after_july_3():
    outbound      = make_one_way("STN", "BCN", date(2027, 7, 1))
    inbound_early = make_one_way("BCN", "STN", date(2027, 7, 2))
    inbound_ok    = make_one_way("BCN", "STN", date(2027, 7, 4))

    early = combine_one_way([outbound], [inbound_early], 2, 4, outbound_before=date(2027, 7, 3), inbound_after=date(2027, 7, 3))
    ok    = combine_one_way([outbound], [inbound_ok],    2, 4, outbound_before=date(2027, 7, 3), inbound_after=date(2027, 7, 3))

    assert len(early) == 0
    assert len(ok) == 1


def test_london_settings_parsed():
    settings = Settings.from_env({
        "DRY_RUN": "true",
        "ORIGINS": "MXP,BGY,LIN,STN,LGW,LHR,LTN,LCY",
        "SEARCH_UNTIL": "2027-07-31",
        "LONDON_OUTBOUND_BEFORE": "2027-07-03",
        "LONDON_INBOUND_AFTER": "2027-07-03",
    })
    assert settings.london_outbound_before == date(2027, 7, 3)
    assert settings.london_inbound_after   == date(2027, 7, 3)
    assert set(settings.london_origins) == LONDON_AIRPORTS
    assert set(settings.milan_origins)  == {"MXP", "BGY", "LIN"}


def test_london_always_sends_cheapest_no_price_cap():
    """Londra invia sempre la coppia più economica, senza soglia di 100 €."""
    settings = Settings.from_env({
        "DRY_RUN": "true",
        "ORIGINS": "STN,LGW,LHR,LTN,LCY",
        "SEARCH_UNTIL": "2027-07-31",
        "LONDON_OUTBOUND_BEFORE": "2027-07-03",
        "LONDON_INBOUND_AFTER": "2027-07-03",
    })
    # nessun MAX_TOTAL_EUR applicato alle origini londinesi
    assert settings.london_no_price_cap is True
