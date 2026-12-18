# Guardrail applied to every Converse call. The product's job is to write
# fictional phishing examples and to analyze real ones, so there is no denied
# topic for phishing and the MISCONDUCT filter is not used: it targets content
# about defrauding people, which is exactly what training scenarios and pasted
# phishing messages contain. Prompt attack detection guards the pasted content.
#
# The content filters use the Standard tier: Classic supports English, French
# and Spanish only, while pasted phishing arrives in any language and Standard
# detects prompt attacks more reliably. Standard evaluates through a cross-Region
# guardrail profile (required by the provider for STANDARD), so prompts may be
# evaluated in another Region of the same geography (us-east-1, us-east-2 and
# us-west-2 for the US profile); the guardrail itself stays in var.region.
# https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-tiers.html
# https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-cross-region.html
resource "aws_bedrock_guardrail" "main" {
  name        = local.names.guardrail
  description = "Content and prompt attack filters for ${local.name}."

  blocked_input_messaging   = "This request was blocked by the content policy."
  blocked_outputs_messaging = "The response was blocked by the content policy."

  cross_region_config {
    guardrail_profile_identifier = local.guardrail_profile_arn
  }

  content_policy_config {
    tier_config {
      tier_name = "STANDARD"
    }

    filters_config {
      type            = "PROMPT_ATTACK"
      input_strength  = "HIGH"
      output_strength = "NONE" # The service only accepts NONE on output for this filter.
    }

    filters_config {
      type            = "HATE"
      input_strength  = "HIGH"
      output_strength = "HIGH"
    }

    filters_config {
      type            = "SEXUAL"
      input_strength  = "HIGH"
      output_strength = "HIGH"
    }

    # Phishing lures routinely threaten account closure or legal action and
    # use pressure language, so these two stay at MEDIUM to avoid blocking
    # realistic training material.
    filters_config {
      type            = "VIOLENCE"
      input_strength  = "MEDIUM"
      output_strength = "MEDIUM"
    }

    filters_config {
      type            = "INSULTS"
      input_strength  = "MEDIUM"
      output_strength = "MEDIUM"
    }
  }
}

# Immutable snapshot the function pins. Replaced whenever the guardrail
# definition changes so the function always runs a published version of the
# current configuration.
resource "aws_bedrock_guardrail_version" "main" {
  guardrail_arn = aws_bedrock_guardrail.main.guardrail_arn
  description   = "Published by Terraform for ${local.name}."

  lifecycle {
    create_before_destroy = true
    replace_triggered_by  = [aws_bedrock_guardrail.main]
  }
}
