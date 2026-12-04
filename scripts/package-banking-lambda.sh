#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
name="${1:?Usage: scripts/package-banking-lambda.sh FUNCTION_NAME OUTPUT_DIRECTORY}"
output_dir="${2:?Specify an output directory}"
if [[ ! "$name" =~ ^[[:alnum:]]+$ || ! -f "banking-lambda/$name/lambda_function.py" ]]; then
  printf 'Unknown banking function: %s\n' "$name" >&2
  exit 1
fi
mkdir -p "$output_dir"
zip -j "$output_dir/$name.zip" "banking-lambda/$name/lambda_function.py"
