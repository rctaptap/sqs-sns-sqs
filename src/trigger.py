import json
import os
from datetime import datetime, timezone

import boto3


def handler(event, context):
    try:
        queue_url = os.environ["SOURCE_QUEUE_URL"]
        message = {
            "source": "lambda-trigger",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "payload": {},
        }
        sqs = boto3.client("sqs")
        response = sqs.send_message(
            QueueUrl=queue_url,
            MessageBody=json.dumps(message),
        )
        return {
            "statusCode": 200,
            "body": {
                "messageId": response["MessageId"],
                "message": "Message sent successfully",
            },
        }
    except Exception as e:
        return {
            "statusCode": 500,
            "body": {"error": str(e)},
        }
