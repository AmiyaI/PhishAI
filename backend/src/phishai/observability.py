"""The service's structured JSON logger. The handler sets its level from LOG_LEVEL."""

from aws_lambda_powertools import Logger

logger = Logger(service="phishai")
