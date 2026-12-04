#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
export AWS_DEFAULT_REGION=us-east-1
export AWS_REGION=us-east-1
: "${STATEMENT_VPC_ID:?Set STATEMENT_VPC_ID to the existing VPC ID}"
: "${STATEMENT_PUBLIC_SUBNET_IDS:?Set STATEMENT_PUBLIC_SUBNET_IDS to comma-separated public subnet IDs}"

aws sts get-caller-identity
aws cloudformation deploy --stack-name capital-one-statement-storage \
  --template-file statements/storage.yaml --no-fail-on-empty-changeset

stack_output() {
  aws cloudformation describe-stacks --stack-name capital-one-statement-storage \
    --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue | [0]" --output text
}

statement_bucket=$(stack_output StatementBucketName)
statement_repo=$(stack_output RepositoryUri)
statement_tag="release-$(date -u +%Y%m%dT%H%M%SZ)"

aws ecr get-login-password | docker login --username AWS --password-stdin "${statement_repo%%/*}"
docker build --platform linux/amd64 -t "$statement_repo:$statement_tag" statements
docker push "$statement_repo:$statement_tag"
statement_digest=$(aws ecr describe-images --repository-name capital-one-statements \
  --image-ids "imageTag=$statement_tag" --query 'imageDetails[0].imageDigest' --output text)

sam deploy --template-file statements/template.yaml --stack-name capital-one-statements \
  --s3-bucket "$statement_bucket" --s3-prefix deployment \
  --capabilities CAPABILITY_IAM --confirm-changeset --no-fail-on-empty-changeset \
  --parameter-overrides "StatementBucketName=$statement_bucket" "ImageDigest=$statement_digest" \
    "VpcId=$STATEMENT_VPC_ID" "PublicSubnetIds=$STATEMENT_PUBLIC_SUBNET_IDS" \
    "ApiId=${STATEMENT_API_ID:-ufauqp5aw3}" "AuthorizerId=${STATEMENT_AUTHORIZER_ID:-1zwtpn}"
