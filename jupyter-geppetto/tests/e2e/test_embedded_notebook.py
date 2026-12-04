"""End to end: a Geppetto-like page embeds a Notebook 7 page and uses its kernel through the lab extension.

Runs a real Jupyter server and a headless browser. Skipped when Playwright or its Chromium are not
installed (``pip install playwright && playwright install chromium``).
"""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request

import pytest

playwright_api = pytest.importorskip("playwright.sync_api")

READY_EVENT = "jupyter_geppetto_extension_ready"

# What a Geppetto application provides to the notebook it embeds: the GEPPETTO global with the event
# trigger and the registry of the components which can be synchronized with Python.
HOST_PAGE = """<!doctype html>
<html><head><title>Geppetto host</title></head>
<body style="background: #2b2b2b">
<script>
  window.__events = [];
  window.GEPPETTO = {
    trigger: function () { window.__events.push(Array.prototype.slice.call(arguments)); },
    ComponentFactory: {
      componentsMap: {},
      addExistingComponent: function (type, component) {
        (this.componentsMap[type] = this.componentsMap[type] || []).push(component);
      },
      getComponentById: function (type, id) {
        var components = this.componentsMap[type] || [];
        for (var i = 0; i < components.length; i++) {
          if (components[i].id === id) { return components[i]; }
        }
      }
    }
  };
  // Same call as execPythonMessage in geppetto-meta-client. Resolves with the result or the error of
  // the command, or with the status of the reply when the command has no result (statements).
  window.__exec = function (code, options) {
    return new Promise(function (resolve) {
      var seen = [];
      var id = IPython.notebook.kernel.execute(code, {
        iopub: { output: function (data) {
          seen.push(data.msg_type);
          if (data.msg_type === 'execute_result') {
            resolve({ id: id, parent: data.parent_header.msg_id, text: data.content.data['text/plain'], seen: seen });
          } else if (data.msg_type === 'error') {
            resolve({ id: id, parent: data.parent_header.msg_id, error: data.content.ename, seen: seen });
          }
        } },
        shell: { reply: function (reply) {
          setTimeout(function () { resolve({ id: id, status: reply.content.status, seen: seen }); }, 500);
        } }
      }, Object.assign({ silent: false, stop_on_error: true, store_history: true }, options || {}));
    });
  };
</script>
<iframe id="pythonConsoleFrame" src="notebooks/host.ipynb" allowtransparency="true"
        style="width: 1000px; height: 600px; border: 0"></iframe>
</body></html>
"""

NOTEBOOK = {
    "cells": [{"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [], "source": "6 * 7"}],
    "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"}},
    "nbformat": 4,
    "nbformat_minor": 5,
}


def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root = tmp_path_factory.mktemp("application")
    (root / "webapp" / "build").mkdir(parents=True)
    (root / "webapp" / "build" / "geppetto.vm").write_text(HOST_PAGE)
    (root / "host.ipynb").write_text(json.dumps(NOTEBOOK))
    (root / "standalone.ipynb").write_text(json.dumps(NOTEBOOK))

    port = _free_port()
    env = dict(os.environ)
    env["PATH"] = os.path.dirname(sys.executable) + os.pathsep + env.get("PATH", "")
    for name in ("config", "data", "runtime"):
        env["JUPYTER_{}_DIR".format(name.upper())] = str(root / ("jupyter-" + name))
    env["JUPYTERLAB_SETTINGS_DIR"] = str(root / "lab-settings")
    env["JUPYTERLAB_WORKSPACES_DIR"] = str(root / "lab-workspaces")
    log = open(root / "server.log", "w")
    process = subprocess.Popen(
        [sys.executable, "-m", "jupyter_server", "--no-browser", "--port={}".format(port),
         "--ServerApp.port_retries=0", "--ServerApp.ip=127.0.0.1", "--IdentityProvider.token=",
         "--ServerApp.root_dir={}".format(root)],
        cwd=str(root), env=env, stdout=log, stderr=subprocess.STDOUT)
    url = "http://127.0.0.1:{}".format(port)
    try:
        for _ in range(120):
            try:
                urllib.request.urlopen(url + "/api/status", timeout=1)
                break
            except Exception:
                if process.poll() is not None:
                    pytest.fail("The Jupyter server did not start:\n" + (root / "server.log").read_text())
                time.sleep(0.5)
        else:
            pytest.fail("The Jupyter server did not answer:\n" + (root / "server.log").read_text())
        yield url
    finally:
        process.terminate()
        try:
            process.wait(timeout=30)
        except subprocess.TimeoutExpired:
            # Shutting the kernels down can take long on a busy machine
            process.kill()
            process.wait(timeout=30)
        log.close()


@pytest.fixture(scope="module")
def browser():
    with playwright_api.sync_playwright() as playwright:
        try:
            instance = playwright.chromium.launch()
        except Exception as error:
            pytest.skip("Chromium is not available to Playwright: {}".format(str(error).splitlines()[0]))
        yield instance
        instance.close()


