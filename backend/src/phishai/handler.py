"""Lambda entry point. Configuration is validated on import, so a bad deploy fails at cold start."""

import os
from typing import Any

from aws_lambda_powertools.logging import correlation_paths
from aws_lambda_powertools.utilities.typing import LambdaContext

from phishai.observability import logger
from phishai.settings import Settings
from phishai.wiring import build_app

settings = Settings.from_env(os.environ)
logger.setLevel(settings.log_level)
app = build_app(settings)


# clear_state: the logger is module global and survives warm starts, so keys appended
# during one request must not reach the next one's records.
@logger.inject_lambda_context(
    correlation_id_path=correlation_paths.API_GATEWAY_HTTP, clear_state=True
)
def lambda_handler(event: dict[str, Any], context: LambdaContext) -> dict[str, Any]:
    return app.resolve(event, context)
