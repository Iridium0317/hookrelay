"""Thin wrapper around SQS. A message body is just an event id."""
import boto3

from app import config


class Queue:
    def __init__(self) -> None:
        self.sqs = boto3.client("sqs", region_name=config.AWS_REGION,
                                endpoint_url=config.SQS_ENDPOINT_URL)
        self.url = self.sqs.create_queue(QueueName=config.QUEUE_NAME)["QueueUrl"]

    def send(self, event_id: str) -> None:
        self.sqs.send_message(QueueUrl=self.url, MessageBody=event_id)

    def receive(self, wait_seconds: int = 10) -> list[dict]:
        reply = self.sqs.receive_message(QueueUrl=self.url, MaxNumberOfMessages=10,
                                         WaitTimeSeconds=wait_seconds, VisibilityTimeout=60)
        return reply.get("Messages", [])

    def delete(self, message: dict) -> None:
        self.sqs.delete_message(QueueUrl=self.url, ReceiptHandle=message["ReceiptHandle"])

    def delay(self, message: dict, seconds: float) -> None:
        """Hide the message for `seconds`; SQS shows it again after that."""
        self.sqs.change_message_visibility(QueueUrl=self.url, ReceiptHandle=message["ReceiptHandle"],
                                           VisibilityTimeout=int(seconds))
