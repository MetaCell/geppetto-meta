'''
Define decorators to easily define action controllers

This module is imported by the applications to declare their routes, possibly from within the
notebook kernel. It does not import the Jupyter server: the tornado handler of a route is built
the first time it is requested, which happens when the server extension mounts the routes.
'''
import logging
import sys


def export(fn):
    '''Decorator to add to the __all__ variable'''
    mod = sys.modules[fn.__module__]
    if not hasattr(mod, '__all__'):
        mod.__all__ = []
    mod.__all__.append(fn.__name__)
    return fn


class METHODS:
    GET = 'get'
    POST = 'post'
    PUT = 'put'
    DELETE = 'delete'


class HandlerType(type):
    '''Just a recognizable metaclass'''
    pass


def _argument_names(fn):
    '''Names of the declared parameters of fn (local variables excluded)'''
    code = fn.__code__
    return code.co_varnames[:code.co_argcount + code.co_kwonlyargcount]


def build_handler(path, method, fn, headers=None):
    '''Build the tornado handler class which runs fn for the given http method.

    The handler is a Jupyter Server handler and requires an authenticated user.
    '''
    from jupyter_server.base.handlers import JupyterHandler
    from tornado import web

    headers = headers or {}

    def handlerFn(self, *args):
        logging.info('Calling {}'.format(fn.__name__))
        function_arguments = _argument_names(fn)
        kwargs = {name: self.get_query_argument(name)
                  for name in function_arguments[len(args) + 1:]
                  if self.get_query_argument(name, None) != None
                  }
        kwargs.update({name: self.get_body_argument(name)
                       for name in function_arguments[len(args) + 1:]
                       if self.get_body_argument(name, None) != None
                       })
        logging.debug('Positional arguments: {}'.format(args))
        logging.debug('Keyword arguments: {}'.format(kwargs))
        value = fn(self, *args, **kwargs)

        for hname, hvalue in headers.items():
            self.set_header(hname, hvalue)
        if value is not None:
            self.finish(value)

    handlerFn.__name__ = method
    handlerFn.__doc__ = fn.__doc__
    return HandlerType(path, (JupyterHandler,), {method: web.authenticated(handlerFn)})


class Route:
    '''A path and the handler serving it.

    Routes created by the action decorators hold the decorated function and build their handler
    lazily; routes can also be created from an existing tornado handler class.
    '''

    def __init__(self, path, handler=None, method=None, fn=None, headers=None):
        self.path = path
        self.method = method
        self.fn = fn
        self.headers = headers or {}
        self._handler = handler

    @property
    def handler(self):
        if self._handler is None:
            self._handler = build_handler(self.path, self.method, self.fn, self.headers)
        return self._handler


@export
class RouteManager:
    '''Gives an access point to define routes and relates controllers/handlers'''
    routes = []
    static = []

    @classmethod
    def initNotebookApp(cls, nbapp):
        cls.nbapp = nbapp

    @classmethod
    def add_routes(cls, routes):
        cls.routes += routes

    @classmethod
    def add_route(cls, path, handler):
        cls.routes.append(Route(path, handler))

    @classmethod
    def add_controller(cls, controller_class):
        '''A controller is a class which defined the actions as methods decorated with tornado_action decorators
        (get, post, or custom)'''
        cls.routes += [c for c in controller_class.__dict__.values()
                       if type(c) == Route and c not in cls.routes]

    @classmethod
    def add_web_client(cls, files_path):
        if files_path not in cls.static:
            cls.static.append(files_path)


def tornado_action(method, path, headers={}):
    '''Annotation to build a tornado web handler on a function or method'''

    assert method in (getattr(METHODS, m) for m in dir(METHODS)), \
        'Method {} not allowed. Should be one of {}'.format(
            method, tuple(getattr(METHODS, m) for m in dir(METHODS) if not '_' in m))

    def real_decorator(fn):
        return Route(path, method=method, fn=fn, headers=headers)

    return real_decorator


@export
def get(path, headers={}):
    '''Annotation for get actions.
    Parameters are taken first from the path wildcard pieces (.*), then from the query string. Query string parameters
    must have the same name of decorated function arguments.
    '''
    return tornado_action(METHODS.GET, path, headers)


@export
def post(path, headers={}):
    '''Annotation for post actions'''
    return tornado_action(METHODS.POST, path, headers)
