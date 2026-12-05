from multidict import MultiDict

from harp_apps.dashboard.filters import TransactionEndpointFacet, TransactionFlagFacet, TransactionTpdexFacet
from harp_apps.dashboard.filters.sidebar import choices_filter, min_max_filter


def test_choices_filter_reports_requested_values_and_counts():
    payload = choices_filter(
        TransactionEndpointFacet(), MultiDict({"endpoint": "foo"}), meta={"foo": {"count": 2}, "bar": {"count": 1}}
    )

    assert payload["current"] == ["foo"]
    assert sorted(payload["values"], key=lambda v: v["name"]) == [
        {"name": "bar", "count": 1},
        {"name": "foo", "count": 2},
    ]


def test_non_exhaustive_choices_filter_names_its_fallback():
    payload = choices_filter(TransactionFlagFacet(), MultiDict())

    assert payload["fallbackName"] == "no flag"
    assert payload["current"] is None


def test_min_max_filter():
    payload = min_max_filter(TransactionTpdexFacet(), MultiDict({"tpdexmin": "10"}))

    assert payload == {"values": {"min": None, "max": None}, "current": {"min": 10.0, "max": None}}
