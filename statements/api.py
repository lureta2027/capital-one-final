import json
import logging
import os
from time import time
from uuid import uuid4

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from data import Accounts, job_prefix, period

log = logging.getLogger(__name__)


def response(status_code, **body):
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json", "Cache-Control": "no-store"},
        "body": json.dumps(body),
    }


def lambda_handler(event, context):
    claims = event.get("requestContext", {}).get("authorizer", {}).get("jwt", {}).get("claims", {})
    subject = claims.get("sub")
    if not subject or claims.get("token_use") != "id":
        return response(401, error="Sign in to access bank statements.")

    try:
        return handle(event, subject)
    except ValueError as error:
        return response(400, error=str(error))
    except Exception as error:
        log.error("Statement API request failed (%s), request %s", type(error).__name__, context.aws_request_id)
        return response(503, error="Statements are temporarily unavailable.")


def handle(event, subject):
    route = event["routeKey"]
    if route == "GET /bank-statements/accounts":
        return response(200, accounts=Accounts(boto3.resource("dynamodb")).options(subject))

    bucket = os.environ["STATEMENT_BUCKET"]
    s3 = boto3.client("s3", config=Config(signature_version="s3v4"))
    ecs = boto3.client("ecs")
    cluster = os.environ["STATEMENT_CLUSTER"]
    if route == "POST /bank-statements":
        body = json.loads(event.get("body") or "{}")
        if not isinstance(body, dict):
            raise ValueError("Invalid statement request.")
        first, last = period(body.get("startDate"), body.get("endDate"))
        account_id = body.get("accountId")
        if Accounts(boto3.resource("dynamodb")).account(subject, account_id) is None:
            return response(404, error="Account not found.")

        job_id = str(uuid4())
        prefix = job_prefix(subject, job_id)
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
        if task.get("failures") or not task.get("tasks"):
            return response(503, error="Could not start the statement. Please try again.")
        s3.put_object(
            Bucket=bucket, Key=f"{prefix}.json", ContentType="application/json",
            Body=json.dumps({
                "task": task["tasks"][0]["taskArn"], "createdAt": int(time()),
            }).encode(),
        )
        return response(202, jobId=job_id)

    if route != "GET /bank-statements/{jobId}":
        return response(404, error="Route not found.")
    prefix = job_prefix(subject, event["pathParameters"]["jobId"])
    try:
        manifest = s3.get_object(Bucket=bucket, Key=f"{prefix}.json")
    except ClientError as error:
        if error.response["Error"]["Code"] in ("AccessDenied", "NoSuchKey", "404"):
            return response(404, error="Statement not found or expired.")
        raise
    with manifest["Body"] as body:
        job = json.load(body)
    pdf = f"{prefix}.pdf"
    try:
        s3.head_object(Bucket=bucket, Key=pdf)
    except ClientError as error:
        if error.response["Error"]["Code"] not in ("403", "404"):
            raise
        tasks = ecs.describe_tasks(cluster=cluster, tasks=[job["task"]]).get("tasks", [])
        age = time() - job["createdAt"]
        if age > 300 or (tasks and tasks[0]["lastStatus"] == "STOPPED"):
            return response(200, status="failed")
        return response(200, status="pending")

    url = s3.generate_presigned_url(
        "get_object", Params={"Bucket": bucket, "Key": pdf}, ExpiresIn=300,
    )
    return response(200, status="ready", downloadUrl=url)
