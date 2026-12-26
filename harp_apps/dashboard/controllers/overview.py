from datetime import UTC, datetime, timedelta
from decimal import Decimal

from harp.controllers import GetHandler, RouterPrefix, RoutingController
from harp.http import HttpRequest
from harp_apps.storage.constants import TimeBucket
from harp_apps.storage.settings import StorageSettings
from harp_apps.storage.settings.sampling import SamplingSettings
from harp_apps.storage.types import IStorage

from ..utils.dates import generate_continuous_time_range, get_start_datetime_from_range
from .errors import api_error
from .models.overview import Overview, OverviewSummary

time_bucket_for_range = {
    "1h": TimeBucket.HOUR.value,
    "24h": TimeBucket.HOUR.value,
    "7d": TimeBucket.DAY.value,
    "1m": TimeBucket.DAY.value,
    "1y": TimeBucket.DAY.value,
}


def _format_aggregate(items, count, key, *, covered: timedelta, default=None):
    if count >= 86400:
        period = "sec"
        unit = timedelta(seconds=1)

    elif count >= 1440:
        period = "min"
        unit = timedelta(minutes=1)

    elif count >= 24:
        period = "hour"
        unit = timedelta(hours=1)

    else:
        period = "day"
        unit = timedelta(days=1)

    return {
        # whole microseconds, so that an exact rate is not truncated by a rounded division
        "rate": Decimal(10 * count * (unit // timedelta.resolution) // (covered // timedelta.resolution)) / 10,
        "period": period,
        "data": [
            {
                "datetime": t["datetime"],
                "value": int(t[key]) if t[key] is not None else default,
            }
            for t in items
        ],
    }


@RouterPrefix("/api/overview")
class OverviewController(RoutingController):
    def __init__(self, *, storage: IStorage, settings: StorageSettings = None):
        self.storage = storage
        self.sampling = settings.sampling if settings else SamplingSettings()
        super().__init__(handle_errors=False)

    @GetHandler("/summary")
    async def get_summary_data(self, request: HttpRequest):
        time_span = "24h"
        time_bucket = time_bucket_for_range[time_span]
        now = datetime.now(UTC)
        # from the first hour bucket shown, which the last, still running one completes to 24 buckets
        start_datetime = get_start_datetime_from_range(time_span, now=now + timedelta(hours=1)).replace(
            minute=0, second=0, microsecond=0
        )
        covered = now - start_datetime

        transactions_by_date_list = await self.storage.transactions_grouped_by_time_bucket(
            start_datetime=start_datetime, time_bucket=time_bucket
        )

        errors_count = sum([t["errors"] for t in transactions_by_date_list])
        transactions_count = sum([t["count"] for t in transactions_by_date_list])

        transactions_by_date_list = generate_continuous_time_range(
            discontinuous_transactions=transactions_by_date_list,
            time_bucket=time_bucket,
            start_datetime=start_datetime,
        )
        mean_tpdex = _calculate_mean_tpdex(transactions_by_date_list)

        return OverviewSummary.model_validate(
            {
                "tpdex": {
                    "mean": None if mean_tpdex is None else int(mean_tpdex),
                    "data": [
                        {
                            "datetime": t["datetime"],
                            "value": (int(t["meanTpdex"]) if t["meanTpdex"] is not None else None),
                        }
                        for t in transactions_by_date_list
                    ],
                },
                "transactions": _format_aggregate(
                    transactions_by_date_list, transactions_count, "count", covered=covered, default=0
                ),
                "errors": _format_aggregate(
                    transactions_by_date_list, errors_count, "errors", covered=covered, default=0
                ),
            }
        )

    @GetHandler("/")
    async def get_overview_data(self, request: HttpRequest):
        # endpoint and range from request
        endpoint = request.query.get("endpoint")
        range = request.query.get("timeRange", "24h")

        if range not in time_bucket_for_range:
            expected = ", ".join(time_bucket_for_range)
            return api_error(400, f"Invalid 'timeRange': expected one of {expected}, got {range!r}")

        # time buckets and start_datetime accordingly
        time_bucket = time_bucket_for_range[range]
        start_datetime = get_start_datetime_from_range(range)

        transactions_by_date_list = await self.storage.transactions_grouped_by_time_bucket(
            endpoint=endpoint,
            start_datetime=start_datetime,
            time_bucket=time_bucket,
        )

        errors_count = sum([t["errors"] for t in transactions_by_date_list])
        transactions_count = sum([t["count"] for t in transactions_by_date_list])
        errors_rate = errors_count / transactions_count if transactions_count else 0
        mean_duration = (
            sum([t["meanDuration"] * t["count"] for t in transactions_by_date_list]) / transactions_count
            if transactions_count
            else 0
        )
        transactions_by_date_list = generate_continuous_time_range(
            discontinuous_transactions=transactions_by_date_list,
            time_bucket=time_bucket,
            start_datetime=start_datetime,
        )

        dropped = await self.storage.dropped_by_time_bucket(time_bucket=time_bucket, start_datetime=start_datetime)
        transactions_by_date_list = _flag_partial_buckets(transactions_by_date_list, dropped)

        mean_tpdex = _calculate_mean_tpdex(transactions_by_date_list)

        result = {
            "transactions": [_without_tpdex_count(bucket) for bucket in transactions_by_date_list],
            "errors": {"count": errors_count, "rate": errors_rate},
            "count": transactions_count,
            "meanDuration": mean_duration,
            "meanTpdex": mean_tpdex,
            "timeRange": range,
            "sampling": {"rate": self.sampling.rate_for(endpoint)},
        }

        return Overview.model_validate(result)


def _without_tpdex_count(bucket):
    """The count of scored transactions weights the mean: it is not part of the answer."""
    return {key: value for key, value in bucket.items() if key != "tpdexCount"}


def _flag_partial_buckets(buckets, dropped):
    """Flags the buckets in which the storage dropped items: what they hold is only a part of the traffic.

    The drop counts are global, so they flag a bucket whatever the endpoint filter.
    """
    return [
        {**bucket, "partial": True, "dropped": dropped[bucket["datetime"]]}
        if bucket["datetime"] in dropped
        else {**bucket, "partial": False}
        for bucket in buckets
    ]


def _calculate_mean_tpdex(transactions_by_date_list):
    scored = [bucket for bucket in transactions_by_date_list if bucket["meanTpdex"] is not None]
    total = sum(bucket["tpdexCount"] for bucket in scored)
    if not total:
        return None
    # scores are integers: rounding each bucket back to its sum keeps an exact mean exact, and a grade where it belongs
    return sum(round(bucket["meanTpdex"] * bucket["tpdexCount"]) for bucket in scored) / total