@pytest.fixture(scope="module")
def host(server, browser):
    """The application page, once the extension reported that the kernel is ready."""
    page = browser.new_page(viewport={"width": 1100, "height": 750})
    page.goto(server + "/geppetto")
    page.wait_for_function(
        "() => window.__events.some(event => event[0] === '{}')".format(READY_EVENT), timeout=120000)
    yield page
    page.close()


@pytest.fixture
def notebook(host):
    return host.frame_locator("#pythonConsoleFrame")


def test_ready_event_is_triggered_once(host):
    events = host.evaluate("() => window.__events")
    assert events == [[READY_EVENT]]


def test_api_is_published_on_the_application_window(host):
    import jupyter_geppetto

    assert host.evaluate("() => window.GeppettoJupyter.version") == jupyter_geppetto.__version__
    assert host.evaluate("() => typeof window.IPython.notebook.kernel.execute") == "function"
    assert host.evaluate("() => window.IPython.notebook.kernel.id === window.GeppettoJupyter.kernelId")


def test_notebook_is_shown_without_the_jupyter_interface(host, notebook):
    assert "geppetto-embedded" in notebook.locator("body").get_attribute("class")
    notebook.locator(".jp-Notebook .jp-Cell").first.wait_for(state="visible")
    for selector in ("#top-panel-wrapper", "#menu-panel-wrapper", ".jp-NotebookPanel-toolbar"):
        assert notebook.locator(selector).count() >= 1, selector
        assert not notebook.locator(selector).first.is_visible(), selector
    background = notebook.locator("body").evaluate("node => getComputedStyle(node).backgroundColor")
    assert background == "rgba(0, 0, 0, 0)"


def test_kernel_has_the_geppetto_names(host):
    """The extension imports what the application commands rely on (utils.convertToJS...)."""
    result = host.evaluate("() => window.__exec(\"utils.convertToJS({'a': [1, 2]})\")")
    assert json.loads(result["text"].strip("'")) == {"a": [1, 2]}
    result = host.evaluate("() => window.__exec('jupyter_geppetto is synchronization')")
    assert result["text"] == "True"


def test_legacy_execute_delivers_results_to_the_caller(host):
    result = host.evaluate("() => window.__exec(\"print('to stdout'); 1 + 1\")")
    assert result["text"] == "2"
    assert result["parent"] == result["id"]
    assert result["seen"] == ["stream", "execute_result"]


def test_legacy_execute_delivers_errors_to_the_caller(host):
    result = host.evaluate("() => window.__exec('1 / 0')")
    assert result["error"] == "ZeroDivisionError"
    assert result["parent"] == result["id"]


def test_legacy_execute_is_silent_by_default(host):
    """As in the classic notebook: no result unless the options ask for it."""
    outputs = host.evaluate("""() => new Promise(resolve => {
        const seen = [];
        IPython.notebook.kernel.execute('silent_value = 5; silent_value',
            { iopub: { output: data => seen.push(data.msg_type) }, shell: { reply: reply => resolve({ seen, status: reply.content.status }) } });
    })""")
    assert outputs == {"seen": [], "status": "ok"}
    assert host.evaluate("() => window.__exec('silent_value')")["text"] == "5"


def test_execute_api(host):
    result = host.evaluate("() => window.GeppettoJupyter.execute('40 + 2')")
    assert result["status"] == "ok"
    assert result["data"]["text/plain"] == "42"

    failure = host.evaluate("() => window.GeppettoJupyter.execute('undefined_name').catch(error => error)")
    assert failure["status"] == "error"
    assert failure["ename"] == "NameError"


def test_application_executions_stay_out_of_the_notebook(host, notebook):
    host.evaluate("() => window.__exec(\"'only for the application'\")")
    assert notebook.locator(".jp-OutputArea-output").count() == 0


def test_notebook_cells_share_the_kernel_with_the_application(host, notebook):
    host.evaluate("() => window.__exec('shared = 123')")
    host.evaluate("() => window.__exec('shared')")
    cell = notebook.locator(".jp-Notebook .jp-Cell .cm-content").first
    cell.click()
    host.keyboard.press("Control+A")
    host.keyboard.type("shared + 1")
    host.keyboard.press("Shift+Enter")
    output = notebook.locator(".jp-OutputArea-output").first
    output.wait_for(state="visible", timeout=30000)
    assert output.inner_text().strip() == "124"


