from multidict import MultiDict

from harp_apps.dashboard.filters import (
    TransactionEndpointFacet,
    TransactionFlagFacet,
    TransactionMethodFacet,
    TransactionStatusFacet,
    TransactionTpdexFacet,
)
from harp_apps.dashboard.filters.base import NonExhaustiveFacet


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
