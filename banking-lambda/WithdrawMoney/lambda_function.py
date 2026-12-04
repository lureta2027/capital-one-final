
import boto3
import json
import uuid
from datetime import datetime, timezone
from botocore.exceptions import ClientError

db = boto3.client("dynamodb")

def response(status, data):
    return {
        "statusCode": status,
        "body": json.dumps(data)
    }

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

    try:
        body = json.loads(event.get("body") or "{}")
        amount = body.get("amountCents")
        transaction_id = body.get("transactionId")
    except (ValueError, TypeError):
        return response(400, {"error": "Invalid JSON"})

    if type(amount) is not int or not 1 <= amount <= 1000000:
        return response(400, {"error": "Invalid amount"})

    try:
        transaction_id = str(uuid.UUID(transaction_id))
    except (ValueError, TypeError, AttributeError):
        return response(400, {"error": "Invalid transaction ID"})

    try:
        db.transact_write_items(
            TransactItems=[
                {
                    "Update": {
                        "TableName": "BankAccounts",
                        "Key": {"userId": {"S": user_id}},
                        "UpdateExpression": "SET balanceCents = balanceCents - :amount",
                        "ConditionExpression":
                            "attribute_exists(userId) AND balanceCents >= :amount",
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
                            "transactionType": {"S": "WITHDRAWAL"},
                            "amountCents": {"N": str(amount)},
                            "status": {"S": "PENDING"},
                            "createdAt": {
                                "S": datetime.now(timezone.utc).isoformat()
                            }
                        },
                        "ConditionExpression":
                            "attribute_not_exists(transactionId)"
                    }
                }
            ]
        )
    except ClientError as error:
        if error.response["Error"]["Code"] == "TransactionCanceledException":
            return response(409, {
                "error": "Insufficient funds, missing account, or duplicate transaction"
            })
        raise

    return response(200, {
        "message": "Withdrawal recorded!",
        "transactionId": transaction_id
    })
