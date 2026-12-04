# Integrated project handoff

This archive contains the final integrated React dashboard and the backend source for all three AWS features. Existing AWS resources and records are shared infrastructure. The archive includes source code, package manifests, and deployment inputs. It contains no cloud data exports or environment secrets.

| Feature | Frontend | Backend and deployment files |
| --- | --- | --- |
| Credit cards | `src/CreditCard.jsx`, `src/creditCardApi.js` | `credit-card-backend/` contains the Lightsail Express service, package manifest and lockfile, and example configuration. |
| Scheduled transfers | `src/scheduledTransfers.jsx`, `src/bankApi.js` | `banking-lambda/` contains the existing EventBridge Scheduler manager and execution handlers, plus the subaccount and core banking handlers. |
| PDF bank statements | `src/BankStatements.jsx`, `src/bankApi.js` | `statements/` contains the Lambda API, Fargate worker, Dockerfile, AWS templates, tests, and demo documentation. |

## Run and build

Use a supported Node version, then run `npm ci` and `npm run dev -- --host localhost --port 5173 --strictPort` from the project root. Sign in with an existing demo account. `npm run build` generates the frontend for S3 and CloudFront.

## Maintain the existing integrations

- **Lightsail.** Run `npm ci` in `credit-card-backend/`. Copy `.env.example` to a private environment file on the instance and supply the deployed table and Cognito IDs. Configure AWS access through the SDK credential provider chain with narrowly scoped DynamoDB permissions. Start `node server.js` under the existing service manager. It binds to loopback, so preserve the instance's reverse proxy and the API Gateway HTTP proxy routes. `GET /health` checks process health. The packaged example contains placeholders.
- **EventBridge Scheduler.** The existing JWT-protected `/scheduled-transfers` routes call `ManageScheduledTransfers`. It reads and writes the `ScheduledTransfers` DynamoDB table, uses the `userId-index` for per-customer listing, and manages EventBridge schedules in the default group. Set `EXECUTE_LAMBDA_ARN` to the existing `ExecuteScheduledTransfer` target and `SCHEDULER_ROLE_ARN` to a role trusted by `scheduler.amazonaws.com` with permission to invoke that target. The manager requires the matching IAM pass-role permission. The execution handler uses DynamoDB to move balances and record the outcome. Maintain the existing table schemas, IAM roles, API routes, and stream mappings.
- **Banking Lambda source.** Use `scripts/package-banking-lambda.sh ManageScheduledTransfers ./lambda-build` to create an upload ZIP. Substitute another included function name as needed. These are code packages for the existing functions. Use the handler `lambda_function.lambda_handler`. The Aurora stream consumer also needs the included Python database driver layer and its existing `DB_HOST`, `DB_PORT`, `DB_USER`, and `DB_NAME` configuration. It uses RDS IAM authentication.
- **ECS statements.** Review [the statement deployment guide](statements/README.md) and costs before running `scripts/deploy-statements.sh`. The script uses AWS CLI, Docker, and SAM in `us-east-1`. The current statement reader handles deposits and withdrawals and events with a single `accountId`. EventBridge transfers record separate source and destination account IDs, and those transfers are outside the current PDF formatter’s history coverage.
