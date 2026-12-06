#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export AWS_REGION=us-east-1 AWS_DEFAULT_REGION=us-east-1 AWS_PAGER=""
out=$(mktemp)
work=$(mktemp -d)
trap 'rm -rf "$work" "$out"' EXIT
aws cloudformation describe-stacks --stack-name researchmate-week14   --query 'Stacks[0].Outputs' --output json | jq 'map({key:.OutputKey,value:.OutputValue}) | from_entries' > "$out"
python3 -m pip install --quiet --target "$work" 'pypdf>=5,<7'
cp index.py "$work/index.py"
python3 -m zipfile -c "$out.zip" "$work"/*
for function in worker api question; do
  aws lambda update-function-code --function-name "researchmate-week14-$function" --zip-file "fileb://$out.zip" --query LastUpdateStatus --output text
  aws lambda wait function-updated --function-name "researchmate-week14-$function"
done
rm -f "$out.zip"
python3 - "$out" "$work" <<'PY'
import json
from pathlib import Path
import sys
config = json.loads(Path(sys.argv[1]).read_text())
public = {k:config[k] for k in ("Api","Auth","Client")}
Path(sys.argv[2],"index.html").write_text(Path("index.html").read_text().replace("__CONFIG__",json.dumps(public)))
PY
aws s3 cp "$work/index.html" "s3://$(jq -r .WebBucket "$out")/index.html"   --content-type 'text/html; charset=utf-8' --cache-control no-store
jq '{Website, Api}' "$out"
