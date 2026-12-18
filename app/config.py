import os

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/hookrelay")
QUEUE_NAME = os.getenv("QUEUE_NAME", "deliveries")
SQS_ENDPOINT_URL = os.getenv("SQS_ENDPOINT_URL") or None  # unset = real AWS
AWS_REGION = os.getenv("AWS_REGION", "us-west-2")
DELIVERY_TIMEOUT_SECONDS = float(os.getenv("DELIVERY_TIMEOUT_SECONDS", "5"))
WORKER_CONCURRENCY = int(os.getenv("WORKER_CONCURRENCY", "10"))  # messages handled at the same time per worker
