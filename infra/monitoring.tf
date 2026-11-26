# The account wide monthly budget is not here: it must exist once per account,
# whatever the number of environments, so infra/bootstrap owns it.

resource "aws_sns_topic" "alerts" {
  #checkov:skip=CKV_AWS_26:CloudWatch alarms cannot publish to a topic encrypted with the AWS managed SNS key, and a customer managed key adds a fixed monthly fee. Messages are alarm state changes with no sensitive data.
  name = local.names.alerts_topic
}

resource "aws_sns_topic_policy" "alerts" {
  arn = aws_sns_topic.alerts.arn

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "AllowAlarmsFromThisEnvironment"
        Effect    = "Allow"
        Principal = { Service = "cloudwatch.amazonaws.com" }
        Action    = "sns:Publish"
        Resource  = aws_sns_topic.alerts.arn
        Condition = {
          StringEquals = { "aws:SourceAccount" = local.account_id }
          # Exactly this environment's alarms (infra/modules/names).
          ArnEquals = { "aws:SourceArn" = module.names.arns.alarms }
        }
      },
    ]
  })
}

resource "aws_sns_topic_subscription" "alerts_email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

# The health canary (scheduler.tf) invokes the function every minute, so this
# metric has a data point in every period whether or not anyone uses the API,
# and the alarm stays in ALARM while the function fails (an import error
# fails every invocation, the canary's too). A period with no data point
# means the canary itself stopped, which hides the next outage, so missing
# data is breaching.
resource "aws_cloudwatch_metric_alarm" "lambda_errors" {
  alarm_name          = module.names.alarms.lambda_errors
  alarm_description   = "The API function returned errors, or its health canary did not run (no data). Read the function's log for the error; infra/README.md, Function cannot start."
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  dimensions          = { FunctionName = aws_lambda_function.api.function_name }
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "breaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}

resource "aws_cloudwatch_metric_alarm" "lambda_throttles" {
  alarm_name          = module.names.alarms.lambda_throttles
  alarm_description   = "The API function hit its reserved concurrency."
  namespace           = "AWS/Lambda"
  metric_name         = "Throttles"
  dimensions          = { FunctionName = aws_lambda_function.api.function_name }
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}

# Only requests produce this metric (the canary invokes the function
# directly), and a period without requests says nothing about health, so the
# alarm keeps its last state through idle periods ("ignore") and returns to OK
# only when requests are answered without a 5xx again, instead of reading an
# idle, broken API as healthy.
resource "aws_cloudwatch_metric_alarm" "api_5xx" {
  alarm_name          = module.names.alarms.api_5xx
  alarm_description   = "The HTTP API returned 5xx responses. It stays in ALARM until requests succeed again."
  namespace           = "AWS/ApiGateway"
  metric_name         = "5xx"
  dimensions          = { ApiId = aws_apigatewayv2_api.main.id, Stage = aws_apigatewayv2_stage.default.name }
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "ignore"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}

# A retired, renamed or inaccessible model fails every model call, as a 502 or
# a 500, and the original outage of this app was exactly that. The backend
# writes one "upstream model failure" record per failed Converse call
# (function-contract.json, logMetrics); this counts them.
resource "aws_cloudwatch_log_metric_filter" "upstream_model_failures" {
  name           = local.names.upstream_model_failures
  log_group_name = aws_cloudwatch_log_group.lambda.name
  pattern        = "{ $.message = \"${local.upstream_model_failure.message}\" }"

  metric_transformation {
    name      = local.upstream_model_failure.metricName
    namespace = local.metrics_namespace
    value     = "1"
    unit      = "Count"
  }
}

resource "aws_cloudwatch_metric_alarm" "upstream_model_failures" {
  alarm_name          = module.names.alarms.upstream_model_failures
  alarm_description   = "Model calls failed (Bedrock throttling, timeouts, unusable output, or a model that is retired or not accessible). Check the function's \"${local.upstream_model_failure.message}\" records for the error code."
  namespace           = local.metrics_namespace
  metric_name         = local.upstream_model_failure.metricName
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]

  depends_on = [aws_cloudwatch_log_metric_filter.upstream_model_failures]
}

# Pool items not judged under the content rules in force (published under earlier
# rules or facts, or before descriptors recorded their company and premise) are never served or
# replaced until the owner's free revalidation (backend/scripts/seed_practice_pool.py
# --backfill) judges their stored scenarios. Every pool read that finds any writes one
# "pool items unverified" record with their count (function-contract.json,
# logMetrics), so the alarm says the revalidation is due and clears once it has run.
resource "aws_cloudwatch_log_metric_filter" "pool_items_unverified" {
  name           = local.names.pool_items_unverified
  log_group_name = aws_cloudwatch_log_group.lambda.name
  pattern        = "{ $.message = \"${local.pool_items_unverified.message}\" }"

  metric_transformation {
    name      = local.pool_items_unverified.metricName
    namespace = local.metrics_namespace
    value     = "1"
    unit      = "Count"
  }
}