def test_execution_requests_are_relayed_as_classic_events(host, notebook):
    host.evaluate("""() => {
        window.__requests = [];
        IPython.notebook.events.on('execution_request.Kernel', (event, data) =>
            window.__requests.push({ type: event.type, code: data.content.code, flag: data.content.application_flag, kernel: data.kernel.id }));
    }""")
    host.evaluate("() => window.__exec(\"'from the application'\", { application_flag: true })")
    cell = notebook.locator(".jp-Notebook .jp-Cell .cm-content").first
    cell.click()
    host.keyboard.press("Control+A")
    host.keyboard.type("'from a cell'")
    host.keyboard.press("Shift+Enter")
    host.wait_for_function("() => window.__requests.length >= 2", timeout=30000)
    requests = host.evaluate("() => window.__requests")
    kernel_id = host.evaluate("() => IPython.notebook.kernel.id")
    assert requests[0] == {"type": "execution_request", "code": "'from the application'", "flag": True,
                           "kernel": kernel_id}
    assert requests[1]["code"] == "'from a cell'"
    assert "flag" not in requests[1] or requests[1]["flag"] is None


def test_component_sync_round_trip(host):
    """A component of the application and a Python attribute follow each other."""
    host.evaluate("""() => {
        window.__component = {
            id: 'component-1', _isMounted: true, state: {}, handler: undefined,
            setState(state) { Object.assign(this.state, state); },
            setSyncValueWithPythonHandler(handler) { this.handler = handler; }
        };
        GEPPETTO.ComponentFactory.addExistingComponent('TextField', window.__component);
    }""")
    setup = (
        "class _Model:\\n"
        "    pass\\n"
        "model = _Model()\\n"
        "model.label = 'initial'\\n"
        "jupyter_geppetto.context = {'model': model}\\n"
        "jupyter_geppetto.startSynchronization(model.__dict__)\\n"
        "'ready'"
    )
    assert host.evaluate('() => window.__exec("{}")'.format(setup))["text"] == "'ready'"

    # Same command PythonControlledCapability sends when a component is mounted
    host.evaluate("""() => { IPython.notebook.kernel.execute(
        'jupyter_geppetto.ComponentSync(componentType="TextField",model="label",id="component-1").connect()',
        {}, { silent: false, stop_on_error: true, store_history: true }); }""")
    host.wait_for_function("() => typeof window.__component.handler === 'function'", timeout=30000)

    # Python -> component
    host.wait_for_function("() => window.__component.state.value === 'initial'", timeout=30000)
    host.evaluate("() => window.__exec(\"model.label = 'from python'\")")
    host.wait_for_function("() => window.__component.state.value === 'from python'", timeout=30000)

    # Component -> Python
    host.evaluate("() => window.__component.handler('from the component')")
    host.wait_for_function(
        "async () => (await window.__exec('model.label')).text === \"'from the component'\"", timeout=30000)

    # Disconnection, as when the component is unmounted
    host.evaluate("""() => { IPython.notebook.kernel.execute(
        'jupyter_geppetto.remove_component_sync(componentType="TextField",model="label")',
        {}, { silent: false, stop_on_error: true, store_history: true }); }""")
    host.wait_for_function("() => window.__component.handler === null", timeout=30000)


def test_fix_console(host):
    html = host.evaluate("() => IPython.utils.fixConsole('\\u001b[0;31mZeroDivisionError\\u001b[0m: <division> & more')")
    assert html == '<span style="color:#e75c58;">ZeroDivisionError</span>: &lt;division&gt; &amp; more'


def test_restart_keeps_the_bridge_working(host):
    host.evaluate("""() => {
        window.__lifecycle = [];
        for (const name of ['kernel_restarting.Kernel', 'kernel_ready.Kernel']) {
            IPython.notebook.events.on(name, event => window.__lifecycle.push(event.type));
        }
        window.__restarts = 0;
        window.GeppettoJupyter.onKernelRestart(() => { window.__restarts += 1; });
    }""")
    host.evaluate("() => window.__exec('before_restart = 1')")
    kernel_id = host.evaluate("() => IPython.notebook.kernel.id")

    host.evaluate("() => IPython.notebook.restart_kernel({ confirm: false })")
    host.wait_for_function("() => window.__restarts === 1", timeout=60000)

    assert host.evaluate("() => window.__lifecycle") == ["kernel_restarting", "kernel_ready"]
    assert host.evaluate("() => IPython.notebook.kernel.id") == kernel_id
    # The state is gone but the names of the extension are imported again
    assert host.evaluate("() => window.__exec(\"'before_restart' in globals()\")")["text"] == "False"
    assert host.evaluate("() => window.__exec('utils.convertToJS(1)')")["text"] == "'1'"
    # The application is not told the extension is ready a second time
    assert host.evaluate("() => window.__events.length") == 1


def test_standalone_notebook_is_left_alone(server, browser):
    """Outside a Geppetto application the extension does nothing."""
    page = browser.new_page()
    try:
        page.goto(server + "/notebooks/standalone.ipynb")
        page.locator(".jp-Notebook .jp-Cell").first.wait_for(state="visible", timeout=120000)
        assert "geppetto-embedded" not in (page.locator("body").get_attribute("class") or "")
        assert page.locator(".jp-NotebookPanel-toolbar").first.is_visible()
        assert page.evaluate("() => window.IPython === undefined && window.GeppettoJupyter === undefined")
    finally:
        page.close()
