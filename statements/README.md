# Bank statements demo

The React dashboard lets a signed-in customer choose their primary account or a subaccount, select an inclusive UTC date range of up to 366 days, and download a PDF. The PDF contains the saved account name and holder, the current balance and its capture time, and recorded movements in the requested period. Historical opening and closing balances are marked unavailable. A subaccount with no attributable events gets an empty transaction section.

The deployed deposit and withdrawal functions update `BankAccounts` and insert timestamped `TransactionEvents` in the same DynamoDB transaction. These balance updates have already taken effect while an event is marked `PENDING` for Aurora synchronization. The existing stream consumer copies the transaction ID, owner, type and amount to Aurora, with no original event timestamp in its insert. Statements read the original DynamoDB data, including events awaiting replication. The existing Aurora integration stays in the banking flow. Statement generation does not connect to Aurora or incur Aurora wake-ups. The demo scans the small existing transaction table with an owner filter and projects only required fields. It fails if more than 20 scan pages or 5,000 matching rows would be needed. A per-owner transaction index would be needed for a larger workload.

## Architecture

```mermaid
flowchart LR
    User["React banking dashboard"]
    Cognito["Amazon Cognito"]
    Gateway["API Gateway HTTP API"]
    Lambda["Statement API · AWS Lambda"]
    Accounts["DynamoDB · BankAccounts and BankSubAccounts"]
    Events["DynamoDB · TransactionEvents"]
    Worker["Amazon ECS · Standalone Fargate task"]
    Repo["Amazon ECR · PDF worker image"]
    Bucket["Private Amazon S3 · PDFs and job records"]
    Logs["Amazon CloudWatch Logs"]
    Banking["Existing deposit and withdrawal Lambdas"]
    Sync["Existing SyncTransactionsToAurora Lambda"]
    Aurora["Amazon Aurora PostgreSQL"]

    User -->|Sign in| Cognito
    Cognito -.->|Issuer and audience| Gateway
    User -->|Cognito ID token| Gateway --> Lambda
    Lambda -->|Verify account ownership| Accounts
    Lambda -->|RunTask| Worker
    Repo -->|Pull image by digest| Worker
    Worker -->|Recheck ownership and read balance| Accounts
    Worker -->|Read original events| Events
    Worker -->|Upload PDF| Bucket
    Lambda -->|Write job record, check PDF, sign download| Bucket
    Bucket -->|HTTPS download with 5-minute signature| User
    Lambda --> Logs
    Worker --> Logs
    Banking --> Accounts
    Banking --> Events
    Events -->|DynamoDB Streams| Sync --> Aurora
```

| AWS service | Role in the feature |
| --- | --- |
| Amazon ECS on AWS Fargate | Starts one container per statement. It exits after upload. Fargate provides the compute without a running ECS service or EC2 fleet. |
| Amazon ECR | Stores the private Linux/x86 worker image. The task definition pins an immutable digest. |
| Amazon API Gateway and Amazon Cognito | Reuse the existing HTTP API and JWT authorizer for the three statement routes. |
| AWS Lambda | Uses the verified Cognito subject to authorize accounts and jobs, starts tasks, and issues 300-second S3 presigned URLs for the owner. |
| Amazon DynamoDB and DynamoDB Streams | Existing account and transaction data. Streams feed the existing Aurora mirror. |
| Amazon Aurora PostgreSQL | Existing downstream transaction mirror for the banking flow. |
| Amazon S3 | Stores encrypted PDFs and job records with public access blocked. Statement objects become eligible for lifecycle expiry after one day. Stack deployment artifacts use a different prefix. |
| AWS IAM | Separates API, image-pull and worker permissions. The API can start the designated definition in the designated ECS cluster. Only the worker can write PDFs. |
| Amazon VPC | Reuses existing internet-routed subnets. The task security group allows zero inbound traffic and outbound HTTPS. A task gets a temporary public IPv4 address for AWS endpoints. |
| Amazon CloudWatch Logs | Captures API and task diagnostics for seven days. Application logs exclude account and transaction data. |
| AWS CloudFormation and AWS SAM | Define the storage and runtime stacks and add the routes to the existing API. |

## Deployment plan and estimate

Region is **us-east-1**. Create the private ECR repository and S3 bucket first. Push a versioned image, then create a runtime stack containing the ECS cluster and task definition, Lambda, roles, log groups, security group, and three new routes on the existing API. The existing `$default` stage automatically activates the routes. No overwrite of the existing site is necessary. The browser demo runs from the already allowed `http://localhost:5173` origin.

