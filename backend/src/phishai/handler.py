"""Lambda entry point. Configuration is validated on import, so a bad deploy fails at cold start.

Two kinds of event reach the function: HTTP API requests, resolved by the app, and the
scheduled rules' events, which EventBridge sends with a fixed input (infra/scheduler.tf):
the pool filler's and the health canary's. An HTTP API event never has their top level
key (its request body is under "body", headers and query under their own keys), so no
HTTP request can start a fill. An event that carries the key must be exactly one of those
inputs; one that also carries anything else, such as HTTP fields, is refused.

Who can invoke. The function's resource policy lets API Gateway and the two EventBridge
rules (the pool filler and the health canary) invoke it, but that policy is not an
exclusive allowlist: a principal in the same account whose own IAM policy allows
lambda:InvokeFunction can invoke it directly, with any event. The trust assumption is
therefore that every such principal is the owner's (the deploy roles are denied
invocation, infra/bootstrap/iam.tf). Such a caller could run a stock run, which the
filler's own daily cap and the global pool quota still bound.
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
training, progression, waitlist, b2b = build_services(settings)
app = create_app(training, progression, waitlist, b2b)

# The scheduled rules' events (infra/scheduler.tf), {"phishai": {"task": <task>}}, with the
# task names of infra/function-contract.json (internalTasks).
INTERNAL_EVENT_KEY = "phishai"
STOCK_POOL_TASK = "stock-practice-pool"
# The health canary's task: answered once the configuration has loaded (at import, above),
# with no AWS call, so its runs cost nothing beyond the invocation and fail exactly when
# the function cannot start.
HEALTH_CHECK_TASK = "health-check"


def internal_task(event: dict[str, Any]) -> str | None:
    """The internal task an event asks for, or None for an HTTP API event. Raises
    ValueError for an event that carries the internal key in any other shape than the
    filler's exact input (a mixed or malformed envelope)."""
    if INTERNAL_EVENT_KEY not in event:
        return None
    task = event[INTERNAL_EVENT_KEY]
    if (
        set(event) != {INTERNAL_EVENT_KEY}
        or not isinstance(task, dict)
        or set(task) != {"task"}
        or not isinstance(task["task"], str)
    ):
        raise ValueError("malformed internal event")
    return task["task"]


# clear_state: the logger is module global and survives warm starts, so keys appended
# during one request must not reach the next one's records.
@logger.inject_lambda_context(
    correlation_id_path=correlation_paths.API_GATEWAY_HTTP, clear_state=True
)
def lambda_handler(event: dict[str, Any], context: LambdaContext) -> dict[str, Any]:
    task = internal_task(event)
    if task is None:
        return app.resolve(event, context)
    if task == HEALTH_CHECK_TASK:
        return {"status": "ok"}
    if task != STOCK_POOL_TASK:
        raise ValueError("unknown internal task")
    result = progression.stock_pool()
    # Counts only. "pool stock run" is a log metric (infra/function-contract.json).
    logger.info(
        "pool stock run", extra={"pool_outcome": result.outcome, "pool_adopted": result.adopted}
    )
    return {"outcome": result.outcome.value, "adopted": result.adopted}
