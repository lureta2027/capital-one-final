import boto3
import json
from datetime import date
from botocore.exceptions import ClientError

dynamodb = boto3.resource("dynamodb")
table = dynamodb.Table("BankAccounts")

def lambda_handler(event, context):
    # Get the authenticated user's ID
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

    # Read information from React
    try:
        body = json.loads(event.get("body") or "{}")
    except (json.JSONDecodeError, TypeError):
        return {
            "statusCode": 400,
            "body": json.dumps({"error": "Invalid JSON"})
        }

    name = body.get("fullName")
    dob = body.get("dob")
    balance = body.get("balanceCents")

    # Validate full name
    if not isinstance(name, str) or not name.strip():
        return {
            "statusCode": 400,
            "body": json.dumps({"error": "Name required"})
        }

    # Validate date of birth
    try:
        birth_date = date.fromisoformat(dob)
        if birth_date > date.today():
            raise ValueError()
    except (TypeError, ValueError):
        return {
            "statusCode": 400,
            "body": json.dumps({"error": "Invalid date of birth"})
        }

    # Validate starting balance (in cents)
    if (
        type(balance) is not int
        or balance < 0
        or balance > 100000000
    ):
        return {
            "statusCode": 400,
            "body": json.dumps({"error": "Invalid starting balance"})
        }

    # Create account in DynamoDB
    account = {
        "userId": user_id,
        "fullName": name.strip(),
        "dob": dob,
        "balanceCents": balance
    }

    try:
        table.put_item(
            Item=account,
            ConditionExpression="attribute_not_exists(userId)"
        )
    except ClientError as error:
        if error.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return {
                "statusCode": 409,
                "body": json.dumps({"error": "Account already exists"})
            }
        raise

    return {
        "statusCode": 200,
        "body": json.dumps({"message": "Account created!"})
    }