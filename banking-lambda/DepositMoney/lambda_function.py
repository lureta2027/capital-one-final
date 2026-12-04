
import boto3
import json
from datetime import datetime, timezone
from botocore.exceptions import ClientError

db = boto3.client("dynamodb")

def lambda_handler(event, context):
    claims = (
        event.get("requestContext", {})
        .get("authorizer", {})
        .get("jwt", {})
        .get("claims", {})
    )
    user_id = claims.get("sub")

    if not user_id:
        return {
            "statusCode": 401,
            "body": json.dumps({"error": "Unauthorized"})
        }

    try:
        body = json.loads(event.get("body") or "{}")
        amount = body.get("amountCents")
        transaction_id = body.get("transactionId")
    except (ValueError, TypeError):
        return {
            "statusCode": 400,
            "body": json.dumps({"error": "Invalid JSON"})
        }

    if type(amount) is not int or not 1 <= amount <= 1000000:
        return {
            "statusCode": 400,
            "body": json.dumps({"error": "Invalid amount"})
        }

    if not isinstance(transaction_id, str) or len(transaction_id) != 36:
        return {
            "statusCode": 400,
            "body": json.dumps({"error": "Invalid transaction ID"})
        }

    try:
        db.transact_write_items(
            TransactItems=[
                {
                    "Update": {
                        "TableName": "BankAccounts",
                        "Key": {"userId": {"S": user_id}},
                        "UpdateExpression": "SET balanceCents = balanceCents + :amount",
                        "ConditionExpression": "attribute_exists(userId)",
                        "ExpressionAttributeValues": {
                            ":amount": {"N": str(amount)}
                        }
                    }
                },
                {
                    "Put": {
                        "TableName": "TransactionEvents",
                        "Item": {
                            "transactionId": {"S": transaction_id},
                            "userId": {"S": user_id},
                            "transactionType": {"S": "DEPOSIT"},
                            "amountCents": {"N": str(amount)},
                            "status": {"S": "PENDING"},
                            "createdAt": {
                                "S": datetime.now(timezone.utc).isoformat()
                            }
                        },
                        "ConditionExpression": "attribute_not_exists(transactionId)"
                    }
                }
            ]
        )
    except ClientError as error:
        if error.response["Error"]["Code"] == "TransactionCanceledException":
            return {
                "statusCode": 409,
                "body": json.dumps({
                    "error": "Account missing, duplicate transaction, or transaction conflict"
                })
            }
        raise

    return {
        "statusCode": 200,
        "body": json.dumps({
            "message": "Deposit recorded!",
            "transactionId": transaction_id
        })
    }
