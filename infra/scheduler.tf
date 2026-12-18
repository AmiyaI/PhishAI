# Scheduled practice pool filler: every run invokes the API function with a
# fixed task payload. The pool's target is every template published once (the
# one-time seed publishes them all), so the filler publishes templates added
# to the library later and renders the clip of any pooled voice item that has
# none, one paid call per run, under its own daily cap
# (pool_filler_daily_quota) within the global pool quota, and pays nothing when
# there is nothing to do. The rule always exists; it only fires when
# pool_filler_enabled, which needs the seed first (variables.tf).
resource "aws_cloudwatch_event_rule" "pool_filler" {
  name                = local.names.pool_filler_rule
  description         = "Stocks the shared practice pool: invokes the API function for at most one paid call per run (a new template or a missing voice clip)."
  schedule_expression = var.pool_filler_schedule
  state               = var.pool_filler_enabled ? "ENABLED" : "DISABLED"
}

resource "aws_cloudwatch_event_target" "pool_filler" {
  rule      = aws_cloudwatch_event_rule.pool_filler.name
  target_id = "api-function"
  arn       = aws_lambda_function.api.arn
  input     = jsonencode({ phishai = { task = local.function_contract.internalTasks.stockPracticePool } })

  # A paid call is never retried automatically (a timed out call may still be
  # billed); the next scheduled run retries.
  retry_policy {
    maximum_retry_attempts       = 0
    maximum_event_age_in_seconds = 60
  }
}

resource "aws_lambda_permission" "pool_filler" {
  statement_id  = "AllowInvokeFromPoolFillerRule"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.api.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.pool_filler.arn
}

# Health canary. An idle API produces no metrics, so an alarm fed by requests
# alone cannot tell "nobody called" from "every call fails": dev's function
# failed at every cold start for a day while its 5xx and error alarms, with no
# traffic to count, went back to OK (docs/incidents.md). Every minute this
# rule invokes the function with the fixed health task, which needs the
# function's configuration to load (it is validated at import,
# backend/src/phishai/handler.py) and answers without calling any AWS
# service. Each run gives the function's Errors metric a data point, so
# aws_cloudwatch_metric_alarm.lambda_errors (monitoring.tf) stays in ALARM
# while the function cannot start, and a period with no data at all (the
# canary stopped) counts as breaching. About 43,200 invocations of a few
# milliseconds a month: a few cents a month per environment
# (docs/architecture.md, Monitoring). The rule needs no role and the function role no permission:
# the function's resource policy admits the rule.
resource "aws_cloudwatch_event_rule" "health_canary" {
  name                = local.names.health_canary_rule
  description         = "Invokes the API function's free health task every minute, so its error alarm sees an outage on an idle API."
  schedule_expression = local.health_canary_schedule
  state               = "ENABLED"
}

resource "aws_cloudwatch_event_target" "health_canary" {
  rule      = aws_cloudwatch_event_rule.health_canary.name
  target_id = "api-function"
  arn       = aws_lambda_function.api.arn
  input     = jsonencode({ phishai = { task = local.function_contract.internalTasks.healthCheck } })

  # The next run, a minute later, is the retry.
  retry_policy {
    maximum_retry_attempts       = 0
    maximum_event_age_in_seconds = 60
  }
}

resource "aws_lambda_permission" "health_canary" {
  statement_id  = "AllowInvokeFromHealthCanaryRule"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.api.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.health_canary.arn
}
