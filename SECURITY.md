# Security policy

## Reporting a vulnerability

Report vulnerabilities privately through GitHub:

1. Open the repository's **Security** tab (if it is not shown, find it in the
   menu at the end of the tab row).
2. Choose **Report a vulnerability** and fill in the form: what is affected,
   how to reproduce it, and the impact.

Only the maintainers see the report. Please do not open a public issue, pull
request or discussion about an unfixed vulnerability. If the **Report a
vulnerability** button is not shown, email the report to PhishAI's one public
contact, the address under "Questions" on the
[privacy page](https://phishai.co/privacy).

There is no bug bounty. Reports are read and answered on a best effort basis,
and you will be credited in the advisory unless you ask not to be.

## Scope

In scope:

- The code in this repository: the API and its Lambda function (`backend/`),
  the site (`frontend/`), the infrastructure (`infra/`), the build and
  response headers (`amplify.yml`, `customHttp.yml`) and the workflows
  (`.github/`).
- The deployed service at phishai.co and its API, for problems such as
  reading or changing another learner's data, getting around sign in or the
  daily quotas, making the API fetch a URL, or injecting markup or script
  into the site.

Reports should be against the latest code on `dev` or `main`, or the live
service. Older commits are not supported.

## Training examples are not vulnerabilities

PhishAI deliberately shows realistic phishing **examples** so people can
practise spotting them. Scenarios name real companies, use lookalike domains
and copy the look of real messages. That is the product working as intended,
not a vulnerability. Each example is rendered as text: its links cannot be
clicked, its forms take no input, and its phone numbers are in the fictional
555-0100 to 555-0199 range. PhishAI never sends email, places calls or hosts
pages.

A security problem would be an example that escapes those limits, for
instance a link that becomes clickable or text that runs as markup. Please
report that.

## Testing rules

- Use only your own account, and never access or change anyone else's data.
- Do not run automated scanners or load tests against phishai.co or its API,
  and do not try to use up the daily quotas: every model and speech call is
  paid for.
- Do not test the companies named in scenarios, or AWS, GitHub or any other
  provider. Report problems in their services to them.
- Stop and report as soon as you have shown the problem.
