import os
import boto3

sns = boto3.client("sns")


def handler(event, context):
    topic_arn = os.environ["SNS_TOPIC_ARN"]
    for record in event["Records"]:
        body = record["body"]
        sns.publish(TopicArn=topic_arn, Message=body)
