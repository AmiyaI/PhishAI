# The scheduled practice pool filler of the stack in the prod environment, asserted
# against a mocked AWS provider. No AWS credentials are needed and nothing is
# created. The dev environment, and what keeps the two apart, is in
# environments.tftest.hcl.

mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = {
      account_id = "111122223333"
    }
  }

  mock_data "aws_partition" {
    defaults = {
      partition  = "aws"
      dns_suffix = "amazonaws.com"
    }
  }

  mock_data "aws_route53_zone" {
    defaults = {
      zone_id = "Z0EXAMPLE0ZONE"
      name    = "phishai.co"
    }
  }

  mock_data "aws_iam_policy" {
    defaults = {
      arn = "arn:aws:iam::111122223333:policy/phishai-prod-lambda-boundary"
    }
  }

  mock_resource "aws_dynamodb_table" {
    defaults = {
      arn = "arn:aws:dynamodb:us-east-1:111122223333:table/phishai-prod"
    }
  }

  mock_resource "aws_s3_bucket" {
    defaults = {
      arn                         = "arn:aws:s3:::phishai-prod-audio-111122223333"
      id                          = "phishai-prod-audio-111122223333"
      bucket_regional_domain_name = "phishai-prod-audio-111122223333.s3.us-east-1.amazonaws.com"
    }
  }

  mock_resource "aws_cloudwatch_log_group" {
    defaults = {
      arn = "arn:aws:logs:us-east-1:111122223333:log-group:/aws/lambda/phishai-prod-api"
    }
  }

  mock_resource "aws_bedrock_guardrail" {
    defaults = {
      guardrail_arn = "arn:aws:bedrock:us-east-1:111122223333:guardrail/gr0example"
      guardrail_id  = "gr0example"
    }
  }

  mock_resource "aws_bedrock_guardrail_version" {
    defaults = {
      version = "1"
    }
  }

  mock_resource "aws_iam_role" {
    defaults = {
      arn = "arn:aws:iam::111122223333:role/phishai-prod-api"
    }
  }

  mock_resource "aws_lambda_function" {
    defaults = {
      arn        = "arn:aws:lambda:us-east-1:111122223333:function:phishai-prod-api"
      invoke_arn = "arn:aws:apigateway:us-east-1:lambda:path/2015-03-31/functions/arn:aws:lambda:us-east-1:111122223333:function:phishai-prod-api/invocations"
    }
  }

  mock_resource "aws_apigatewayv2_api" {
    defaults = {
      id            = "api0example"
      execution_arn = "arn:aws:execute-api:us-east-1:111122223333:api0example"
      api_endpoint  = "https://api0example.execute-api.us-east-1.amazonaws.com"
    }
  }

  mock_resource "aws_apigatewayv2_authorizer" {
    defaults = {
      id = "authz0example"
    }
  }

  mock_resource "aws_cognito_user_pool" {
    defaults = {
      id       = "us-east-1_EXAMPLE"
      arn      = "arn:aws:cognito-idp:us-east-1:111122223333:userpool/us-east-1_EXAMPLE"
      endpoint = "cognito-idp.us-east-1.amazonaws.com/us-east-1_EXAMPLE"
    }
  }

  mock_resource "aws_cognito_user_pool_client" {
    defaults = {
      id = "exampleclientid0123456789"
    }
  }

  mock_resource "aws_acm_certificate" {
    defaults = {
      arn = "arn:aws:acm:us-east-1:111122223333:certificate/00000000-0000-0000-0000-000000000000"
      domain_validation_options = [
        {
          domain_name           = "api.phishai.co"
          resource_record_name  = "_example.api.phishai.co."
          resource_record_type  = "CNAME"
          resource_record_value = "_example.acm-validations.aws."
        }
      ]
    }
  }

  mock_resource "aws_apigatewayv2_domain_name" {
    defaults = {
      # Mocked per block element: only the computed attributes.
      domain_name_configuration = {
        hosted_zone_id     = "Z1UJRXOUMOOFQ8"
        target_domain_name = "d-example.execute-api.us-east-1.amazonaws.com"
      }
    }
  }

  mock_resource "aws_cloudwatch_event_rule" {
    defaults = {
      arn = "arn:aws:events:us-east-1:111122223333:rule/phishai-prod-pool-filler"
    }
  }

  mock_resource "aws_sns_topic" {
    defaults = {
      arn = "arn:aws:sns:us-east-1:111122223333:phishai-prod-alerts"
    }
  }
}

