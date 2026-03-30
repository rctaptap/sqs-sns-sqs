import json
import os
from unittest.mock import MagicMock, patch

import pytest

from src.trigger import handler


def test_sqs_exception_returns_500_with_error_field():
    """Cuando SQS lanza excepción, la respuesta tiene statusCode=500 y campo error en el body.
    Validates: Requirements 2.4, 2.5
    """
    mock_sqs = MagicMock()
    mock_sqs.send_message.side_effect = Exception("SQS error")

    with patch.dict(os.environ, {"SOURCE_QUEUE_URL": "https://sqs.us-east-1.amazonaws.com/123/test-queue"}):
        with patch("src.trigger.boto3.client", return_value=mock_sqs):
            response = handler({}, {})

    assert response["statusCode"] == 500
    assert "error" in response["body"]


def test_message_source_is_lambda_trigger():
    """El campo source del mensaje enviado es exactamente "lambda-trigger".
    Validates: Requirements 2.4
    """
    mock_sqs = MagicMock()
    mock_sqs.send_message.return_value = {"MessageId": "test-id-123"}

    with patch.dict(os.environ, {"SOURCE_QUEUE_URL": "https://sqs.us-east-1.amazonaws.com/123/test-queue"}):
        with patch("src.trigger.boto3.client", return_value=mock_sqs):
            handler({}, {})

    call_kwargs = mock_sqs.send_message.call_args[1]
    body = call_kwargs["MessageBody"]
    assert json.loads(body)["source"] == "lambda-trigger"