For 100 statements per month, assuming 60 seconds of billed task runtime each, a 0.2 GB ECR image, up to 10 MB of logs, and about 2,000 status/API/S3 calls, budget **about $0.06–$0.10 per month** before free-tier credits, taxes, and any unusually high transfer or retry volume. At two minutes per task, budget **about $0.09–$0.13** under the same assumptions.

| Item | Estimated cost |
| --- | ---: |
| Fargate Linux/x86, 0.25 vCPU and 0.5 GB, plus task public IPv4 | $0.029 for 100 tasks at 60 seconds each |
| ECR at 0.2 GB | $0.020 per month |
| S3 storage, requests and small downloads | Less than $0.005 |
| CloudWatch ingestion and seven-day retention | About $0.005 |
| HTTP API, Lambda and DynamoDB reads | Less than $0.01 at this demo volume |

ECR image storage and retained deployment artifacts can accrue small charges while idle. Prices depend on actual use, particularly Fargate startup time, image size and polling. [Fargate](https://aws.amazon.com/fargate/pricing/) · [Public IPv4](https://aws.amazon.com/vpc/pricing/) · [ECR](https://aws.amazon.com/ecr/pricing/) · [S3](https://aws.amazon.com/s3/pricing/) · [CloudWatch](https://aws.amazon.com/cloudwatch/pricing/) · [API Gateway](https://aws.amazon.com/api-gateway/pricing/) · [Lambda](https://aws.amazon.com/lambda/pricing/) · [DynamoDB](https://aws.amazon.com/dynamodb/pricing/on-demand/)

## Deploy after approval

Use a configured AWS profile or SSO session with deployment permissions, Docker, AWS CLI v2, and AWS SAM CLI. Run the commands from the repository root.

```bash
export AWS_DEFAULT_REGION=us-east-1
aws sts get-caller-identity

aws cloudformation deploy \
  --stack-name capital-one-statement-storage \
  --template-file statements/storage.yaml

statement_bucket=$(aws cloudformation describe-stacks --stack-name capital-one-statement-storage \
  --query "Stacks[0].Outputs[?OutputKey=='StatementBucketName'].OutputValue | [0]" --output text)
statement_repo=$(aws cloudformation describe-stacks --stack-name capital-one-statement-storage \
  --query "Stacks[0].Outputs[?OutputKey=='RepositoryUri'].OutputValue | [0]" --output text)
statement_tag="demo-$(date -u +%Y%m%dT%H%M%SZ)"

aws ecr get-login-password | docker login --username AWS --password-stdin "${statement_repo%%/*}"
docker build --platform linux/amd64 -t "$statement_repo:$statement_tag" statements
docker push "$statement_repo:$statement_tag"
statement_digest=$(aws ecr describe-images --repository-name capital-one-statements \
  --image-ids "imageTag=$statement_tag" --query 'imageDetails[0].imageDigest' --output text)

sam deploy --template-file statements/template.yaml --stack-name capital-one-statements \
  --s3-bucket "$statement_bucket" --s3-prefix deployment \
  --capabilities CAPABILITY_IAM --confirm-changeset \
  --parameter-overrides "StatementBucketName=$statement_bucket" "ImageDigest=$statement_digest" \
    VpcId=vpc-0c92938cdd4028770 \
    PublicSubnetIds=subnet-0957b0a977bed82df,subnet-0b48e6d58db2fd674

npm ci
npm run dev -- --host localhost --port 5173 --strictPort
```

Confirm the runtime change set contains new resources only. For AWS console screenshots, use the stack Outputs tab for the generated cluster, log group and bucket names. Open ECS and start a statement before capturing the task screenshot because tasks finish quickly.

## SDK excerpts for slides

Lambda launches the worker with the validated subject, account and date range. See [api.py](api.py) for the complete call, including the dedicated security group and subnets.

```python
task = ecs.run_task(
    cluster=cluster,
    taskDefinition=os.environ["TASK_DEFINITION"],
    launchType="FARGATE",
    clientToken=job_id,
    networkConfiguration={"awsvpcConfiguration": {
        "subnets": os.environ["TASK_SUBNETS"].split(","),
        "securityGroups": [os.environ["TASK_SECURITY_GROUP"]],
        "assignPublicIp": "ENABLED",
    }},
    overrides={"containerOverrides": [{
        "name": "statement",
        "command": [subject, account_id, first.isoformat(), last.isoformat(), job_id],
    }]},
)
```

After confirming the PDF exists in the requesting subject’s S3 prefix, Lambda signs the download. The browser requests a fresh URL when the user clicks Download PDF.

```python
url = s3.generate_presigned_url(
    "get_object", Params={"Bucket": bucket, "Key": pdf}, ExpiresIn=300,
)
```

## Demo and verification

1. Sign in with a demo account that has recorded transactions. Generate a PDF for a range covering an existing deposit or withdrawal. Compare the amount and UTC date with the source records and compare the labeled current balance with the dashboard.
2. Download the PDF and verify its filename, attachment behavior, account holder and transaction rows. Generate another statement for an empty date range and check the explicit empty-history message.
3. Sign in with a second demo user. Submit the first user’s subaccount ID to `POST /bank-statements` and request their job ID at `GET /bank-statements/{jobId}`. Expect both to return `404`. Requests with no token should receive `401`.
4. Request the unsigned S3 object URL and verify access is denied. Open a fresh signed URL immediately and retry after five minutes to verify it expires. A copied signed URL can be used by anyone holding it until it expires. Keep full download URLs and account details out of screenshots.

To run local backend tests with emulated DynamoDB and S3 and a mocked ECS control plane, install the test dependencies in a virtual environment, then run:

```bash
python -m pip install -r statements/requirements.txt 'moto[server]' pypdf cfn-lint
PYTHONDONTWRITEBYTECODE=1 python -m unittest discover -s statements -v
cfn-lint -r us-east-1 -t statements/template.yaml statements/storage.yaml
```

## Deployed demo

The storage and runtime stacks are deployed in `us-east-1`. The existing hosted frontend still serves its prior bundle. Run this branch at `http://localhost:5173` to use the updated dashboard with the live API and existing Cognito sign-in.

The runtime stack outputs identify the cluster `capital-one-statements-Cluster-APTVoPA3igkN`, log group `capital-one-statements-TaskLogs-aUeuehOsKyA1`, and private bucket `capital-one-statement-storage-statementbucket-6xlrd9muzmcr`. The deployed ECR image is approximately 74 MB compressed. In the live smoke test, the Fargate task reached `STOPPED` with exit code 0, and the cluster returned to zero running tasks. The live API returned HTTP 401 without a token and HTTP 404 for cross-customer account and job requests. The QA PDF downloaded with HTTP 200. S3 returned HTTP 403 both without a signature and after the five-minute signature expired.

## Console links

- Capture the cluster, task definition and task state. [Amazon ECS](https://us-east-1.console.aws.amazon.com/ecs/v2/clusters/capital-one-statements-Cluster-APTVoPA3igkN/tasks?region=us-east-1)
- Capture the versioned image and digest. [Amazon ECR](https://us-east-1.console.aws.amazon.com/ecr/repositories/private/547687718925/capital-one-statements?region=us-east-1)
- Capture the JWT-protected routes and API handler. [API Gateway](https://us-east-1.console.aws.amazon.com/apigateway/main/apis/ufauqp5aw3/routes?api=ufauqp5aw3&region=us-east-1) · [Lambda](https://us-east-1.console.aws.amazon.com/lambda/home?region=us-east-1#/functions/capital-one-statements-api)
- Capture the private bucket’s public-access block and the worker’s log stream. [Amazon S3](https://s3.console.aws.amazon.com/s3/buckets/capital-one-statement-storage-statementbucket-6xlrd9muzmcr?region=us-east-1) · [CloudWatch Logs](https://us-east-1.console.aws.amazon.com/cloudwatch/home?region=us-east-1#logsV2:log-groups)
- Show the reused identity and data services. [Cognito](https://us-east-1.console.aws.amazon.com/cognito/v2/idp/user-pools?region=us-east-1) · [DynamoDB](https://us-east-1.console.aws.amazon.com/dynamodbv2/home?region=us-east-1#tables) · [Aurora and RDS](https://us-east-1.console.aws.amazon.com/rds/home?region=us-east-1#databases:)
- Show both deployment stacks and their outputs. [CloudFormation](https://us-east-1.console.aws.amazon.com/cloudformation/home?region=us-east-1#/stacks)
