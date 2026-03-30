"""
Unit tests for structural validation of the CloudFormation template.
Validates: Requirements 1.1, 1.2, 2.1, 2.7, 3.1, 3.2, 3.4, 4.1, 4.3, 4.4, 4.5, 5.4
"""
import os
import yaml
import pytest


# Register CloudFormation intrinsic function tags so yaml.safe_load can parse them.
# Each tag is treated as an opaque scalar/sequence/mapping — we only care about
# the static structure of the template, not the resolved runtime values.
def _cfn_constructor(loader, tag_suffix, node):
    if isinstance(node, yaml.ScalarNode):
        return loader.construct_scalar(node)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node)
    return loader.construct_mapping(node)


yaml.add_multi_constructor("!", _cfn_constructor, Loader=yaml.SafeLoader)


@pytest.fixture(scope="module")
def template():
    path = os.path.join(os.path.dirname(__file__), "..", "template.yaml")
    with open(path) as f:
        return yaml.safe_load(f)


@pytest.fixture(scope="module")
def resources(template):
    return template["Resources"]


# --- Resource type counts ---

def test_lambda_function_count(resources):
    types = [r["Type"] for r in resources.values()]
    assert types.count("AWS::Lambda::Function") == 2


def test_sqs_queue_count(resources):
    types = [r["Type"] for r in resources.values()]
    assert types.count("AWS::SQS::Queue") == 4


def test_sns_topic_count(resources):
    types = [r["Type"] for r in resources.values()]
    assert types.count("AWS::SNS::Topic") == 1


def test_sns_subscription_count(resources):
    types = [r["Type"] for r in resources.values()]
    assert types.count("AWS::SNS::Subscription") == 1


def test_event_source_mapping_count(resources):
    types = [r["Type"] for r in resources.values()]
    assert types.count("AWS::Lambda::EventSourceMapping") == 1


# --- Outputs ---

def test_outputs_present(template):
    outputs = template.get("Outputs", {})
    expected = [
        "SourceQueueUrl",
        "SourceQueueArn",
        "SnsTopicArn",
        "DestinationQueueUrl",
        "DestinationQueueArn",
    ]
    for key in expected:
        assert key in outputs, f"Missing output: {key}"


# --- Lambda configuration ---

def test_lambda_trigger_runtime(resources):
    props = resources["LambdaTrigger"]["Properties"]
    assert props["Runtime"] == "python3.12"


def test_lambda_trigger_source_queue_url_env(resources):
    env_vars = resources["LambdaTrigger"]["Properties"]["Environment"]["Variables"]
    assert "SOURCE_QUEUE_URL" in env_vars


def test_lambda_processor_sns_topic_arn_env(resources):
    env_vars = resources["LambdaProcessor"]["Properties"]["Environment"]["Variables"]
    assert "SNS_TOPIC_ARN" in env_vars


# --- IAM: LambdaTriggerRole inline policy ---

def test_lambda_trigger_role_only_sqs_send_message(resources):
    policies = resources["LambdaTriggerRole"]["Properties"]["Policies"]
    all_actions = []
    for policy in policies:
        for stmt in policy["PolicyDocument"]["Statement"]:
            actions = stmt["Action"]
            if isinstance(actions, str):
                all_actions.append(actions)
            else:
                all_actions.extend(actions)
    assert all_actions == ["sqs:SendMessage"], (
        f"Expected only ['sqs:SendMessage'], got {all_actions}"
    )


# --- Queue configuration ---

def test_source_queue_not_fifo(resources):
    props = resources["SourceQueue"].get("Properties", {})
    assert props.get("FifoQueue") is not True


def test_destination_queue_not_fifo(resources):
    props = resources["DestinationQueue"].get("Properties", {})
    assert props.get("FifoQueue") is not True


def test_source_queue_redrive_policy(resources):
    redrive = resources["SourceQueue"]["Properties"]["RedrivePolicy"]
    assert redrive["maxReceiveCount"] == 3


def test_destination_queue_redrive_policy(resources):
    redrive = resources["DestinationQueue"]["Properties"]["RedrivePolicy"]
    assert redrive["maxReceiveCount"] == 3


# --- Queue policy ---

def test_destination_queue_policy_allows_sqs_send_message(resources):
    stmts = resources["DestinationQueuePolicy"]["Properties"]["PolicyDocument"]["Statement"]
    actions = []
    for stmt in stmts:
        action = stmt["Action"]
        if isinstance(action, str):
            actions.append(action)
        else:
            actions.extend(action)
    assert "sqs:SendMessage" in actions


# --- SNS Subscription ---

def test_sns_subscription_protocol_sqs(resources):
    props = resources["SnsSubscription"]["Properties"]
    assert props["Protocol"] == "sqs"
