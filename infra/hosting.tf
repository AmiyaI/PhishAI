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

  # Where each address is served from. The build (frontend/scripts/prerender.ts)
  # writes the public pages as files, each from the app's shell with the page
  # rendered into it: index.html (the landing page), privacy.html, terms.html,
  # sign-in.html and so on. Amplify serves /privacy from privacy.html with no
  # redirect (Amplify Hosting user guide, Redirects and rewrites example
  # reference, "Trailing slashes and clean URLs", read on 2026-11-27), so those
  # addresses need no rule. Three rules remain, applied from the top down
  # ("Understanding the order of redirects"):
  #
  # 0. A page's file name is not its address: /privacy.html is redirected (301) to
  #    /privacy, and /index.html to /, so no page has a second, indexable address
  #    (the client side router does the same for a file name it meets,
  #    frontend/src/site/seo/pages.ts, canonicalOfAlias). An exact source, so
  #    serving /privacy from privacy.html is not a request for /privacy.html. That
  #    this does not loop is documented behaviour (a rule matches the requested path,
  #    not the file served for it) but is verified at the cutover.
  # 1. The signed in app is client side routed: /app and every address under it
  #    without a file extension is the app's shell, app.html, answered with 200
  #    on the server so the browser keeps the address. A regular expression, as
  #    in Amplify's single page app example (a </regex/> source), so that a
  #    missing file under /app (/app/missing.js, /app/missing.mp3) is not the
  #    shell with 200 but falls through to rule 2: the property the earlier
  #    rule had by excluding file extensions.
  # 2. Any other address with no file answers 404 with the site's own 404.html
  #    (the documented "custom 404 page" rule): a real 404 for a crawler, and a
  #    page with a way home for a visitor, which the client side router also
  #    shows as "This link leads nowhere".
  #
  # This replaces the earlier single rule, a regular expression that rewrote
  # every address without a file extension to index.html with 200, so an
  # unknown address answered 200 (a soft 404 to a search engine). That Amplify
  # answers exactly so is an inference from its documentation, verified at the
  # cutover by infra/runbooks/check-site-routes.sh. Rewrites are app wide: this
  # replaces the live rule for every branch when prod is first applied, which
  # is the production cutover. tests/security.tftest.hcl and
  # frontend/scripts/spa-rewrite.test.ts check the rules against the files the
  # build ships.
  # https://docs.aws.amazon.com/amplify/latest/userguide/redirect-rewrite-examples.html#trailing-slashes-and-clean-urls
  # https://docs.aws.amazon.com/amplify/latest/userguide/redirects.html
  custom_rule {
    source = "/index.html"
    target = "/"
    status = "301"
  }

  custom_rule {
    source = "/privacy.html"
    target = "/privacy"
    status = "301"
  }

  custom_rule {
    source = "/terms.html"
    target = "/terms"
    status = "301"
  }

  custom_rule {
    source = "/sign-in.html"
    target = "/sign-in"
    status = "301"
  }

  custom_rule {
    source = "/sign-up.html"
    target = "/sign-up"
    status = "301"
  }

  custom_rule {
    source = "/waitlist.html"
    target = "/waitlist"
    status = "301"
  }

  custom_rule {
    source = "/confirm.html"
    target = "/confirm"
    status = "301"
  }

  custom_rule {
    source = "/forgot-password.html"
    target = "/forgot-password"
    status = "301"
  }

  custom_rule {
    source = "/check.html"
    target = "/check"
    status = "301"
  }

  custom_rule {
    source = "/guides.html"
    target = "/guides"
    status = "301"
  }

  custom_rule {
    source = "/guides/how-to-read-a-web-address.html"
    target = "/guides/how-to-read-a-web-address"
    status = "301"
  }

  custom_rule {
    source = "/guides/fake-payment-emails.html"
    target = "/guides/fake-payment-emails"
    status = "301"
  }

  custom_rule {
    source = "/guides/fake-sign-in-pages.html"
    target = "/guides/fake-sign-in-pages"
    status = "301"
  }

  custom_rule {
    source = "/guides/text-message-scams.html"
    target = "/guides/text-message-scams"
    status = "301"
  }

  custom_rule {
    source = "/guides/bank-phone-scams.html"
    target = "/guides/bank-phone-scams"
    status = "301"
  }

  custom_rule {
    source = "/guides/tech-support-calls.html"
    target = "/guides/tech-support-calls"
    status = "301"
  }

  custom_rule {
    source = "/guides/changed-bank-details.html"
    target = "/guides/changed-bank-details"
    status = "301"
  }

  custom_rule {
    source = "/guides/clicked-a-phishing-link.html"
    target = "/guides/clicked-a-phishing-link"
    status = "301"
  }

  custom_rule {
    source = "/teams.html"
    target = "/teams"
    status = "301"
  }

  custom_rule {
    source = "/brand-watch.html"
    target = "/brand-watch"
    status = "301"
  }

  custom_rule {
    source = "/app.html"
    target = "/app"
    status = "301"
  }

  custom_rule {
    source = "</^\\/app(\\/[^.]*)?$/>"
    target = "/app.html"
    status = "200"
  }

  custom_rule {
    source = "/<*>"
    target = "/404.html"
    status = "404"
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
