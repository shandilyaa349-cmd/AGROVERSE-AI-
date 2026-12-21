# Amplify preview setup

The existing `frontend/amplify.jsonc` targets Amplify Gen 3 and the Next.js adapter. The FastAPI service, ASK worker, PostgreSQL/pgvector and private document storage remain separate services. A frontend deployment alone cannot run the full application.

## Local verification

The Next.js production build passed locally with a placeholder HTTPS API origin. This checks compilation only. The Amplify adapter build and cloud deployment have not been verified.

## Before deploying

1. Install Node.js 24 or later with npm and the latest AWS CLI v2. Confirm `node --version`, `npm --version` and `aws --version`.
2. In an interactive PowerShell window, sign in with `aws login --region <region>` or `aws sso login --profile <profile>` for IAM Identity Center. Replace the placeholders with your authorized region or profile. Verify with `aws sts get-caller-identity` and `aws amplifygen3 app list`.
3. Run `aws agent-toolkit add-skill --skill-name aws-amplify` if the skill is not installed, then restart the coding agent.
4. Prepare an isolated staging API, worker, database and private storage. The API needs a reachable HTTPS origin and must allow the exact Amplify preview origin in CORS. Keep paid providers and outbound messaging disabled. Do not use production data.
5. Review the [Amplify Basic limits](https://docs.aws.amazon.com/amplify/latest/userguide/pricing.html). Other AWS services bill separately. Confirm every dependency fits the $0 budget before creating resources.

## Preview deployment

From the `frontend` directory, set the non-secret public API origin for the preview using `aws amplifygen3 var set NEXT_PUBLIC_API_URL https://<staging-api-host>`. Configure any required public Turnstile site key separately. Never put private keys in `NEXT_PUBLIC_` variables.

After checking account access and the existing app list, follow the [AWS agent deployment guide](https://docs.aws.amazon.com/amplify/latest/userguide/deploy-with-ai-agents.md). Use the existing configuration and deploy only to preview with `aws amplifygen3 deploy`. Take the URL from the CLI output. Verify login, API access, ASK jobs and tenant isolation using synthetic accounts. Do not deploy production or enable paid overages.

## Current blockers

The local AWS CLI has no configured region or usable credentials, and npm was not found on PATH during this audit. No cloud app was created or deployed. A reachable staging API and its supporting services are still required.