# The two rules get distinct ARNs, so a permission naming the wrong rule fails.
override_resource {
  target = aws_cloudwatch_event_rule.health_canary
  values = { arn = "arn:aws:events:us-east-1:111122223333:rule/phishai-prod-health-canary" }
}

# What environments/prod.tfvars sets, plus the values the deploy passes.
variables {
  environment             = "prod"
  site_basic_auth_enabled = false
  alert_email             = "alerts@example.com"
  lambda_zip_path         = "tests/fixtures/fake-lambda-package"
  amplify_app_id          = "d0example0app"
  import_existing_hosting = false
  release_commit          = "0123456789abcdef0123456789abcdef01234567"
  signup_mode             = "open"
}

# Off unless the owner enables it per environment, and enabling requires the
# documented preconditions (infra/README.md, Practice pool): the seed has run
# there and the filler has a cap.
run "filler_is_disabled_by_default" {
  command = apply

  assert {
    condition     = var.pool_filler_enabled == false && aws_cloudwatch_event_rule.pool_filler.state == "DISABLED"
    error_message = "The pool filler rule must exist but be DISABLED unless pool_filler_enabled is true."
  }

  assert {
    condition     = aws_cloudwatch_event_rule.pool_filler.name == "phishai-prod-pool-filler" && aws_cloudwatch_event_rule.pool_filler.schedule_expression == "rate(4 hours)"
    error_message = "The rule must carry the environment's name and run every 4 hours by default (6 runs a day, the filler's default cap)."
  }

  assert {
    condition     = aws_lambda_function.api.environment[0].variables.POOL_FILLER_DAILY_QUOTA == "0"
    error_message = "While the filler is disabled the function's filler cap must be 0, so even a direct invocation pays nothing."
  }
}

run "each_environment_decides_the_filler_explicitly" {
  command = plan

  assert {
    condition = var.environment == "prod" && alltrue(flatten([
      for env in ["dev", "prod"] : [
        for key in ["practice_pool_seeded", "pool_filler_enabled"] :
        contains(["true", "false"], one(regex("(?m)^${key}\\s*=\\s*(\\S+)\\s*$", file("environments/${env}.tfvars"))))
      ]
    ]))
    error_message = "environments/dev.tfvars and environments/prod.tfvars must each state practice_pool_seeded and pool_filler_enabled, so enabling the filler is a reviewed change to that environment's file."
  }
}

run "the_filler_cannot_be_enabled_before_the_seed" {
  command = plan

  variables {
    pool_filler_enabled = true
  }

  expect_failures = [var.pool_filler_enabled]
}

run "the_filler_cannot_be_enabled_without_a_cap" {
  command = plan

  variables {
    pool_filler_enabled     = true
    practice_pool_seeded    = true
    pool_filler_daily_quota = 0
  }

  expect_failures = [var.pool_filler_enabled]
}

run "filler_is_enabled_when_asked" {
  command = apply

  variables {
    practice_pool_seeded = true
    pool_filler_enabled  = true
    pool_filler_schedule = "cron(0 */3 * * ? *)"
  }

  assert {
    condition     = aws_cloudwatch_event_rule.pool_filler.state == "ENABLED" && aws_cloudwatch_event_rule.pool_filler.schedule_expression == "cron(0 */3 * * ? *)"
    error_message = "With pool_filler_enabled the rule must be ENABLED on the given schedule."
  }

  assert {
    condition     = aws_lambda_function.api.environment[0].variables.POOL_FILLER_DAILY_QUOTA == "6"
    error_message = "With the filler enabled the function must get its cap."
  }
}

