import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

COMPOSE_FILE = Path(__file__).parent.parent / "docs" / "start" / "examples" / "compose-postgresql.yml"

pytestmark = pytest.mark.skipif(
    shutil.which("docker") is None
    or subprocess.run(["docker", "compose", "version"], capture_output=True).returncode != 0,
    reason="docker compose is not available",
)


@pytest.fixture
def rendered(tmp_path):
    (tmp_path / ".env").write_text("POSTGRES_PASSWORD=s3cret\n")
    result = subprocess.run(
        [
            "docker",
            "compose",
            "--project-directory",
            str(tmp_path),
            "-f",
            str(COMPOSE_FILE),
            "config",
            "--no-path-resolution",
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    return yaml.safe_load(result.stdout)


def test_compose_file_is_valid(rendered):
    assert set(rendered["services"]) == {"harp", "postgres"}


def test_password_is_required():
    result = subprocess.run(
        ["docker", "compose", "-f", str(COMPOSE_FILE), "config", "-q"],
        capture_output=True,
        text=True,
        env={"PATH": "/usr/bin:/bin:/usr/local/bin", "HOME": "/nonexistent"},
        cwd="/",
    )
    assert result.returncode != 0
    assert "POSTGRES_PASSWORD" in result.stderr


def test_harp_waits_for_a_healthy_postgres(rendered):
    assert rendered["services"]["harp"]["depends_on"]["postgres"]["condition"] == "service_healthy"
    assert "pg_isready" in " ".join(rendered["services"]["postgres"]["healthcheck"]["test"])


def test_storage_url_comes_from_the_password_variable(rendered):
    url = rendered["services"]["harp"]["environment"]["HARP_STORAGE__URL"]
    assert url == "postgresql+asyncpg://harp:s3cret@postgres:5432/harp"


def test_postgres_image_is_pinned_by_tag_and_digest(rendered):
    image = rendered["services"]["postgres"]["image"]
    assert image.startswith("postgres:") and "@sha256:" in image


def test_both_services_use_named_volumes(rendered):
    assert set(rendered["volumes"]) == {"harp-data", "postgres-data"}
