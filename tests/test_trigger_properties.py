"""
Property-based tests for Lambda_Trigger.

Feature: lambda-sqs-sns-pipeline
Property 1: Mensaje enviado contiene campos obligatorios válidos
Validates: Requirements 2.2, 2.3, 2.4
"""

import json
import os
from datetime import datetime
from unittest.mock import MagicMock, patch

from hypothesis import given, settings
from hypothesis import strategies as st

import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.trigger import handler


# Property 1: Mensaje enviado contiene campos obligatorios válidos
# For any invocation of Lambda_Trigger, the message sent to Source_Queue must be
# valid JSON containing "source" == "lambda-trigger" and a parseable ISO 8601 "timestamp".
@given(st.none())
@settings(max_examples=100)
def test_trigger_message_has_required_fields(event):
    """**Validates: Requirements 2.2, 2.3, 2.4**"""
    captured_body = {}

    def fake_send_message(**kwargs):
        captured_body["MessageBody"] = kwargs["MessageBody"]
        return {"MessageId": "test-id"}

    mock_sqs = MagicMock()
    mock_sqs.send_message.side_effect = fake_send_message

    with patch("src.trigger.boto3.client", return_value=mock_sqs):
        with patch.dict(os.environ, {"SOURCE_QUEUE_URL": "https://sqs.us-east-1.amazonaws.com/123456789/source-queue"}):
            handler(event, None)

    assert "MessageBody" in captured_body, "send_message was not called"

    body = json.loads(captured_body["MessageBody"])

    assert body["source"] == "lambda-trigger", (
        f"Expected source='lambda-trigger', got '{body.get('source')}'"
    )

    assert "timestamp" in body, "Message is missing 'timestamp' field"
    # Verify timestamp is parseable as ISO 8601
    datetime.fromisoformat(body["timestamp"])


# Property 2: Respuesta exitosa contiene el MessageId de SQS
# For any invocation of Lambda_Trigger where SQS returns a MessageId, the response
# must have statusCode==200 and body["messageId"] equal to that same MessageId.
@given(st.text(min_size=1))
@settings(max_examples=100)
def test_trigger_success_response_contains_message_id(message_id):
    """**Validates: Requirements 2.6**"""
    mock_sqs = MagicMock()
    mock_sqs.send_message.return_value = {"MessageId": message_id}

    with patch("src.trigger.boto3.client", return_value=mock_sqs):
        with patch.dict(os.environ, {"SOURCE_QUEUE_URL": "https://sqs.us-east-1.amazonaws.com/123456789/source-queue"}):
            response = handler(None, None)

    assert response["statusCode"] == 200, (
        f"Expected statusCode=200, got {response['statusCode']}"
    )
    assert response["body"]["messageId"] == message_id, (
        f"Expected messageId='{message_id}', got '{response['body'].get('messageId')}'"
    )
