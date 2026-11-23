# Guardrail applied to every Converse call. The product's job is to write
# fictional phishing examples and to analyze real ones, so there is no denied
# topic for phishing and the MISCONDUCT filter is not used: it targets content
# about defrauding people, which is exactly what training scenarios and pasted
# phishing messages contain. Prompt attack detection guards the pasted content.
resource "aws_bedrock_guardrail" "main" {
  name        = local.name
  description = "Content and prompt attack filters for ${local.name}."

  blocked_input_messaging   = "This request was blocked by the content policy."
  blocked_outputs_messaging = "The response was blocked by the content policy."

  content_policy_config {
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
