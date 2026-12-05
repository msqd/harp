from multidict import MultiDict

from harp_apps.dashboard.filters import (
    TransactionEndpointFacet,
    TransactionFlagFacet,
    TransactionMethodFacet,
    TransactionStatusFacet,
    TransactionTpdexFacet,
)
from harp_apps.dashboard.filters.base import MAX_FACET_VALUES, NonExhaustiveFacet, TooManyFacetValues

import pytest


def test_non_exhaustive_facet():
    assert "NULL" in NonExhaustiveFacet().choices


class TestParse:
    def test_endpoint_keeps_any_requested_value(self):
        query = MultiDict([("endpoint", "foo,bar"), ("endpoint", "baz")])
        assert sorted(TransactionEndpointFacet().parse(query)) == ["bar", "baz", "foo"]

    def test_endpoint_absent(self):
        assert TransactionEndpointFacet().parse(MultiDict()) is None

    def test_method_drops_unknown_values(self):
        assert TransactionMethodFacet().parse(MultiDict({"method": "GET,NOPE"})) == ["GET"]

    def test_status_with_only_unknown_values(self):
        assert TransactionStatusFacet().parse(MultiDict({"status": "nope"})) is None

    def test_flag(self):
        assert TransactionFlagFacet().parse(MultiDict({"flag": "NULL"})) == ["NULL"]

    def test_tpdex(self):
        query = MultiDict({"tpdexmin": "10", "tpdexmax": "90"})
        assert TransactionTpdexFacet().parse(query) == {"min": 10.0, "max": 90.0}

    def test_tpdex_absent(self):
        assert TransactionTpdexFacet().parse(MultiDict()) == {"min": None, "max": None}

    def test_nul_bytes_are_stripped(self):
        assert TransactionEndpointFacet().parse(MultiDict({"endpoint": "a\x00b"})) == ["ab"]

    def test_value_made_only_of_nul_bytes_is_dropped(self):
        assert TransactionEndpointFacet().parse(MultiDict({"endpoint": "\x00"})) is None

    def test_empty_values_mean_no_filter(self):
        assert TransactionEndpointFacet().parse(MultiDict({"endpoint": ""})) is None
        assert TransactionMethodFacet().parse(MultiDict({"method": ",,"})) is None

    def test_empty_values_are_dropped_among_others(self):
        assert TransactionEndpointFacet().parse(MultiDict({"endpoint": "foo,,bar"})) == ["foo", "bar"]

    def test_duplicates_are_dropped_keeping_order(self):
        query = MultiDict([("endpoint", "b,a,b"), ("endpoint", "a"), ("endpoint", "c")])
        assert TransactionEndpointFacet().parse(query) == ["b", "a", "c"]

    def test_duplicates_do_not_count_toward_the_cap(self):
        assert TransactionEndpointFacet().parse(MultiDict({"endpoint": ",".join(["a"] * 1000)})) == ["a"]

    def test_cap_is_accepted(self):
        values = [f"e{i}" for i in range(MAX_FACET_VALUES)]
        assert TransactionEndpointFacet().parse(MultiDict({"endpoint": ",".join(values)})) == values

    def test_beyond_the_cap_is_refused(self):
        values = [f"e{i}" for i in range(MAX_FACET_VALUES + 1)]
        with pytest.raises(TooManyFacetValues, match="endpoint"):
            TransactionEndpointFacet().parse(MultiDict({"endpoint": ",".join(values)}))

    def test_cap_applies_to_every_choices_facet(self):
        values = [f"e{i}" for i in range(MAX_FACET_VALUES + 1)]
        with pytest.raises(TooManyFacetValues):
            TransactionMethodFacet().parse(MultiDict({"method": ",".join(values)}))
