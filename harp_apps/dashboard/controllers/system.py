from typing import cast

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import aliased, joinedload

from harp import __revision__, __version__, get_logger
from harp.config.asdict import asdict
from harp.config.development_only import development_only_settings
from harp.controllers import GetHandler, ProxyControllerResolver, PutHandler, RouterPrefix, RoutingController
from harp.http import HttpRequest
from harp.typedefs.global_settings import GlobalSettings
from harp_apps.contrib.sentry.browser import browser_dsn
from harp_apps.storage.constants import DROPPED_METRIC_PREFIX
from harp_apps.storage.models import Metric, MetricValue
from harp_apps.storage.services.sql import SqlStorage
from harp_apps.storage.types import IStorage
from harp_apps.update_check.service import UpdateCheck

from ..utils.dependencies import get_python_dependencies, parse_dependencies
from .errors import api_error
from .models.system import (
    System,
    SystemDependencies,
    SystemProxy,
    SystemPutProxyInput,
    SystemSettings,
    SystemStorage,
)

logger = get_logger(__name__)


@RouterPrefix("/api/system")
class SystemController(RoutingController):
    def __init__(
        self,
        *,
        storage: IStorage,
        settings: GlobalSettings,
        resolver: ProxyControllerResolver,
        update_check: UpdateCheck = None,
    ):
        self.settings = settings
        self.storage: SqlStorage = cast(SqlStorage, storage)
        self.resolver = resolver
        self.update_check = update_check

        self._dependencies = None

        super().__init__(handle_errors=False)

    @GetHandler("/")
    async def get(self, request: HttpRequest):
        user = request.extensions.get("user")
        sentry = browser_dsn(self.settings)

        return System(
            version=__version__,
            revision=__revision__,
            user=user,
            development_only_settings=development_only_settings(self.settings),
            update=self.update_check.as_dict() if self.update_check else UpdateCheck.disabled_dict(),
            sentry_dsn=sentry.dsn if sentry else None,
        )

    @GetHandler("/proxy")
    async def get_proxy(self):
        endpoints = list(self.resolver.endpoints.values())
        return SystemProxy(endpoints=asdict(endpoints, verbose=True))

    @PutHandler("/proxy")
    async def put_proxy(self, request: HttpRequest):
        endpoints = list(self.resolver.endpoints.values())

        try:
            input_data = SystemPutProxyInput.model_validate_json(await request.aread())
        except ValidationError as exc:
            return api_error(400, f"Invalid input: {exc}")

        # find endpoint
        endpoint = None
        for _endpoint in endpoints:
            if _endpoint.settings.name == input_data.endpoint:
                endpoint = _endpoint
                break
        if not endpoint:
            return api_error(404, f"Endpoint not found: {input_data.endpoint}")
        if endpoint.remote is None:
            return api_error(404, f"Endpoint has no remote: {input_data.endpoint}")

        # The remote is identified by position: its url is masked on the way out, so it cannot be sent back.
        try:
            url = str(endpoint.remote.endpoints[input_data.index].settings.url)
        except IndexError:
            return api_error(404, f"Remote endpoint not found: {input_data.index}")

        match input_data.action:
            case "up":
                endpoint.remote.set_up(url)
            case "down":
                endpoint.remote.set_down(url)
            case "checking":
                endpoint.remote.set_checking(url)
            case _:
                return api_error(400, "Invalid action")

        return await self.get_proxy()

    @GetHandler("/settings")
    async def get_settings(self):
        return SystemSettings(asdict(self.settings, verbose=True, secure=True))

    @GetHandler("/dependencies")
    async def get_dependencies(self):
        return SystemDependencies(python=await self.__get_cached_python_dependencies())

    @GetHandler("/storage")
    async def get_storage(self):
        subquery = select(
            func.rank()
            .over(
                order_by=MetricValue.created_at.desc(),
                partition_by=MetricValue.metric_id,
            )
            .label("rank"),
            MetricValue,
        ).subquery()
        v = aliased(MetricValue, subquery)
        query = (
            select(v)
            .join(v.metric)
            .where(subquery.c.rank == 1, ~Metric.name.startswith(DROPPED_METRIC_PREFIX))
            .options(joinedload(v.metric))
        )

        async with self.storage.session_factory() as session:
            result = (await session.execute(query)).scalars().all()

        return SystemStorage(
            settings=asdict(self.settings.get("storage", {}), secure=True, mode="python"),
            counts={value.metric.name.split(".", 1)[-1]: value.value for value in result},
            sampled_at={value.metric.name.split(".", 1)[-1]: value.created_at for value in result},
            period=janitor.period if (janitor := self.settings.get("janitor")) else None,
        )

    async def __get_cached_python_dependencies(self):
        if self._dependencies is None:
            try:
                self._dependencies = parse_dependencies(await get_python_dependencies())
            except Exception as exc:
                logger.warning("Failed to get python dependencies", exc_info=exc)
                self._dependencies = {}
        return self._dependencies
