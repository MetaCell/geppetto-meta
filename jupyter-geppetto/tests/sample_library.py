"""Stand-in for an application module (netpyne_ui, nwb_explorer...): registers its routes on import."""
from jupyter_geppetto.webapi import RouteManager, get, post


class SampleController:

    @get('/api/echo')
    def echo(handler, text, times='1'):
        unused_local = 'query arguments must not be matched against local variables'  # noqa: F841
        return ' '.join([text] * int(times))

    @get('/api/data', {'Content-type': 'application/octet-stream'})
    def data(handler):
        return b'\x00\x01\x02'

    @get('/api/whoami')
    def whoami(handler):
        return {'authenticated': handler.current_user is not None}

    @post('/api/submit')
    def submit(handler, value):
        return {'received': value}


RouteManager.add_controller(SampleController)
