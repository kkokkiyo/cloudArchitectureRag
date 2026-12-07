"""Deploy ResearchMate into the existing Week 12 HTTP API and web bucket."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
from urllib import request

ROOT = Path(__file__).resolve().parent
REGION = "ap-northeast-2"
MODEL_REGION = "us-east-1"
MODEL = "amazon.nova-lite-v1:0"
PROJECT = "researchmate-week13-rag"
API_ID = "n2mplvkt72"
ORIGIN = "https://d21vobu9lslfkp.cloudfront.net"
BUCKET = "researchmate-week12-webbucket-xozqyccllanj"
API = f"https://{API_ID}.execute-api.{REGION}.amazonaws.com"
ROUTE = "POST /ask"


def aws(*args):
    return subprocess.check_output(["aws", "--region", REGION, "--no-cli-pager", *args], text=True)


def aws_json(*args):
    return json.loads(aws(*args, "--output", "json"))


def ref(name):
    return {"Ref": name}


def attr(name, attribute):
    return {"Fn::GetAtt": [name, attribute]}


def resource(kind, **properties):
    return {"Type": kind, "Properties": properties}


def build_template():
    corpus_literal = (ROOT / "corpus.json").read_text(encoding="utf-8").strip()
    handler = (ROOT / "handler.py").read_text(encoding="utf-8")
    inline = handler.replace('Path(__file__).with_name("corpus.json").read_text(encoding="utf-8")', repr(corpus_literal), 1)
    model_arn = f"arn:aws:bedrock:{MODEL_REGION}::foundation-model/{MODEL}"
    return {"Description": "ResearchMate week 13 RAG route", "Resources": {
        "Role": resource("AWS::IAM::Role",
                         AssumeRolePolicyDocument={"Version": "2012-10-17", "Statement": [
                             {"Effect": "Allow", "Action": "sts:AssumeRole", "Principal": {"Service": "lambda.amazonaws.com"}}]},
                         ManagedPolicyArns=["arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"],
                         Policies=[{"PolicyName": "NovaLiteInference", "PolicyDocument": {
                             "Version": "2012-10-17", "Statement": [{"Effect": "Allow",
                             "Action": "bedrock:InvokeModel", "Resource": model_arn}]}}]),
        "Fn": resource("AWS::Lambda::Function", Runtime="python3.12", Handler="index.lambda_handler",
                       Role=attr("Role", "Arn"), MemorySize=256, Timeout=20, Code={"ZipFile": inline},
                       Environment={"Variables": {"BEDROCK_REGION": MODEL_REGION, "BEDROCK_MODEL_ID": MODEL}}),
        "Integration": resource("AWS::ApiGatewayV2::Integration", ApiId=API_ID,
                                IntegrationType="AWS_PROXY", IntegrationUri=attr("Fn", "Arn"),
                                PayloadFormatVersion="2.0", TimeoutInMillis=22000),
        "Route": resource("AWS::ApiGatewayV2::Route", ApiId=API_ID, RouteKey=ROUTE,
                          Target={"Fn::Join": ["/", ["integrations", ref("Integration")]]}),
        "Permission": resource("AWS::Lambda::Permission", FunctionName=attr("Fn", "Arn"),
                               Action="lambda:InvokeFunction", Principal="apigateway.amazonaws.com",
                               SourceArn={"Fn::Sub": f"arn:aws:execute-api:{REGION}:${{AWS::AccountId}}:{API_ID}/*/POST/ask"}),
    }}


def prepare_http_api():
    api = aws_json("apigatewayv2", "get-api", "--api-id", API_ID)
    if api["ApiEndpoint"] != API:
        raise RuntimeError("Unexpected deployed HTTP API")
    stage = aws_json("apigatewayv2", "get-stage", "--api-id", API_ID, "--stage-name", "$default")
    if not stage.get("AutoDeploy"):
        raise RuntimeError("The existing stage does not auto-deploy")
    cors = api.get("CorsConfiguration", {})
    for key, new in {"AllowOrigins": [ORIGIN, "https://d3pcdku8t0pt4f.cloudfront.net"], "AllowMethods": ["POST"], "AllowHeaders": ["content-type"]}.items():
        cors[key] = sorted(set(cors.get(key, []) + new))
    aws("apigatewayv2", "update-api", "--api-id", API_ID, "--cors-configuration", json.dumps(cors))
    return stage


def smoke(question):
    req = request.Request(API + "/ask", method="POST", headers={"Content-Type": "application/json", "Origin": ORIGIN},
                          data=json.dumps({"question": question}, ensure_ascii=False).encode())
    with request.urlopen(req, timeout=26) as result:
        assert result.headers.get("access-control-allow-origin") == ORIGIN, "Unexpected CORS response"
        return json.load(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-account", required=True)
    args = parser.parse_args()
    if aws_json("sts", "get-caller-identity")["Account"] != args.expected_account:
        raise RuntimeError("Unexpected AWS account")
    aws("s3api", "head-bucket", "--bucket", BUCKET, "--expected-bucket-owner", args.expected_account)
    stage = prepare_http_api()
    with tempfile.TemporaryDirectory() as workspace:
        workspace = Path(workspace)
        template = workspace / "stack.json"
        template.write_text(json.dumps(build_template(), ensure_ascii=True), encoding="utf-8")
        print(aws("cloudformation", "deploy", "--stack-name", PROJECT, "--template-file", str(template),
                  "--capabilities", "CAPABILITY_IAM", "--no-fail-on-empty-changeset"), flush=True)
        settings = stage.get("RouteSettings") or {}
        settings[ROUTE] = dict(settings.get(ROUTE, {}), ThrottlingBurstLimit=2, ThrottlingRateLimit=0.5)
        aws("apigatewayv2", "update-stage", "--api-id", API_ID, "--stage-name", "$default",
            "--route-settings", json.dumps(settings))
        answer = smoke("Self-RAG와 RAFT는 검색된 문서를 어떻게 활용하나요?")
        expected = {"https://arxiv.org/abs/2310.11511", "https://arxiv.org/abs/2403.10131"}
        if answer.get("status") != "answered" or {s["url"] for s in answer["sources"]} != expected:
            raise RuntimeError(f"Compare question did not cite both papers: {answer}")
        empty = smoke("서울에서 가장 유명한 식당은 어디인가요?")
        if empty.get("status") != "insufficient_evidence" or empty.get("sources"):
            raise RuntimeError(f"Unexpected out-of-scope response: {empty}")
        print(json.dumps({"compare": answer, "out_of_scope": empty}, ensure_ascii=False), flush=True)
        html = workspace / "index.html"
        html.write_text((ROOT / "index.html").read_text(encoding="utf-8").replace("__ASK_ENDPOINT__", API + "/ask"), encoding="utf-8")
        aws("s3api", "put-object", "--bucket", BUCKET, "--expected-bucket-owner", args.expected_account,
            "--key", "rag/index.html", "--body", str(html), "--content-type", "text/html; charset=utf-8",
            "--cache-control", "no-cache, max-age=0")
    print(f"Published {ORIGIN}/rag/index.html", flush=True)


if __name__ == "__main__":
    main()
