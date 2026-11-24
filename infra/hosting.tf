# The site stays on the existing Amplify Hosting app (docs/architecture.md,
# Hosting). One app serves every environment, one git branch each
# (infra/environments.json: main for prod, dev for dev). What is set where:
#
# - Branch level (every environment, aws_amplify_branch.site below): the
#   build environment (VITE_*, AMPLIFY_MONOREPO_APP_ROOT, PHISHAI_ROBOTS_TAG),
#   the released commit, basic auth, and build on push off. A branch value
#   reaches only that branch's builds, so an environment's apply never
#   changes what another environment's branch builds.
# - App level (aws_amplify_app.site): the rewrite rule, app wide basic auth
#   and automatic branch creation. Amplify applies these to every branch, so
#   exactly one environment owns them: the one with manageHostingApp in
#   infra/environments.json (prod). Every other environment leaves the app as
#   it is and its deploy role has no amplify:UpdateApp (infra/bootstrap).
#   The live app's rule (/<*> to /index.html, 404-200) stays until prod's
#   first apply, the production cutover. Until then it serves an existing
#   file such as an .mp3 as itself, but a deep link gets a 301 to its
#   trailing slash and then index.html with status 404 was observed (an
#   inference, known gap, infra/README.md, Hosting).
#
# Adopting the app must never replace it, since it serves phishai.co:
# - name and repository are kept exactly as they are, and description and
#   iam_service_role_arn stay unset (the provider forces a new app only when
#   one of those two is cleared);
# - prevent_destroy makes any plan that would destroy or replace it fail;
# - no deploy role has amplify:CreateApp or amplify:DeleteApp.
#
# The site branch is built by the deploy workflow after the apply, never on
# push: a build on push would put a new site live before the API, the
# function and the VITE_* values it is built with are applied, and nothing
# would rebuild it after an apply changed them (.github/workflows/deploy.yml).
# A RELEASE job builds the branch's latest commit, so the branch also records
# the applied commit and the build refuses any other (variable
# release_commit, amplify.yml).
#
# Not managed here: the build spec (amplify.yml at the repository root takes
# precedence over the app's saved build settings for the commits that have
# it), the security headers (customHttp.yml, rendered per branch by
# infra/hosting/render-custom-http.sh), the GitHub connection and the
# phishai.co domain association (infra/README.md, Hosting).

locals {
  hosting_app_ids = local.env.manageHostingApp && var.import_existing_hosting ? toset([var.amplify_app_id]) : toset([])
  adopted_branch  = local.env.adoptExistingBranch && var.import_existing_hosting ? toset([var.amplify_app_id]) : toset([])
}

import {
  for_each = local.hosting_app_ids
  to       = aws_amplify_app.site[0]
  id       = each.value
}

resource "aws_amplify_app" "site" {
  count = local.env.manageHostingApp ? 1 : 0

  name       = var.amplify_app_name
  repository = var.amplify_app_repository
  platform   = "WEB"

  # As the live app has them: no app wide password gate (each branch decides,
  # aws_amplify_branch.site) and no automatic branch deployments.
  enable_basic_auth           = false
  enable_auto_branch_creation = false

  # Nothing at app level: an app value applies to every branch, so the build
  # environment is set per branch (local.site_build_environment). The live
  # app has none, so adopting it removes nothing.
  environment_variables = {}

  # Single page app routing: client side routes load index.html, with status
  # 200, on refresh and deep links. The source is the expression in Amplify's
  # "Redirects for single page web apps" example (Amplify Hosting user guide,
  # Redirects and rewrites example reference, read on 2026-11-23), with avif
  # and mp3 added to its static extensions. A 200 rewrite applies even when a
  # file exists, so every file type the site ships must be listed: the demo's
  # call recordings are .mp3 and a missing one answers 404 instead of index.html.
  # tests/security.tftest.hcl and frontend/scripts/spa-rewrite.test.ts check it.
  # Why a deep link should get 200 and no trailing slash redirect (an
  # inference, verified at the cutover by infra/runbooks/check-site-routes.sh,
  # not stated by the docs): Amplify documents the trailing slash only for a
  # path whose file returns 404 ("Trailing slashes and clean URLs"), and a 200
  # rewrite is answered on the server, so the path should not 404; the
  # source's first alternative matches a path with or without a trailing slash,
  # so no redirect loop is expected. Rules apply from the top down
  # ("Understanding the order of redirects"); this is the only one.
  # https://docs.aws.amazon.com/amplify/latest/userguide/redirect-rewrite-examples.html#redirects-for-single-page-web-apps-spa
  # https://docs.aws.amazon.com/amplify/latest/userguide/redirect-rewrite-examples.html#trailing-slashes-and-clean-urls
  # https://docs.aws.amazon.com/amplify/latest/userguide/redirects.html
  # Rewrites are app wide: this replaces the live rule for every branch when
  # prod is first applied, which is the production cutover.
  custom_rule {
    source = "</^[^.]+$|\\.(?!(css|gif|ico|jpg|js|png|txt|svg|woff|woff2|ttf|map|json|webp|avif|mp3)$)([^.]+$)/>"
    target = "/index.html"
    status = "200"
  }

  lifecycle {
    prevent_destroy = true
  }
}

# prod's branch (main) exists and is adopted; dev's branch is created by the
# owner's first apply of dev (no deploy role may create or delete a branch).
import {
  for_each = local.adopted_branch
  to       = aws_amplify_branch.site
  id       = "${each.value}/${local.env.amplifyBranch}"
}

resource "aws_amplify_branch" "site" {
  app_id      = var.amplify_app_id
  branch_name = local.env.amplifyBranch

  # Built by the deploy workflow after the apply, never on push.
  enable_auto_build = false

  # The build environment of this environment's site, and the one commit the
  # build may publish (variable release_commit): the first build command in
  # amplify.yml compares it with the checked out commit.
  environment_variables = merge(local.site_build_environment, {
    PHISHAI_RELEASE_COMMIT = var.release_commit
  })

  # Amplify branch basic auth: the credentials are base64 of user:password.
  # The password variable's validation refuses a missing one while basic
  # auth is on; try() only keeps linters, which evaluate both branches with
  # the null default, from failing.
  enable_basic_auth      = var.site_basic_auth_enabled
  basic_auth_credentials = var.site_basic_auth_enabled ? try(base64encode("${var.site_basic_auth_username}:${var.site_basic_auth_password}"), null) : null

  # As the live main branch has them (read on 2026-11-23), so adopting it
  # changes nothing else; the stage names the environment.
  # enable_performance_mode forces a new branch when changed.
  stage                       = local.env.amplifyStage
  framework                   = "Web"
  ttl                         = "5"
  enable_notification         = false
  enable_performance_mode     = false
  enable_pull_request_preview = false

  lifecycle {
    prevent_destroy = true
  }
}
