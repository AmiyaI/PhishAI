"""The service's structured JSON logger. Log level comes from POWERTOOLS_LOG_LEVEL."""

from aws_lambda_powertools import Logger

logger = Logger(service="phishai")