run "filler_invokes_the_api_function_with_the_fixed_task_and_never_retries" {
  command = apply

  assert {
    condition     = aws_cloudwatch_event_target.pool_filler.input == jsonencode({ phishai = { task = "stock-practice-pool" } }) && aws_cloudwatch_event_target.pool_filler.input == "{\"phishai\":{\"task\":\"stock-practice-pool\"}}"
    error_message = "The target input must be exactly the fixed stock-practice-pool task."
  }

  assert {
    condition     = aws_cloudwatch_event_target.pool_filler.arn == aws_lambda_function.api.arn && aws_cloudwatch_event_target.pool_filler.rule == aws_cloudwatch_event_rule.pool_filler.name && aws_cloudwatch_event_target.pool_filler.role_arn == null
    error_message = "The target must be the API function, with no role (the function's resource policy admits the rule)."
  }

  assert {
    condition     = one(aws_cloudwatch_event_target.pool_filler.retry_policy).maximum_retry_attempts == 0 && one(aws_cloudwatch_event_target.pool_filler.retry_policy).maximum_event_age_in_seconds == 60
    error_message = "A paid call must never be retried automatically: 0 retries; the next scheduled run retries."
  }
}

run "asynchronous_invocations_are_never_retried" {
  command = apply

  assert {
    condition     = aws_lambda_function_event_invoke_config.api.function_name == aws_lambda_function.api.function_name && aws_lambda_function_event_invoke_config.api.maximum_retry_attempts == 0 && aws_lambda_function_event_invoke_config.api.maximum_event_age_in_seconds == 60
    error_message = "Lambda must not retry an asynchronous invocation: a paid call is never retried automatically."
  }
}

run "only_the_stack_s_rules_may_invoke_through_events" {
  command = apply

  assert {
    condition     = aws_lambda_permission.pool_filler.principal == "events.amazonaws.com" && aws_lambda_permission.pool_filler.source_arn == aws_cloudwatch_event_rule.pool_filler.arn && aws_lambda_permission.pool_filler.source_arn == module.names.arns.pool_filler_rule && aws_lambda_permission.pool_filler.action == "lambda:InvokeFunction" && aws_lambda_permission.pool_filler.function_name == aws_lambda_function.api.function_name
    error_message = "EventBridge may invoke the function for the pool filler only through the pool filler rule."
  }

  assert {
    condition     = aws_lambda_permission.health_canary.principal == "events.amazonaws.com" && aws_lambda_permission.health_canary.source_arn == aws_cloudwatch_event_rule.health_canary.arn && aws_lambda_permission.health_canary.source_arn == module.names.arns.health_canary_rule && aws_lambda_permission.health_canary.action == "lambda:InvokeFunction" && aws_lambda_permission.health_canary.function_name == aws_lambda_function.api.function_name
    error_message = "EventBridge may invoke the function for the canary only through the health canary rule."
  }
}

