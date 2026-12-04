<p align="center">
  <img src="https://github.com/tarelli/bucket/blob/master/geppetto%20logo.png?raw=true" alt="Geppetto logo"/>
</p>

# Geppetto Jupyter extension

Jupyter Geppetto turns a Jupyter server into the backend of a Geppetto application. It has two parts:

* a **Jupyter Server extension**, which serves the web client of the application, its HTTP routes and the Geppetto
  websocket;
* a **JupyterLab / Notebook 7 extension**, which runs inside a notebook embedded in the application page and lets the
  application share the kernel of that notebook: run Python commands in it and keep components in sync with Python
  objects.

Version 2 targets Jupyter Server 2, Notebook 7 and JupyterLab 4. The classic notebook (Notebook 6, nbextensions) is
supported by the 1.x releases only: see [Upgrading from 1.x](#upgrading-from-1x).

## How to install

```bash
pip install jupyter_geppetto
```

Both extensions are enabled by the installation. To check:

```bash
jupyter server extension list   # jupyter_geppetto enabled, OK
jupyter labextension list       # @metacell/jupyter-geppetto enabled, OK
```

### Install from sources

Node.js is needed to build the lab extension.

```bash
git clone https://github.com/MetaCell/geppetto-meta.git
cd geppetto-meta/jupyter-geppetto
pip install -e ".[dev,test]"
# An editable install copies the lab extension: link it to the build directory instead,
# so that rebuilds are picked up
jupyter labextension develop . --overwrite
jupyter server extension enable jupyter_geppetto --sys-prefix
```

After a change to the sources in `js/`, rebuild with `jlpm build` (from `js/`) and reload the page.

## How to run

```bash
jupyter server --ServerApp.default_url=/geppetto
```

The application is served at http://localhost:8888/geppetto (assuming the default Jupyter configuration). Run the
server from the directory of the application: the web client is looked up in `./webapp`.

Use `jupyter server`, not `jupyter notebook`: the latter overrides the default url with its own file browser.

### Declaring the application module

The extension imports the Python modules of the application so that they can register their routes. The modules are
taken from, in this order:

1. the `GeppettoJupyter.library` configuration, a comma separated list:
   `jupyter server --GeppettoJupyter.library=my_application`;
2. the `GEPPETTO_LIBRARY` environment variable;
3. the `jupyter_geppetto.library` entry point group. This is the recommended way, as it needs no launch option:

   ```python
   # setup.py of the application
   setup(
       ...
       entry_points={'jupyter_geppetto.library': ['my_application = my_application']},
   )
   ```

The `--library=my_application` flag of the 1.x releases still works and logs a deprecation warning.

# Development

## Geppetto websocket api
Jupyter Geppetto implements the Geppetto websocket api through a handler of the Jupyter server. It supports the
messages coming from a Geppetto frontend: see [geppetto-client](../geppetto.js/geppetto-client) for the available
messages and [pygeppetto](../pygeppetto) for the ones currently handled.

The websocket is served at any path ending with `GeppettoServlet` and is subject to the authentication and the origin
checks of the Jupyter server.

## Web api
Allows to add own custom routes and handlers from inside the application.

In the file root of your module (`__init__.py` of your package), call the RouteManager methods to add your custom
routes:
```python
from jupyter_geppetto.webapi import RouteManager

RouteManager.add_controller(MyController) # Add a controller (preferred way for http requests)
RouteManager.add_route('/my/path', MyTornadoHandler) # for more custom control
```

A controller class is a standard class with webapi annotations on methods.
Methods return the response: a string, bytes or a dictionary (sent as JSON).
The RouteManager creates a handler for each method and binds the method with the handler.
The handlers are [Jupyter Server handlers](https://jupyter-server.readthedocs.io/en/latest/developers/extensions.html)
and require an authenticated user. Routes are mounted under the base url of the server.

Example:
```Python
from jupyter_geppetto.webapi import get, post

class MyController:

    @get('/my/simple/path')
    def simple_action(handler):
        return "My response payload" # Simple text response

    @get('/myresource/(.*)')
    def action_with_url_param(handler, param):
        return {'param': param} # JSON response

    @get('/myresource')
    def action_with_query_string_params(handler, param1, param2=None):
        '''Handles
            /myresource?param1=something&param2=somethingelse
            /myresource?param1=something
        '''
        return ...

    @get('/myresource1/(.*)')
    def action_with_url_and_query_string_params(handler, param, param1, param2):
        '''Handles /myresource1/something?param1=something&param2=somethingelse'''
        return ...

    @post('/myresource2')
    def simple_post_action(handler, param1, param2):
        '''Handles /myresource2 and body param1=something&param2=somethingelse'''
        return ...

    @get('/myresource3', {'Content-type': 'image/png', 'Cache-Control': 'max-age=600'})
    def get_action_with_headers(handler):
        '''Sets headers'''
        return ...

    @get('/myresource4')
    def get_action_use_handler(handler):
        '''The first parameter is the tornado handler'''
        handler.write('Whatever')
```

## Iframe embedding
In the frontend, it is required to embed an iframe with a Jupyter notebook, served by the same Jupyter server as the
application (the notebook page and the application must have the same origin).

Example
```javascript
import { PythonConsole } from '@metacell/geppetto-meta-ui/python-console/PythonConsole';

// Inside your React component render:
<PythonConsole key="console" pythonNotebookPath="notebooks/notebook.ipynb" />
```

`notebooks/<path>` is the notebook page of Notebook 7.

When the notebook page is embedded in a Geppetto application (its parent window has the `GEPPETTO` global), the lab
extension:

* hides the Jupyter interface around the notebook (header, menu, toolbar) and makes the background transparent.
  `Ctrl` + `` ` `` shows the interface again;
* waits for the kernel of the notebook and imports in it the names used by the commands of the application:
  `from jupyter_geppetto import synchronization, utils, synchronization as jupyter_geppetto`;
* publishes the kernel bridge on the application window (see below);
* triggers the `jupyter_geppetto_extension_ready` Geppetto event.

Outside a Geppetto application the extension does nothing.

The colours of the notebook come from the Jupyter theme. An application with a dark panel can select a dark theme
for its environment with a settings override, for instance in
`<sys.prefix>/share/jupyter/lab/settings/overrides.json`:
```json
{
  "@jupyterlab/apputils-extension:themes": { "theme": "JupyterLab Dark", "adaptive-theme": false }
}
```

## Kernel bridge
Once the kernel is ready, two objects are available on the window of the application.

`GeppettoJupyter` is the api of the extension:

```javascript
// Run code in the kernel of the notebook. The outputs do not appear in the notebook.
const { data } = await GeppettoJupyter.execute('1 + 1');   // data['text/plain'] === '2'
// Rejects with { status, ename, evalue, traceback } on error
// Options: { silent, storeHistory, stopOnError, onOutput: message => ... }

await GeppettoJupyter.restartKernel();
const stop = GeppettoJupyter.onKernelRestart(() => { /* set the kernel state up again */ });
GeppettoJupyter.kernelId; GeppettoJupyter.kernelStatus; GeppettoJupyter.version;
```

`IPython` is a facade of the global of the classic notebook, limited to what Geppetto applications use. It keeps
`execPythonMessage` / `evalPythonMessage` of geppetto-meta-client and existing applications working unchanged:

| Classic api | Notes |
|---|---|
| `IPython.notebook.kernel.execute(code, callbacks, options)` | Returns the id of the request. `callbacks.iopub.output`, `iopub.status`, `iopub.clear_output` and `shell.reply` are called with the messages, which carry `msg_type` at their top level. Silent unless the options say otherwise; unknown options are sent in the content of the request. |
| `IPython.notebook.kernel.id`, `.restart()`, `.interrupt()` | |
| `IPython.notebook.restart_kernel()` | Returns a promise; no confirmation dialog. |
| `IPython.notebook.events.on / one / off` | `kernel_starting`, `kernel_created`, `kernel_restarting`, `kernel_autorestarting`, `kernel_ready` (after a restart), `kernel_connected`, `kernel_reconnecting`, `kernel_disconnected`, `kernel_dead` and `execution_request`, all in the `.Kernel` namespace. |
| `IPython.utils.fixConsole(text)` | Traceback text to HTML. |

Anything else of the classic `IPython` object is not available: in particular the DOM of the notebook page is the one
of Notebook 7.

After a restart of the kernel the extension imports its names again and calls the `onKernelRestart` listeners; the
`jupyter_geppetto_extension_ready` event is triggered only once per load of the notebook page.

## Synchronization
This feature allows to synchronize backend and frontend objects. In order to use synchronization, it is required to have
the iframe embed enabled and initialized.
It's implemented through a [Jupyter widget](https://ipywidgets.readthedocs.io/en/stable/examples/Widget%20Basics.html)
model, `ComponentSync`, registered by the lab extension.
On the JS side, the connection is achieved through the PythonControlledCapability of the
[Geppetto client](../geppetto.js/geppetto-client): a component registers itself in `GEPPETTO.ComponentFactory` and
asks Python for a `ComponentSync` with its id.

Usage
```python
from jupyter_geppetto import synchronization
class MyClass:
    def a(self):
        ...
    def b(self):
        ...
synchronization.startSynchronization(MyClass().__dict__)

```

## Tests

```bash
pip install -e ".[test]"
pytest
```

`tests/e2e` runs a Jupyter server and drives a browser with [Playwright](https://playwright.dev/python/): it checks
the lab extension in a real Notebook 7 page embedded in a Geppetto-like page. It is skipped unless Playwright and its
Chromium are installed:

```bash
pip install playwright && playwright install chromium
```

## Deployment
An application based on Jupyter Geppetto can be deployed as a standard Jupyter Server application.
It is recommended a dockerized setup with JupyterHub (e.g. on Kubernetes), version 4 or later:

* set `c.Spawner.default_url = "/geppetto"` and leave the single-user application to its default
  (`jupyterhub-singleuser` runs Jupyter Server);
* the single-user server forbids framing by default (`frame-ancestors 'none'`), which also blocks the notebook
  iframe of the application: allow at least `'self'`, plus the sites embedding the application if any, e.g. in
  `jupyter_server_config.py`
  ```python
  c.ServerApp.tornado_settings = {
      "headers": {"Content-Security-Policy": "frame-ancestors 'self' https://my.portal.org"}
  }
  ```

## Upgrading from 1.x

* Requires Python 3.10+, Jupyter Server 2 and Notebook 7 (or JupyterLab 4). `notebook<7` is not supported any more.
* Nothing to enable after `pip install`: remove the `jupyter nbextension install/enable` and
  `jupyter serverextension enable` commands from your install scripts.
* Launch with `jupyter server --ServerApp.default_url=/geppetto` instead of
  `jupyter notebook --NotebookApp.default_url=/geppetto`; `--NotebookApp.token=''` becomes
  `--IdentityProvider.token=''`.
* Declare the application module with the `jupyter_geppetto.library` entry point instead of `--library`.
* HTTP routes and the websocket now require an authenticated user. Handlers are subclasses of
  `jupyter_server.base.handlers.JupyterHandler` (it was `notebook.base.handlers.IPythonHandler`).
* Routes are mounted at the base url of the server, and the web client also under the context path of the frontend
  (`jupyter_geppetto.settings.context_paths`, by default `org.geppetto.frontend`). Before, all the routes were added
  under any path preceding `/geppetto` in a request: set `jupyter_geppetto.settings.dynamic_base_path = True` to get
  that behaviour, which is deprecated.
* The frontend keeps working unchanged through the `IPython` facade described above. Code reaching into the classic
  notebook page (its DOM, `IPython.notebook` cells, the keyboard manager) has to be ported.
* Styling made for the classic notebook (`custom.css`, jupyterthemes) does not apply to Notebook 7: use a Jupyter
  theme and, if needed, a small `custom.css`.
* Widget libraries used in the notebook need a JupyterLab 4 compatible extension.
