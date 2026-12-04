
import boto3
import json

table = boto3.resource("dynamodb").Table("BankAccounts")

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

    result = table.get_item(Key={"userId": user_id})
    account = result.get("Item")

    if not account:
        return {
            "statusCode": 404,
            "body": json.dumps({"error": "Account not found"})
        }

    return {
        "statusCode": 200,
        "body": json.dumps({
            "fullName": account["fullName"],
            "balanceCents": int(account["balanceCents"])
        })
    }
