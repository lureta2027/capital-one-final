import boto3
import json
import os
import uuid
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

dynamodb = boto3.resource("dynamodb")
accounts_table = dynamodb.Table("BankAccounts")
sub_accounts_table = dynamodb.Table("BankSubAccounts")
schedules_table = dynamodb.Table("ScheduledTransfers")
scheduler = boto3.client("scheduler", region_name="us-east-1")

EXECUTE_LAMBDA_ARN = os.environ["EXECUTE_LAMBDA_ARN"]
SCHEDULER_ROLE_ARN = os.environ["SCHEDULER_ROLE_ARN"]

WEEKDAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]


def response(status, data):
    return {"statusCode": status, "body": json.dumps(data)}


def user_owns_account(user_id, account_id):
    if account_id == "PRIMARY":
        return bool(accounts_table.get_item(Key={"userId": user_id}).get("Item"))
    item = sub_accounts_table.get_item(Key={"accountId": account_id}).get("Item")
    return bool(item and item.get("userId") == user_id)


def build_cron(frequency, start_date_str):
    dt = datetime.strptime(start_date_str, "%Y-%m-%d")
    if frequency == "DAILY":
        return "cron(0 9 * * ? *)"
    if frequency == "WEEKLY":
        dow = WEEKDAYS[dt.weekday()]
        return f"cron(0 9 ? * {dow} *)"
    if frequency == "MONTHLY":
        dom = str(dt.day) if dt.day <= 28 else "L"
        return f"cron(0 9 {dom} * ? *)"
    raise ValueError("Invalid frequency")


def lambda_handler(event, context):
    claims = (
        event.get("requestContext", {})
        .get("authorizer", {})
        .get("jwt", {})
        .get("claims", {})
    )
    user_id = claims.get("sub")
    if not user_id:
        return response(401, {"error": "Unauthorized"})

    method = event.get("requestContext", {}).get("http", {}).get("method", "")
    path_params = event.get("pathParameters") or {}

    if method == "GET":
        res = schedules_table.query(
            IndexName="userId-index",
            KeyConditionExpression=Key("userId").eq(user_id),
        )
        items = [
            {
                "scheduleId": item["scheduleId"],
                "fromAccount": item["fromAccount"],
                "toAccount": item["toAccount"],
                "amountCents": int(item["amountCents"]),
                "frequency": item["frequency"],
                "startDate": item["startDate"],
                "timezone": item["timezone"],
                "status": item["status"],
                "createdAt": item.get("createdAt", ""),
                "lastExecutedAt": item.get("lastExecutedAt"),
            }
            for item in res.get("Items", [])
        ]
        items.sort(key=lambda x: x["createdAt"], reverse=True)
        return response(200, {"schedules": items})

    if method == "POST":
        try:
            body = json.loads(event.get("body") or "{}")
        except (ValueError, TypeError):
            return response(400, {"error": "Invalid JSON"})

        from_account = body.get("fromAccount")
        to_account = body.get("toAccount")
        amount = body.get("amountCents")
        frequency = (body.get("frequency") or "").upper()
        start_date = body.get("startDate")
        tz_name = body.get("timezone") or "America/New_York"

        if not from_account or not to_account or from_account == to_account:
            return response(400, {"error": "Choose two different accounts"})

        if type(amount) is not int or not 1 <= amount <= 1000000:
            return response(400, {"error": "Amount must be between $0.01 and $10,000.00"})

        if frequency not in ("DAILY", "WEEKLY", "MONTHLY"):
            return response(400, {"error": "Frequency must be DAILY, WEEKLY, or MONTHLY"})

        try:
            tz = ZoneInfo(tz_name)
            parsed_start = datetime.strptime(start_date, "%Y-%m-%d").replace(tzinfo=tz)
        except (ZoneInfoNotFoundError, ValueError, TypeError):
            return response(400, {"error": "Invalid startDate or timezone"})

        if not user_owns_account(user_id, from_account) or not user_owns_account(user_id, to_account):
            return response(403, {"error": "You do not own one or both selected accounts"})

        schedule_id = str(uuid.uuid4())
        scheduler_name = f"transfer-{schedule_id}"
        cron_expr = build_cron(frequency, start_date)

        # Ensure StartDate is not in the past relative to now
        now_utc = datetime.now(timezone.utc)
        start_utc = parsed_start.astimezone(timezone.utc)
        effective_start = start_utc if start_utc > now_utc else now_utc

        scheduler.create_schedule(
            Name=scheduler_name,
            ScheduleExpression=cron_expr,
            ScheduleExpressionTimezone=tz_name,
            StartDate=effective_start,
            FlexibleTimeWindow={"Mode": "OFF"},
            State="ENABLED",
            Target={
                "Arn": EXECUTE_LAMBDA_ARN,
                "RoleArn": SCHEDULER_ROLE_ARN,
                "Input": json.dumps({
                    "scheduleId": schedule_id,
                    "scheduledTime": "<aws.scheduler.scheduled-time>",
                }),
            },
        )

        now_iso = now_utc.isoformat()
        item = {
            "scheduleId": schedule_id,
            "userId": user_id,
            "schedulerName": scheduler_name,
            "fromAccount": from_account,
            "toAccount": to_account,
            "amountCents": amount,
            "frequency": frequency,
            "startDate": start_date,
            "timezone": tz_name,
            "status": "ACTIVE",
            "createdAt": now_iso,
        }
        schedules_table.put_item(Item=item)
        return response(201, {"message": "Scheduled transfer created!", "schedule": item})

    if method == "DELETE":
        schedule_id = path_params.get("id")
        if not schedule_id:
            return response(400, {"error": "Missing schedule ID"})

        item = schedules_table.get_item(Key={"scheduleId": schedule_id}).get("Item")
        if not item:
            return response(404, {"error": "Schedule not found"})
        if item.get("userId") != user_id:
            return response(403, {"error": "Forbidden"})

        try:
            scheduler.delete_schedule(Name=item["schedulerName"])
        except ClientError as err:
            if err.response["Error"]["Code"] != "ResourceNotFoundException":
                raise

        schedules_table.update_item(
            Key={"scheduleId": schedule_id},
            UpdateExpression="SET #s = :cancelled",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":cancelled": "CANCELLED"},
        )
        return response(200, {"message": "Schedule cancelled"})

    return response(405, {"error": "Method not allowed"})