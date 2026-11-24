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
  input     = jsonencode({ phishai = { task = "stock-practice-pool" } })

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
