from copy import deepcopy

from harp.config import ConfigurationBuilder
from harp.config.asdict import asdict
from harp.config.builders.system import System

from ..controllers.blobs import BlobsController
from ..settings import DashboardSettings


class BaseSystemTest:
    applications = []
    settings = {}

    async def create_system(self) -> System:
        return await ConfigurationBuilder(
            {
                "applications": self.applications,
                **deepcopy(self.settings),
            },
            use_default_applications=False,
        ).abuild_system(validate_dependencies=False)


class TestBlobsControllerService(BaseSystemTest):
    applications = ["http_client", "storage", "harp_apps.dashboard"]
    settings = {"dashboard": asdict(DashboardSettings(devserver={"enabled": True, "port": 5173}))}

    async def test_get_instances(self):
        system = await self.create_system()

        # we can get an api controller for blobs-related stuff
        controller = system.provider.get("dashboard.controller.blobs")
        assert isinstance(controller, BlobsController)

        # the dashboard controller composes it: its routes are served by the dashboard router
        dashboard = system.provider.get("dashboard.controller")
        assert dashboard.router is system.provider.get("dashboard.router")
        assert "/api/blobs/{id}" in [route.path for route in dashboard.router.routes()]
