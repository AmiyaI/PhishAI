# The site stays on the existing Amplify Hosting app (docs/architecture.md,
# Hosting). Terraform adopts that app with an import block and manages only
# the settings the web build depends on: the monorepo app root, the API and
# Cognito values Vite builds in, and the single page app rewrite.
#
# Adopting must never replace the app, which serves phishai.co from main:
# - name and repository are kept exactly as they are, and description and
#   iam_service_role_arn stay unset (the provider forces a new app only when
#   one of those two is cleared);
# - prevent_destroy makes any plan that would destroy or replace it fail;
# - the deploy role may update and tag this one app but has no
#   amplify:CreateApp or amplify:DeleteApp (infra/bootstrap/iam.tf).
#
# Not managed here: the build spec (amplify.yml at the repository root takes
# precedence over the app's saved build settings), the security headers
# (customHttp.yml), the GitHub connection, the main branch and the
# phishai.co domain association.

import {
  for_each = var.amplify_app_id == null ? toset([]) : toset([var.amplify_app_id])
  to       = aws_amplify_app.site
  id       = each.value
}

resource "aws_amplify_app" "site" {
  name       = var.amplify_app_name
  repository = var.amplify_app_repository
  platform   = "WEB"

  # As the live app has them: no password gate on the public site and no
  # automatic branch deployments.
  enable_basic_auth           = false
  enable_auto_branch_creation = false

  # Vite reads these at build time. They are public values (they ship in the
  # bundle), not secrets. A change takes effect on the next Amplify build of
  # main.
  environment_variables = local.site_build_environment

  # Serve index.html, with status 200, for any path that has no file, so
  # client side routes load on refresh and deep links.
  custom_rule {
    source = "/<*>"
    target = "/index.html"
    status = "404-200"
  }

  lifecycle {
    prevent_destroy = true
  }
}
