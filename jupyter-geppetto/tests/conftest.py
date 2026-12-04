import sys
from pathlib import Path

import pytest

pytest_plugins = ("pytest_jupyter.jupyter_server",)

TESTS_DIR = Path(__file__).parent
# Makes sample_library importable as an application module
sys.path.insert(0, str(TESTS_DIR))

from web_client import BUNDLE_CONTENT, HOME_PAGE_CONTENT  # noqa: E402


@pytest.fixture
def webapp_directory(tmp_path):
    """A minimal Geppetto web client: the home page template and one static file."""
    webapp = tmp_path / "webapp"
    (webapp / "build").mkdir(parents=True)
    (webapp / "build" / "geppetto.vm").write_text(HOME_PAGE_CONTENT)
    (webapp / "build" / "main.bundle.js").write_text(BUNDLE_CONTENT)
    return webapp


@pytest.fixture(autouse=True)
def geppetto_environment(webapp_directory, tmp_path, monkeypatch):
    """Runs every test from an application-like directory with clean route registries."""
    from jupyter_geppetto.service import PathService
    from jupyter_geppetto.webapi import RouteManager

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(PathService, "webapp_directory", str(webapp_directory) + "/")
    monkeypatch.setattr(RouteManager, "routes", [])
    monkeypatch.setattr(RouteManager, "static", [])
    # The application module registers its routes when imported: forces a new import per test
    monkeypatch.delitem(sys.modules, "sample_library", raising=False)


@pytest.fixture
def jp_server_config():
    return {
        "ServerApp": {"jpserver_extensions": {"jupyter_geppetto": True}},
        "GeppettoJupyter": {"library": "sample_library"},
    }
