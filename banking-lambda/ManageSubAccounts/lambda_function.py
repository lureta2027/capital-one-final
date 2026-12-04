import boto3
import json
import uuid
from datetime import datetime, timezone
from boto3.dynamodb.conditions import Key

dynamodb = boto3.resource("dynamodb")
accounts_table = dynamodb.Table("BankAccounts")
sub_accounts_table = dynamodb.Table("BankSubAccounts")


def response(status, data):
    return {"statusCode": status, "body": json.dumps(data)}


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

    if method == "GET":
        res = sub_accounts_table.query(
            IndexName="userId-index",
            KeyConditionExpression=Key("userId").eq(user_id),
        )
        items = [
            {
                "accountId": item["accountId"],
                "accountName": item["accountName"],
                "balanceCents": int(item["balanceCents"]),
                "createdAt": item.get("createdAt", ""),
            }
            for item in res.get("Items", [])
        ]
        return response(200, {"subAccounts": items})

    if method == "POST":
        primary = accounts_table.get_item(Key={"userId": user_id}).get("Item")
        if not primary:
            return response(404, {"error": "Create your primary bank account first"})

        try:
            body = json.loads(event.get("body") or "{}")
        except (ValueError, TypeError):
            return response(400, {"error": "Invalid JSON"})

        account_name = (body.get("accountName") or "").strip()
        balance = body.get("balanceCents", 0)

        if not account_name or len(account_name) > 40:
            return response(400, {"error": "Account name is required (max 40 chars)"})

        if type(balance) is not int or balance < 0 or balance > 100000000:
            return response(400, {"error": "Invalid starting balance"})

        account_id = str(uuid.uuid4())
        item = {
            "accountId": account_id,
            "userId": user_id,
            "accountName": account_name,
            "balanceCents": balance,
            "createdAt": datetime.now(timezone.utc).isoformat(),
        }
        sub_accounts_table.put_item(Item=item)
        return response(201, {"message": f"{account_name} account created!", "subAccount": item})

    return response(405, {"error": "Method not allowed"})