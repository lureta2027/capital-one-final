
import boto3
import psycopg2
import os
import uuid


def lambda_handler(event, context):
    host = os.environ["DB_HOST"]
    port = int(os.environ["DB_PORT"])
    user = os.environ["DB_USER"]
    dynamodb = boto3.resource("dynamodb")
    events_table = dynamodb.Table("TransactionEvents")

    # Generate temporary Aurora credentials
    token = boto3.client("rds").generate_db_auth_token(
        DBHostname=host,
        Port=port,
        DBUsername=user,
        Region="us-east-1"
    )

    # Connect to Aurora
    with psycopg2.connect( 
        host=host,
        port=port,
        user=user,
        password=token,
        dbname=os.environ["DB_NAME"],
        sslmode="require",
        connect_timeout=10
    ) as conn:

        with conn.cursor() as cursor:
            for record in event.get("Records", []):

                if record["eventName"] != "INSERT":
                    continue

                item = record["dynamodb"]["NewImage"]

                # Read transaction information
                transaction_id = str(uuid.UUID(
                    item["transactionId"]["S"]
                ))
                user_id = item["userId"]["S"]
                transaction_type = item["transactionType"]["S"]
                amount = int(item["amountCents"]["N"])

                # Save transaction to Aurora
                cursor.execute("""
                    INSERT INTO transactions
                    (transaction_id, user_id,
                     transaction_type, amount_cents)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (transaction_id) DO NOTHING
                """, (
                    transaction_id,
                    user_id,
                    transaction_type,
                    amount
                ))

    for record in event.get("Records", []):
        if record["eventName"] != "INSERT":
            continue

        transaction_id = record["dynamodb"]["NewImage"]["transactionId"]["S"]

        events_table.update_item(
            Key={"transactionId": transaction_id},
            UpdateExpression="SET #s = :completed",
            ConditionExpression="#s = :pending",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={
                ":completed": "COMPLETED",
                ":pending": "PENDING"
            }
        )
    return {"statusCode": 200}

