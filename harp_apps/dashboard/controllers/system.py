from typing import cast

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import aliased, joinedload

from harp import __revision__, __version__, get_logger
from harp.config.asdict import asdict
from harp.config.development_only import development_only_settings
from harp.controllers import GetHandler, ProxyControllerResolver, PutHandler, RouterPrefix, RoutingController
from harp.http import HttpRequest, HttpResponse, JsonHttpResponse
from harp.typedefs.global_settings import GlobalSettings
from harp.views.json import json
from harp_apps.storage.constants import DROPPED_METRIC_PREFIX
from harp_apps.storage.models import Metric, MetricValue
from harp_apps.storage.services.sql import SqlStorage
from harp_apps.storage.types import IStorage
from harp_apps.update_check.service import UpdateCheck

from ..utils.dependencies import get_python_dependencies, parse_dependencies
from .models.system import SystemPutProxyInput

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
        handle_errors=True,
        router=None,
    ):
        self.settings = settings
        self.storage: SqlStorage = cast(SqlStorage, storage)
        self.resolver = resolver
        self.update_check = update_check

        self._dependencies = None

        super().__init__(handle_errors=handle_errors, router=router)

    @GetHandler("/")
    async def get(self, request: HttpRequest):
        user = request.extensions.get("user")

        return json(
            {
                "version": __version__,
                "revision": __revision__,
                "user": user,
                "development_only_settings": development_only_settings(self.settings),
                "update": self.update_check.as_dict() if self.update_check else UpdateCheck.disabled_dict(),
            }
        )

    @GetHandler("/proxy")
    async def get_proxy(self):
        endpoints = list(self.resolver.endpoints.values())
        return json({"endpoints": asdict(endpoints, verbose=True)})

    @PutHandler("/proxy")
    async def put_proxy(self, request: HttpRequest):
        endpoints = list(self.resolver.endpoints.values())

        try:
            input_data = SystemPutProxyInput.model_validate_json(await request.aread())
        except ValidationError as exc:
            return HttpResponse(f"Invalid input: {exc}", status=400)

        # find endpoint
        endpoint = None
        for _endpoint in endpoints:
            if _endpoint.settings.name == input_data.endpoint:
                endpoint = _endpoint
                break
        if not endpoint:
            return HttpResponse(f"Endpoint not found: {input_data.endpoint}", status=404)

        # The remote is identified by position: its url is masked on the way out, so it cannot be sent back.
        try:
            url = str(endpoint.remote.endpoints[input_data.index].settings.url)
        except IndexError:
            return HttpResponse(f"Remote endpoint not found: {input_data.index}", status=404)

        match input_data.action:
            case "up":
                endpoint.remote.set_up(url)
            case "down":
                endpoint.remote.set_down(url)
            case "checking":
                endpoint.remote.set_checking(url)
            case _:
                return HttpResponse(b"Invalid action", status=400)

        return await self.get_proxy()

    @GetHandler("/settings")
    async def get_settings(self):
        return JsonHttpResponse(
            asdict(self.settings, verbose=True, secure=True),
        )

    @GetHandler("/dependencies")
    async def get_dependencies(self):
        return json({"python": await self.__get_cached_python_dependencies()})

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

        return json(
            {
                "settings": asdict(self.settings.get("storage", {}), secure=True, mode="python"),
                "counts": {value.metric.name.split(".", 1)[-1]: value.value for value in result},
                "sampled_at": {value.metric.name.split(".", 1)[-1]: value.created_at for value in result},
                "period": janitor.period if (janitor := self.settings.get("janitor")) else None,
            }
        )

    async def __get_cached_python_dependencies(self):
        if self._dependencies is None:
            try:
                self._dependencies = parse_dependencies(await get_python_dependencies())
            except Exception as exc:
                logger.warning("Failed to get python dependencies", exc_info=exc)
                self._dependencies = {}
        return self._dependencies