resource "aws_cloudwatch_metric_alarm" "pool_items_unverified" {
  alarm_name          = module.names.alarms.pool_items_unverified
  alarm_description   = "Practice pool items are not judged under the content rules in force, so they are not served. Run backend/scripts/seed_practice_pool.py --backfill (free) for this environment."
  namespace           = local.metrics_namespace
  metric_name         = local.pool_items_unverified.metricName
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]

  depends_on = [aws_cloudwatch_log_metric_filter.pool_items_unverified]
}

# The waitlist has a fixed maximum size (waitlist_max_entries) so a flood
# cannot grow it without bound. From 90 percent of it, every join writes one
# "waitlist near capacity" record with counts only (function-contract.json,
# logMetrics), so the owner hears before the list is full and can export,
# raise the size or switch sign up back to open (infra/README.md, Waitlist).
# A join whose count could not be read after its admission was decided writes
# "waitlist count unreadable" instead (the join is still answered as decided):
# nearness is then unknown, so the same metric counts it and the alarm fails
# towards telling the owner.
resource "aws_cloudwatch_log_metric_filter" "waitlist_near_capacity" {
  name           = local.names.waitlist_near_capacity
  log_group_name = aws_cloudwatch_log_group.lambda.name
  pattern        = "{ $.message = \"${local.waitlist_near_capacity.message}\" || $.message = \"${local.waitlist_near_capacity.unknownCountMessage}\" }"

  metric_transformation {
    name      = local.waitlist_near_capacity.metricName
    namespace = local.metrics_namespace
    value     = "1"
    unit      = "Count"
  }
}

resource "aws_cloudwatch_metric_alarm" "waitlist_near_capacity" {
  alarm_name          = module.names.alarms.waitlist_near_capacity
  alarm_description   = "The waitlist holds at least 90 percent of waitlist_max_entries, or a join could not read the count afterwards (run the script's count); at 100 percent every join is refused. Repeats and caught bots use slots too, and nothing returns them while the list is live: raise waitlist_max_entries or set signup_mode back to open (infra/README.md, Waitlist)."
  namespace           = local.metrics_namespace
  metric_name         = local.waitlist_near_capacity.metricName
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]

  depends_on = [aws_cloudwatch_log_metric_filter.waitlist_near_capacity]
}

# Every waitlist request is refused with 429 once the global daily waitlist
# limit (waitlist_global_daily_quota) is used up, until midnight UTC: real
# visitors are being turned away, perhaps by a flood from many networks. The
# function logs one "waitlist daily limit reached" record per refusal
# (function-contract.json, logMetrics), so the owner hears the same day and can
# raise the limit or look at the traffic (infra/README.md, Waitlist).
resource "aws_cloudwatch_log_metric_filter" "waitlist_daily_limit_reached" {
  name           = local.names.waitlist_daily_limit_reached
  log_group_name = aws_cloudwatch_log_group.lambda.name
  pattern        = "{ $.message = \"${local.waitlist_daily_limit_reached.message}\" }"

  metric_transformation {
    name      = local.waitlist_daily_limit_reached.metricName
    namespace = local.metrics_namespace
    value     = "1"
    unit      = "Count"
  }
}

resource "aws_cloudwatch_metric_alarm" "waitlist_daily_limit_reached" {
  alarm_name          = module.names.alarms.waitlist_daily_limit_reached
  alarm_description   = "The waitlist's global daily limit is used up: every join is refused with 429 until midnight UTC, real visitors included. Check the traffic, then raise waitlist_global_daily_quota or wait for the reset."
  namespace           = local.metrics_namespace
  metric_name         = local.waitlist_daily_limit_reached.metricName
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]

  depends_on = [aws_cloudwatch_log_metric_filter.waitlist_daily_limit_reached]
}

# A scheduled run that EventBridge could not deliver to the function (for
# example a missing permission or a throttled invocation). Errors inside the
# function are covered by lambda_errors.
resource "aws_cloudwatch_metric_alarm" "pool_filler_failures" {
  alarm_name          = module.names.alarms.pool_filler_failures
  alarm_description   = "The practice pool filler rule failed to invoke the API function."
  namespace           = "AWS/Events"
  metric_name         = "FailedInvocations"
  dimensions          = { RuleName = aws_cloudwatch_event_rule.pool_filler.name }
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}
