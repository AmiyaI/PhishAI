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
# The site branch (main) is adopted the same way, to turn off Amplify's
# build on push: that build would put a new site live before the production
# approval applies the API, the function and the VITE_* values it is built
# with, and nothing would rebuild it after an apply changed them. The deploy
# workflow builds the applied commit once the apply has succeeded
# (.github/workflows/deploy.yml). A RELEASE job builds the branch's latest
# commit, so the branch also records the applied commit and the build
# refuses any other (variable release_commit, amplify.yml).
#
# Not managed here: the build spec (amplify.yml at the repository root takes
# precedence over the app's saved build settings), the security headers
# (customHttp.yml), the GitHub connection and the phishai.co domain
# association.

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
  # bundle), not secrets. The deploy builds the site after every apply, so a
  # change is live once the deploy finishes.
  environment_variables = local.site_build_environment

  # Single page app routing: client side routes load index.html, with status
  # 200, on refresh and deep links. The source is the expression in Amplify's
  # "Redirects for single page web apps" example (Amplify Hosting user guide,
  # Redirects and rewrites example reference, read on 2026-11-23), with avif
  # and mp3 added to its static extensions. A 200 rewrite applies even when a
  # file exists, so every file type the site ships must be listed: the demo's
  # call recordings are .mp3 and a missing one answers 404 instead of index.html.
  # tests/security.tftest.hcl and frontend/scripts/spa-rewrite.test.ts check it.
  custom_rule {
    source = "</^[^.]+$|\\.(?!(css|gif|ico|jpg|js|png|txt|svg|woff|woff2|ttf|map|json|webp|avif|mp3)$)([^.]+$)/>"
    target = "/index.html"
    status = "200"
  }

  lifecycle {
    prevent_destroy = true
  }
}

import {
  for_each = var.amplify_app_id == null ? toset([]) : toset([var.amplify_app_id])
  to       = aws_amplify_branch.site
  id       = "${each.value}/${var.amplify_branch_name}"
}

resource "aws_amplify_branch" "site" {
  app_id      = aws_amplify_app.site.id
  branch_name = var.amplify_branch_name

  # Built by the deploy workflow after the apply, never on push.
  enable_auto_build = false

  # The one commit the build may publish (variable release_commit). The
  # first build command in amplify.yml compares it with the checked out
  # commit. Nothing else is set on the branch, so no branch value overrides
  # the app's build environment.
  environment_variables = {
    PHISHAI_RELEASE_COMMIT = var.release_commit
  }

  # As the live branch has them (read on 2026-11-23), so adopting it changes
  # nothing else. enable_performance_mode forces a new branch when changed.
  stage                       = "PRODUCTION"
  framework                   = "Web"
  ttl                         = "5"
  enable_basic_auth           = false
  enable_notification         = false
  enable_performance_mode     = false
  enable_pull_request_preview = false

  lifecycle {
    prevent_destroy = true
  }
}
