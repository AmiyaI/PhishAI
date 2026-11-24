# Scheduled practice pool filler: every run invokes the API function with a
# fixed task payload. The function generates at most one pool item per run,
# bounded by the daily "pool" quota (global_daily_pool_quota), and generates
# nothing once every cell (class, channel, tier) holds pool_stock_per_cell
# items. The rule always exists; it only fires when pool_filler_enabled.
resource "aws_cloudwatch_event_rule" "pool_filler" {
  name                = local.names.pool_filler_rule
  description         = "Stocks the shared practice pool: invokes the API function to generate at most one item per run."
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
