import boto3
import json
import uuid
from datetime import datetime, timezone
from botocore.exceptions import ClientError

db = boto3.client("dynamodb")
dynamodb = boto3.resource("dynamodb")
schedules_table = dynamodb.Table("ScheduledTransfers")


def lambda_handler(event, context):
    schedule_id = event.get("scheduleId")
    if not schedule_id:
        return {"statusCode": 400, "body": json.dumps({"error": "Missing scheduleId"})}

    # 1. Load the schedule record
    res = schedules_table.get_item(Key={"scheduleId": schedule_id})
    schedule = res.get("Item")

    if not schedule:
        print(f"Schedule {schedule_id} not found; skipping.")
        return {"statusCode": 404, "body": json.dumps({"error": "Schedule not found"})}

    if schedule.get("status") != "ACTIVE":
        print(f"Schedule {schedule_id} is {schedule.get('status')}; skipping.")
        return {"statusCode": 200, "body": json.dumps({"message": "Schedule not active"})}

    user_id = schedule["userId"]
    from_account = schedule["fromAccount"]
    to_account = schedule["toAccount"]
    amount = int(schedule["amountCents"])

    if from_account == to_account or amount <= 0:
        return {"statusCode": 400, "body": json.dumps({"error": "Invalid transfer configuration"})}

    scheduled_time = event.get("scheduledTime") or getattr(context, "aws_request_id", str(uuid.uuid4()))
    transaction_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{schedule_id}:{scheduled_time}"))
    now_iso = datetime.now(timezone.utc).isoformat()

    if from_account == "PRIMARY":
        debit_op = {
            "Update": {
                "TableName": "BankAccounts",
                "Key": {"userId": {"S": user_id}},
                "UpdateExpression": "SET balanceCents = balanceCents - :amount",
                "ConditionExpression": "attribute_exists(userId) AND balanceCents >= :amount",
                "ExpressionAttributeValues": {":amount": {"N": str(amount)}},
            }
        }
    else:
        debit_op = {
            "Update": {
                "TableName": "BankSubAccounts",
                "Key": {"accountId": {"S": from_account}},
                "UpdateExpression": "SET balanceCents = balanceCents - :amount",
                "ConditionExpression": "attribute_exists(accountId) AND userId = :uid AND balanceCents >= :amount",
                "ExpressionAttributeValues": {
                    ":amount": {"N": str(amount)},
                    ":uid": {"S": user_id},
                },
            }
        }

    if to_account == "PRIMARY":
        credit_op = {
            "Update": {
                "TableName": "BankAccounts",
                "Key": {"userId": {"S": user_id}},
                "UpdateExpression": "SET balanceCents = balanceCents + :amount",
                "ConditionExpression": "attribute_exists(userId)",
                "ExpressionAttributeValues": {":amount": {"N": str(amount)}},
            }
        }
    else:
        credit_op = {
            "Update": {
                "TableName": "BankSubAccounts",
                "Key": {"accountId": {"S": to_account}},
                "UpdateExpression": "SET balanceCents = balanceCents + :amount",
                "ConditionExpression": "attribute_exists(accountId) AND userId = :uid",
                "ExpressionAttributeValues": {
                    ":amount": {"N": str(amount)},
                    ":uid": {"S": user_id},
                },
            }
        }

    tx_put_op = {
        "Put": {
            "TableName": "TransactionEvents",
            "Item": {
                "transactionId": {"S": transaction_id},
                "userId": {"S": user_id},
                "transactionType": {"S": "TRANSFER"},
                "amountCents": {"N": str(amount)},
                "fromAccount": {"S": from_account},
                "toAccount": {"S": to_account},
                "scheduleId": {"S": schedule_id},
                "status": {"S": "PENDING"},
                "createdAt": {"S": now_iso},
            },
            "ConditionExpression": "attribute_not_exists(transactionId)",
        }
    }

    schedule_update_op = {
        "Update": {
            "TableName": "ScheduledTransfers",
            "Key": {"scheduleId": {"S": schedule_id}},
            "UpdateExpression": "SET lastExecutedAt = :now",
            "ConditionExpression": "attribute_exists(scheduleId) AND #s = :active",
            "ExpressionAttributeNames": {"#s": "status"},
            "ExpressionAttributeValues": {
                ":now": {"S": now_iso},
                ":active": {"S": "ACTIVE"},
            },
        }
    }

    try:
        db.transact_write_items(
            TransactItems=[debit_op, credit_op, tx_put_op, schedule_update_op]
        )
    except ClientError as error:
        if error.response["Error"]["Code"] == "TransactionCanceledException":
            print(f"Transfer skipped/failed (insufficient funds, ownership, or duplicate) for {schedule_id}: {error}")
            return {
                "statusCode": 409,
                "body": json.dumps({"error": "Insufficient funds, invalid ownership, or duplicate execution"}),
            }
        raise

    print(f"Scheduled transfer {schedule_id} succeeded: {transaction_id}")
    return {
        "statusCode": 200,
        "body": json.dumps({"message": "Scheduled transfer executed", "transactionId": transaction_id}),
    }
