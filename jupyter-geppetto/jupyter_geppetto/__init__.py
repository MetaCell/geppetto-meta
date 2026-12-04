"""Geppetto extension for Jupyter Server and Notebook 7 / JupyterLab 4.

This module is imported both by the Jupyter server (to load the server extension) and by the
notebook kernel (``from jupyter_geppetto import synchronization, utils``). It must therefore stay
free of server imports: everything server-side lives in :mod:`jupyter_geppetto.serverextension`
and is imported only when the extension is loaded.
"""
from importlib import import_module

from ._version import __version__

__all__ = ['__version__']

# Name of the prebuilt lab extension, as declared in js/package.json
LABEXTENSION_NAME = '@metacell/jupyter-geppetto'


def _jupyter_server_extension_points():
    return [{"module": "jupyter_geppetto"}]


def _jupyter_labextension_paths():
    return [{"src": "labextension", "dest": LABEXTENSION_NAME}]


def _load_jupyter_server_extension(serverapp):
    from .serverextension import load_extension
    load_extension(serverapp)


# Names that used to be importable from the package root. They are resolved on first access so
# that importing the package does not pull the server stack into the kernel.
_LAZY_ATTRIBUTES = {
    'PathService': ('jupyter_geppetto.service', 'PathService'),
    'RouteManager': ('jupyter_geppetto.webapi', 'RouteManager'),
    'GeppettoController': ('jupyter_geppetto.handlers', 'GeppettoController'),
    'TornadoGeppettoWebSocketHandler': ('jupyter_geppetto.websocket_connection', 'TornadoGeppettoWebSocketHandler'),
    # @deprecated alias of the synchronization module, still used as
    # ``from jupyter_geppetto import jupyter_geppetto`` by some applications
    'jupyter_geppetto': ('jupyter_geppetto.synchronization', None),
}


def __getattr__(name):
    try:
        module_name, attribute = _LAZY_ATTRIBUTES[name]
    except KeyError:
        raise AttributeError("module {!r} has no attribute {!r}".format(__name__, name)) from None
    module = import_module(module_name)
    value = module if attribute is None else getattr(module, attribute)
    globals()[name] = value
    return value
