"""Package level guarantees: versions, public names and what gets imported where."""
import json
import re
import subprocess
import sys
from importlib.metadata import EntryPoint
from pathlib import Path
from types import SimpleNamespace

import pytest
from traitlets.config import Config

import jupyter_geppetto
from jupyter_geppetto import serverextension

ROOT = Path(__file__).parent.parent


def test_versions_are_aligned():
    """The Python package, the lab extension and the widget models share one version."""
    package_json = json.loads((ROOT / "js" / "package.json").read_text())
    version_ts = (ROOT / "js" / "src" / "version.ts").read_text()
    module_version = re.search(r"MODULE_VERSION = '([^']+)'", version_ts).group(1)

    assert package_json["version"] == jupyter_geppetto.__version__
    assert module_version == jupyter_geppetto.__version__


def test_widget_model_matches_the_registered_version():
    from jupyter_geppetto.synchronization import ComponentSync

    major = jupyter_geppetto.__version__.split(".")[0]
    assert ComponentSync._model_module_version.default_value == "^{}.0.0".format(major)
    assert ComponentSync._model_module_version.metadata["sync"] is True
    assert ComponentSync._model_module.default_value == "jupyter_geppetto"


def test_lab_extension_name_matches_package_json():
    package_json = json.loads((ROOT / "js" / "package.json").read_text())
    paths = jupyter_geppetto._jupyter_labextension_paths()
    assert paths == [{"src": "labextension", "dest": package_json["name"]}]


def test_kernel_imports_do_not_load_the_server(tmp_path):
    """The kernel imports the package to use the synchronization: the server stack must stay out."""
    code = (
        "import sys\n"
        "from jupyter_geppetto import synchronization, utils, synchronization as jupyter_geppetto\n"
        "from jupyter_geppetto.webapi import RouteManager, get, post\n"
        "loaded = sorted(m for m in sys.modules if m.split('.')[0] in ('jupyter_server', 'notebook', 'tornado.web'))\n"
        "assert not loaded, loaded\n"
    )
    # The synchronization module opens a log file in the working directory
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=str(tmp_path))
    assert result.returncode == 0, result.stderr


def test_names_available_from_the_package_root():
    from jupyter_geppetto import PathService, RouteManager, TornadoGeppettoWebSocketHandler  # noqa: F401
    from jupyter_geppetto import settings, synchronization, utils  # noqa: F401
    # Deprecated alias of the synchronization module
    from jupyter_geppetto import jupyter_geppetto as alias

    assert alias is synchronization
    with pytest.raises(AttributeError):
        jupyter_geppetto.does_not_exist


def test_routes_declare_handlers_lazily():
    from jupyter_server.base.handlers import JupyterHandler

    from jupyter_geppetto.webapi import Route, get

    @get('/lazy')
    def action(handler):
        return 'ok'

    assert isinstance(action, Route)
    assert action._handler is None
    assert issubclass(action.handler, JupyterHandler)
    assert action.handler is action.handler


def _serverapp(config=None):
    return SimpleNamespace(config=Config(config or {}), log=SimpleNamespace(warning=lambda *args: None))


@pytest.fixture
def no_entry_points(monkeypatch):
    monkeypatch.setattr(serverextension, "entry_points", lambda group: [])
    monkeypatch.delenv(serverextension.LIBRARY_ENV_VARIABLE, raising=False)


def test_library_from_configuration(no_entry_points):
    app = _serverapp({"GeppettoJupyter": {"library": "app_one, app_two"}})
    assert serverextension.get_library_modules(app) == ["app_one", "app_two"]


def test_library_from_environment(no_entry_points, monkeypatch):
    monkeypatch.setenv(serverextension.LIBRARY_ENV_VARIABLE, "app_env")
    assert serverextension.get_library_modules(_serverapp()) == ["app_env"]


def test_library_from_entry_points(no_entry_points, monkeypatch):
    registered = [EntryPoint(name="app", value="app_module", group=serverextension.LIBRARY_ENTRY_POINT_GROUP)]
    monkeypatch.setattr(serverextension, "entry_points", lambda group: registered)
    assert serverextension.get_library_modules(_serverapp()) == ["app_module"]


def test_configuration_takes_precedence_over_entry_points(no_entry_points, monkeypatch):
    registered = [EntryPoint(name="app", value="app_module", group=serverextension.LIBRARY_ENTRY_POINT_GROUP)]
    monkeypatch.setattr(serverextension, "entry_points", lambda group: registered)
    app = _serverapp({"GeppettoJupyter": {"library": "configured"}})
    assert serverextension.get_library_modules(app) == ["configured"]


def test_no_library(no_entry_points):
    assert serverextension.get_library_modules(_serverapp()) == []
