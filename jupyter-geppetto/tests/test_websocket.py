"""The Geppetto websocket served by the Jupyter server."""
import json

import pytest
from pygeppetto.api import outbound_messages as OutboundMessages
from pygeppetto.api.message_handler import GeppettoMessageHandler
from tornado.httpclient import HTTPClientError
from tornado.websocket import websocket_connect

from jupyter_geppetto import TornadoGeppettoWebSocketHandler

SERVLET_PATH = ("org.geppetto.frontend", "GeppettoServlet")


async def test_connection_receives_client_id_and_privileges(jp_ws_fetch):
    connection = await jp_ws_fetch(*SERVLET_PATH)
    first = json.loads(await connection.read_message())
    second = json.loads(await connection.read_message())
    assert first["type"] == OutboundMessages.CLIENT_ID
    assert second["type"] == OutboundMessages.USER_PRIVILEGES
    connection.close()


async def test_connection_answers_messages(jp_ws_fetch):
    connection = await jp_ws_fetch(*SERVLET_PATH)
    await connection.read_message()
    await connection.read_message()
    await connection.write_message(json.dumps({"type": "geppetto_version", "requestID": "r1"}))
    reply = json.loads(await connection.read_message())
    assert reply["type"] == OutboundMessages.GEPPETTO_VERSION
    assert reply["requestID"] == "r1"
    connection.close()


async def test_connection_requires_authentication(jp_serverapp, http_server_client, jp_base_url, jp_http_port):
    # http_server_client starts the test server; the connection itself carries no credentials
    url = "ws://localhost:{}{}{}".format(jp_http_port, jp_base_url, "/".join(SERVLET_PATH))
    with pytest.raises(HTTPClientError) as error:
        await websocket_connect(url)
    assert error.value.code == 403


def test_handler_can_be_driven_without_a_server():
    """Applications test their message handling by instantiating the handler without tornado."""

    class MockWebsocketHandler(TornadoGeppettoWebSocketHandler):

        def __init__(self):
            GeppettoMessageHandler.__init__(self)
            self.sent_messages = {}

        def send_message(self, requestID, return_msg_type, msg_data):
            self.sent_messages.setdefault(return_msg_type, []).append(msg_data)

    handler = MockWebsocketHandler()
    handler.open()
    assert set(handler.sent_messages) == {OutboundMessages.CLIENT_ID, OutboundMessages.USER_PRIVILEGES}