# The canary keeps the error alarm fed on an idle API (scheduler.tf): it
# always runs, every minute, with only the free health task, and the task
# names on both sides come from infra/function-contract.json.
run "health_canary_runs_the_free_health_task_every_minute" {
  command = apply

  assert {
    condition     = aws_cloudwatch_event_rule.health_canary.name == "phishai-prod-health-canary" && aws_cloudwatch_event_rule.health_canary.state == "ENABLED" && aws_cloudwatch_event_rule.health_canary.schedule_expression == "rate(1 minute)"
    error_message = "The health canary must always run, every minute."
  }

  assert {
    condition     = aws_cloudwatch_event_target.health_canary.input == "{\"phishai\":{\"task\":\"health-check\"}}" && jsondecode(file("function-contract.json")).internalTasks.healthCheck == "health-check"
    error_message = "The canary must send exactly the contract's health task, which makes no paid call."
  }

  assert {
    condition     = aws_cloudwatch_event_target.pool_filler.input == "{\"phishai\":{\"task\":\"${jsondecode(file("function-contract.json")).internalTasks.stockPracticePool}\"}}"
    error_message = "The filler must send exactly the contract's stock task."
  }

  assert {
    condition     = aws_cloudwatch_event_target.health_canary.arn == aws_lambda_function.api.arn && aws_cloudwatch_event_target.health_canary.rule == aws_cloudwatch_event_rule.health_canary.name && aws_cloudwatch_event_target.health_canary.role_arn == null && one(aws_cloudwatch_event_target.health_canary.retry_policy).maximum_retry_attempts == 0
    error_message = "The canary must invoke the API function with no role and no retries."
  }
}

# An idle API produces no request metrics, which once hid a day long outage
# (docs/incidents.md). The error alarm, fed every minute by the canary, reads
# a period without data as breaching (the canary stopped); the 5xx alarm,
# fed only by requests, keeps its state through idle periods.
run "alarms_do_not_read_an_idle_api_as_healthy" {
  command = apply

  assert {
    condition = alltrue([
      aws_cloudwatch_metric_alarm.lambda_errors.namespace == "AWS/Lambda",
      aws_cloudwatch_metric_alarm.lambda_errors.metric_name == "Errors",
      aws_cloudwatch_metric_alarm.lambda_errors.dimensions == tomap({ FunctionName = aws_lambda_function.api.function_name }),
      aws_cloudwatch_metric_alarm.lambda_errors.period == 300,
      aws_cloudwatch_metric_alarm.lambda_errors.evaluation_periods == 1,
      aws_cloudwatch_metric_alarm.lambda_errors.treat_missing_data == "breaching",
    ])
    error_message = "The function error alarm must read a five minute period without a canary data point as breaching."
  }

  assert {
    condition     = aws_cloudwatch_metric_alarm.api_5xx.treat_missing_data == "ignore"
    error_message = "The 5xx alarm must keep its state while the API is idle."
  }
}

run "failed_filler_invocations_raise_an_alarm" {
  command = apply

  assert {
    condition = alltrue([
      aws_cloudwatch_metric_alarm.pool_filler_failures.namespace == "AWS/Events",
      aws_cloudwatch_metric_alarm.pool_filler_failures.metric_name == "FailedInvocations",
      aws_cloudwatch_metric_alarm.pool_filler_failures.dimensions == tomap({ RuleName = "phishai-prod-pool-filler" }),
      aws_cloudwatch_metric_alarm.pool_filler_failures.statistic == "Sum",
      aws_cloudwatch_metric_alarm.pool_filler_failures.threshold == 1,
      aws_cloudwatch_metric_alarm.pool_filler_failures.comparison_operator == "GreaterThanOrEqualToThreshold",
      aws_cloudwatch_metric_alarm.pool_filler_failures.treat_missing_data == "notBreaching",
      aws_cloudwatch_metric_alarm.pool_filler_failures.alarm_name == "phishai-prod-pool-filler-failures",
      aws_cloudwatch_metric_alarm.pool_filler_failures.alarm_actions == toset([aws_sns_topic.alerts.arn]),
      aws_cloudwatch_metric_alarm.pool_filler_failures.ok_actions == toset([aws_sns_topic.alerts.arn]),
    ])
    error_message = "A failed scheduled invocation must raise an alarm to the alerts topic."
  }
}

run "rejects_a_schedule_that_is_not_rate_or_cron" {
  command = plan

  variables {
    pool_filler_schedule = "every 2 hours"
  }

  expect_failures = [var.pool_filler_schedule]
}
