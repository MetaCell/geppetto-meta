"""Jupyter Server extension: mounts the Geppetto routes, the web client and the Geppetto websocket.

Only the Jupyter server imports this module (see ``jupyter_geppetto._load_jupyter_server_extension``).
"""
import logging
import os
from importlib import import_module
from importlib.metadata import entry_points

import tornado.web
from jupyter_server.auth.decorator import allow_unauthenticated
from jupyter_server.utils import url_path_join
from tornado.routing import Matcher
from tornado.web import StaticFileHandler
from traitlets import Unicode
from traitlets.config import Configurable

from . import settings
from .handlers import GeppettoController
from .service import PathService
from .utils import createNotebook
from .webapi import RouteManager
from .websocket_connection import TornadoGeppettoWebSocketHandler

#: Entry point group through which an application declares the module holding its routes
LIBRARY_ENTRY_POINT_GROUP = 'jupyter_geppetto.library'
#: Environment variable alternative to the ``GeppettoJupyter.library`` configuration
LIBRARY_ENV_VARIABLE = 'GEPPETTO_LIBRARY'


class GeppettoJupyter(Configurable):
    """Configuration of the Geppetto server extension."""

    library = Unicode(
        '',
        config=True,
        help="Comma separated list of the Python modules defining the application routes. "
             "When empty, the modules registered under the '{}' entry point group are used.".format(
                 LIBRARY_ENTRY_POINT_GROUP),
    )


class WebClientHandler(StaticFileHandler):
    """Serves the files of the web client. As for Jupyter's own static files, no login is required."""

    @allow_unauthenticated
    def get(self, *args, **kwargs):
        return super().get(*args, **kwargs)

    @allow_unauthenticated
    def head(self, *args, **kwargs):
        return super().head(*args, **kwargs)


def get_library_modules(serverapp):
    """Names of the application modules to import, in order of precedence of where they are declared."""
    configured = GeppettoJupyter(config=serverapp.config).library or os.environ.get(LIBRARY_ENV_VARIABLE, '')
    if not configured:
        # The loose --library=module flag of jupyter_geppetto 1.x
        legacy = serverapp.config.get('library')
        if legacy and isinstance(legacy, str):
            serverapp.log.warning(
                "The --library flag is deprecated: use --GeppettoJupyter.library=%s, "
                "the %s environment variable or the '%s' entry point group",
                legacy, LIBRARY_ENV_VARIABLE, LIBRARY_ENTRY_POINT_GROUP)
            configured = str(legacy)
    if configured:
        return [name.strip() for name in configured.split(',') if name.strip()]
    return [entry_point.value for entry_point in entry_points(group=LIBRARY_ENTRY_POINT_GROUP)]


def _add_routes(serverapp, routes, host_pattern='.*$', base_path='/'):
    serverapp.log.info('Adding routes starting at base path {}'.format(base_path))
    for route in routes:
        route_path = url_path_join(base_path, route.path)
        serverapp.log.info('Adding http route {}'.format(route_path))
        serverapp.web_app.add_handlers(host_pattern, [(route_path, route.handler)])
        if route_path[-1] != '/':
            serverapp.web_app.add_handlers(host_pattern, [(route_path + '/', route.handler)])
        else:
            serverapp.web_app.add_handlers(host_pattern, [(route_path[0:-1], route.handler)])


def _add_static_routes(serverapp, static_paths, host_pattern='.*$', base_path='/'):
    # The web client is served at the base path and under the context paths of the frontend
    prefixes = [''] + [context_path.strip('/') for context_path in settings.context_paths]
    for static_path in static_paths:
        for webapp_root_path in settings.webapp_root_paths:
            for prefix in prefixes:
                route_path = url_path_join(base_path, prefix, webapp_root_path, '(.*)')
                serverapp.log.info('Adding static http route {} pointing at {}'.format(route_path, static_path))
                serverapp.web_app.add_handlers(host_pattern, [(route_path, WebClientHandler, {"path": static_path})])


def init_routes(serverapp, base_path):
    _add_routes(serverapp, RouteManager.routes, settings.host_pattern, base_path)
    _add_static_routes(serverapp, RouteManager.static, settings.host_pattern, base_path)


class GeppettoServletMatcher(Matcher):

    def match(self, request):
        name = settings.geppetto_servlet_path_name
        if name == request.path[-len(name):]:
            return {}


class BasePathRecognitionMatcher(Matcher):
    '''Allows adding routes dynamically starting to the first call to /geppetto.
    Starts as a catch-all then turns off after all the routes are added.

    @deprecated only used when settings.dynamic_base_path is set: routes are otherwise
    mounted at the base url of the server.'''

    def __init__(self, serverapp):
        self.paths = []
        self.serverapp = serverapp

    def match(self, request):
        path = request.path
        home_page = settings.home_page

        if home_page not in path:
            return None  # We activate the path initialization only for the first home call

        base_path = path.split(home_page)[0]
        if not base_path or base_path[0] != '/':
            base_path = '/' + base_path

        if base_path in self.paths:
            return None  # Skip already added base path

        self.paths.append(base_path)
        self.serverapp.log.info('New context path found: {}. Relative routes will be added.'.format(base_path))
        init_routes(self.serverapp, base_path)
        return {}


class RetryHandler(tornado.web.RequestHandler):

    @allow_unauthenticated
    def get(self):
        self.redirect(self.request.uri)


def load_extension(serverapp):
    try:
        serverapp.log.info("Starting Geppetto Jupyter extension")
        logging.info = serverapp.log.info
        logging.debug = serverapp.log.debug
        logging.error = serverapp.log.error

        if settings.debug:
            serverapp.log_level = 'DEBUG'
        RouteManager.initNotebookApp(serverapp)

        if not os.path.exists(settings.notebook_path):
            serverapp.log.info("Creating notebook {}".format(settings.notebook_path))
            createNotebook(settings.notebook_path)
        else:
            serverapp.log.info("Using notebook {}".format(settings.notebook_path))

        # Base routes first, then the ones of the application modules
        RouteManager.add_controller(GeppettoController)
        RouteManager.add_web_client(PathService.get_webapp_directory())
        for module_name in get_library_modules(serverapp):
            serverapp.log.info('Initializing library module {}'.format(module_name))
            import_module(module_name)  # Here the module should add its routes to the RouteManager

        web_app = serverapp.web_app
        if settings.dynamic_base_path:
            web_app.add_handlers(settings.host_pattern, [(BasePathRecognitionMatcher(serverapp), RetryHandler)])
        else:
            init_routes(serverapp, web_app.settings.get('base_url', '/'))
        web_app.add_handlers(settings.host_pattern, [(GeppettoServletMatcher(), TornadoGeppettoWebSocketHandler)])

        serverapp.log.info("Geppetto Jupyter extension is running!")

    except Exception:
        serverapp.log.error('Error on Geppetto Server extension')
        raise
