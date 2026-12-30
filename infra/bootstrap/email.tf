# Sign up codes and password resets through Amazon SES (infra/cognito.tf,
# ses_email_enabled). SES keeps one identity per domain, account and Region,
# so both environments share this one and the owner creates it here; no deploy
# role can change it or its DNS records.
#
# Creating it sends nothing and changes no mail the domain already has: the
# DKIM records are new names, and MX and SPF stay as they are. A custom MAIL
# FROM domain is left out: DKIM signs as the domain, which is what DMARC
# needs. https://docs.aws.amazon.com/ses/latest/dg/send-email-authentication-dkim-easy.html
resource "aws_sesv2_email_identity" "domain" {
  email_identity = var.domain_name

  dkim_signing_attributes {
    next_signing_key_length = "RSA_2048_BIT"
  }

  # Without it no code reaches anybody in an environment that sends through SES.
  lifecycle {
    prevent_destroy = true
  }
}

# Easy DKIM always gives three tokens; their values are known after the apply.
resource "aws_route53_record" "email_dkim" {
  count = 3

  zone_id = data.aws_route53_zone.main.zone_id
  name    = "${aws_sesv2_email_identity.domain.dkim_signing_attributes[0].tokens[count.index]}._domainkey.${var.domain_name}"
  type    = "CNAME"
  ttl     = 300
  records = ["${aws_sesv2_email_identity.domain.dkim_signing_attributes[0].tokens[count.index]}.dkim.amazonses.com"]
}
