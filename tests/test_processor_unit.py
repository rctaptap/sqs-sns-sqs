import os
import pytest
from unittest.mock import MagicMock, patch, call


def make_sqs_event(bodies):
    return {
        "Records": [{"body": body} for body in bodies]
    }


def test_sns_publish_exception_propagates():
    """Si sns.publish lanza excepción, la excepción se propaga (no se captura).
    Validates: Requirements 3.3, 3.5
    """
    event = make_sqs_event(["test-body"])
    with patch.dict(os.environ, {"SNS_TOPIC_ARN": "arn:aws:sns:us-east-1:123456789012:test-topic"}):
        with patch("src.processor.sns.publish", side_effect=Exception("SNS error")):
            from src.processor import handler
            with pytest.raises(Exception, match="SNS error"):
                handler(event, None)


def test_handler_processes_multiple_records():
    """El handler procesa correctamente un evento SQS con múltiples registros.
    Validates: Requirements 3.3
    """
    bodies = ["body-one", "body-two", "body-three"]
    event = make_sqs_event(bodies)
    topic_arn = "arn:aws:sns:us-east-1:123456789012:test-topic"

    with patch.dict(os.environ, {"SNS_TOPIC_ARN": topic_arn}):
        mock_publish = MagicMock()
        with patch("src.processor.sns.publish", mock_publish):
            from src.processor import handler
            handler(event, None)

    assert mock_publish.call_count == 3
    expected_calls = [
        call(TopicArn=topic_arn, Message=body)
        for body in bodies
    ]
    mock_publish.assert_has_calls(expected_calls)
