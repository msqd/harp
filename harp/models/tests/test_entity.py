from datetime import UTC, datetime

from harp.models import Transaction


class TestEntityToDict:
    def test_unset_fields_are_omitted(self):
        transaction = Transaction(id="tx-1", type="http", started_at=datetime(2024, 1, 1, tzinfo=UTC))

        data = transaction.to_dict()

        assert data["id"] == "tx-1"
        assert "finished_at" not in data
        assert "elapsed" not in data
        assert "tpdex" not in data

    def test_set_fields_are_kept(self):
        transaction = Transaction(
            id="tx-1",
            type="http",
            started_at=datetime(2024, 1, 1, tzinfo=UTC),
            finished_at=datetime(2024, 1, 1, 0, 0, 1, tzinfo=UTC),
            elapsed=1.0,
            tpdex=90,
        )

        data = transaction.to_dict()

        assert data["elapsed"] == 1.0
        assert data["tpdex"] == 90
        assert "finished_at" in data


class TestTransactionTtfb:
    def test_ttfb_is_null_when_not_recorded(self):
        transaction = Transaction(id="tx-1", type="http", started_at=datetime(2024, 1, 1, tzinfo=UTC))

        assert transaction.to_dict()["ttfb"] is None

    def test_ttfb_is_kept_when_recorded(self):
        transaction = Transaction(id="tx-1", type="http", started_at=datetime(2024, 1, 1, tzinfo=UTC), ttfb=12.5)

        assert transaction.to_dict()["ttfb"] == 12.5


class TestTransactionMarkers:
    def test_markers_are_listed_in_order(self):
        # enough of them for a set to be very unlikely to iterate in order
        markers = {"skip-b", "shed-bodies", "truncated-response-body", "abandoned", "no-store-request", "client-gone"}
        transaction = Transaction(id="tx-1", type="http", started_at=datetime(2024, 1, 1, tzinfo=UTC), markers=markers)

        assert transaction.to_dict()["markers"] == sorted(markers)
