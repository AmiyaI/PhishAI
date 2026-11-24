"""Lambda entry point. Configuration is validated on import, so a bad deploy fails at cold start.

Two kinds of event reach the function: HTTP API requests, resolved by the app, and the
scheduled pool filler's event, which EventBridge sends with a fixed input (infra/
scheduler.tf). An HTTP API event never has the filler's top level key (its request body
is under "body"), and only API Gateway and that one EventBridge rule may invoke the
function, so no request can start a fill this way.
"""

import os
from typing import Any

from aws_lambda_powertools.logging import correlation_paths
from aws_lambda_powertools.utilities.typing import LambdaContext

from phishai.api.app import create_app
from phishai.observability import logger
from phishai.settings import Settings
from phishai.wiring import build_services

settings = Settings.from_env(os.environ)
logger.setLevel(settings.log_level)
training, progression = build_services(settings)
app = create_app(training, progression)

# The scheduled filler's event: {"phishai": {"task": "stock-practice-pool"}}.
INTERNAL_EVENT_KEY = "phishai"
STOCK_POOL_TASK = "stock-practice-pool"


def internal_task(event: dict[str, Any]) -> str | None:
    """The internal task an event asks for, or None for an HTTP API event."""
    task = event.get(INTERNAL_EVENT_KEY)
    if not isinstance(task, dict):
        return None
    name = task.get("task")
    return name if isinstance(name, str) else None


# clear_state: the logger is module global and survives warm starts, so keys appended
# during one request must not reach the next one's records.
@logger.inject_lambda_context(
    correlation_id_path=correlation_paths.API_GATEWAY_HTTP, clear_state=True
)
def lambda_handler(event: dict[str, Any], context: LambdaContext) -> dict[str, Any]:
    task = internal_task(event)
    if task is None:
        return app.resolve(event, context)
    if task != STOCK_POOL_TASK:
        raise ValueError("unknown internal task")
    result = progression.stock_pool()
    # Counts only. "pool stock run" is a log metric (infra/function-contract.json).
    logger.info(
        "pool stock run", extra={"pool_outcome": result.outcome, "pool_adopted": result.adopted}
    )
    return {"outcome": result.outcome.value, "adopted": result.adopted}
