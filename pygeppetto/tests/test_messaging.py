import json
from unittest.mock import Mock

from pygeppetto.api import outbound_messages as OutboundMessages
from pygeppetto.api.inbound_messages import InboundMessages
from pygeppetto.api.message_handler import GeppettoMessageHandler
from pygeppetto.api.messaging import TransportMessageFactory


# The Geppetto client shows an error to the user from the "message" field of an error payload
# (geppetto-client geppettoMiddleware: EventManager.geppettoError(payload.message)).

def test_generic_error_payload_has_message():
    transport = TransportMessageFactory.getTransportMessage('r1', OutboundMessages.ERROR, {'error': 'boom'})
    assert json.loads(transport.data) == {'error': 'boom', 'message': 'boom'}


def test_generic_error_keeps_explicit_message():
    transport = TransportMessageFactory.getTransportMessage('r1', OutboundMessages.ERROR, {'error': 'raw', 'message': 'shown'})
    assert json.loads(transport.data) == {'error': 'raw', 'message': 'shown'}


def test_generic_error_from_text_is_unchanged():
    transport = TransportMessageFactory.getTransportMessage('r1', OutboundMessages.ERROR, 'boom')
    assert json.loads(transport.data) == {'message': 'boom'}


def test_unexpected_handler_error_reaches_client_with_message():
    handler = GeppettoMessageHandler()
    sent = []
    handler.send_message_data = sent.append
    # What a request sees after a websocket reconnect when the connection's manager was lost.
    handler.resolveImportValue = Mock(side_effect=AttributeError("'NoneType' object has no attribute 'resolve_import_value'"))
    handler.handle_message({'type': InboundMessages.RESOLVE_IMPORT_VALUE, 'requestID': 'r1',
                            'data': json.dumps({'projectId': 1, 'experimentId': -1, 'path': 'nwbfile.x'})})
    errors = [m for m in sent if m['type'] == OutboundMessages.ERROR]
    assert len(errors) == 1 and errors[0]['requestID'] == 'r1'
    payload = json.loads(errors[0]['data'])
    assert payload['message'] == "'NoneType' object has no attribute 'resolve_import_value'"
    assert payload['error'] == payload['message']
