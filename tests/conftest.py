import pytest


@pytest.fixture
def mock_sqs_client(mocker):
    """Mock boto3 SQS client."""
    mock = mocker.MagicMock()
    mocker.patch("boto3.client", return_value=mock)
    return mock


@pytest.fixture
def mock_sns_client(mocker):
    """Mock boto3 SNS client."""
    mock = mocker.MagicMock()
    mocker.patch("boto3.client", return_value=mock)
    return mock
