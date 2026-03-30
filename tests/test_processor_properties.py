"""
Property-based tests for Lambda_Processor.

Feature: lambda-sqs-sns-pipeline
Property 3: Lambda_Processor preserva el contenido del mensaje
Validates: Requirements 3.3, 5.2
"""

import json
import os
from unittest.mock import MagicMock, patch

from hypothesis import given, settings
from hypothesis import strategies as st

import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.processor import handler


# Property 3: Lambda_Processor preserva el contenido del mensaje
# For any SQS event received by Lambda_Processor with a valid message body,
# the message published to SNS_Topic must contain exactly the same body,
# without modifications or field loss.
@given(st.dictionaries(st.text(), st.text()))
@settings(max_examples=100)
def test_processor_preserves_message_body(message_body):
    """**Validates: Requirements 3.3, 5.2**"""
    event = {"Records": [{"body": json.dumps(message_body)}]}

    mock_sns_publish = MagicMock()

    with patch("src.processor.sns.publish", mock_sns_publish):
        with patch.dict(os.environ, {"SNS_TOPIC_ARN": "arn:aws:sns:us-east-1:123456789:test-topic"}):
            handler(event, None)

    mock_sns_publish.assert_called_once()
    call_kwargs = mock_sns_publish.call_args.kwargs

    assert call_kwargs["Message"] == json.dumps(message_body), (
        f"Expected Message='{json.dumps(message_body)}', got '{call_kwargs.get('Message')}'"
    )
