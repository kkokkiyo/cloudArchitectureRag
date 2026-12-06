"""Build the CloudFormation template for the authenticated ResearchMate service."""
import json

NAME = "researchmate-week14"

def ref(name):
    return {"Ref": name}

def get(name, attr):
    return {"Fn::GetAtt": [name, attr]}

def sub(value):
    return {"Fn::Sub": value}

def statement(actions, resources):
    return {"Effect": "Allow", "Action": actions, "Resource": resources}

def role(service, statements):
    return dict(AssumeRolePolicyDocument={"Version": "2012-10-17", "Statement": [
        {"Effect": "Allow", "Principal": {"Service": service}, "Action": "sts:AssumeRole"}]},
        Policies=[{"PolicyName": "ResearchMate", "PolicyDocument": {"Version": "2012-10-17", "Statement": statements}}])

def build(enable_question_route=True):
    resources = {}
    def add(name, kind, depends=None, **properties):
        resources[name] = {"Type": kind, "Properties": properties}
        if depends:
            resources[name]["DependsOn"] = depends

    prefix = sub("researchmate-week14-${AWS::AccountId}")
    add("Key", "AWS::KMS::Key", EnableKeyRotation=True, KeyPolicy={"Version":"2012-10-17","Statement":[
        {"Effect":"Allow","Principal":{"AWS":sub("arn:${AWS::Partition}:iam::${AWS::AccountId}:root")},
         "Action":"kms:*","Resource":"*"}]})
    for bucket in ("Web", "Raw", "Results"):
        encryption = {"SSEAlgorithm": "AES256"} if bucket == "Web" else {"SSEAlgorithm": "aws:kms", "KMSMasterKeyID": get("Key", "Arn")}
        props = dict(PublicAccessBlockConfiguration={k: True for k in ("BlockPublicAcls","IgnorePublicAcls","BlockPublicPolicy","RestrictPublicBuckets")},
                     BucketEncryption={"ServerSideEncryptionConfiguration":[{"ServerSideEncryptionByDefault":encryption}]})
        if bucket == "Raw":
            props["NotificationConfiguration"] = {"EventBridgeConfiguration":{"EventBridgeEnabled":True}}
            props["CorsConfiguration"] = {"CorsRules":[{"AllowedOrigins":[sub("https://${Distribution.DomainName}")],
                "AllowedMethods":["POST","GET"],"AllowedHeaders":["*"],"MaxAge":300}]}
        add(bucket,"AWS::S3::Bucket", **props)
    add("Oac","AWS::CloudFront::OriginAccessControl",OriginAccessControlConfig={
        "Name":prefix,"OriginAccessControlOriginType":"s3","SigningBehavior":"always","SigningProtocol":"sigv4"})
    add("Distribution","AWS::CloudFront::Distribution",DistributionConfig={
        "Enabled":True,"DefaultRootObject":"index.html","PriceClass":"PriceClass_100","HttpVersion":"http2",
        "Origins":[{"Id":"Web","DomainName":get("Web","RegionalDomainName"),"S3OriginConfig":{"OriginAccessIdentity":""},"OriginAccessControlId":get("Oac","Id")}],
        "DefaultCacheBehavior":{"TargetOriginId":"Web","ViewerProtocolPolicy":"redirect-to-https",
                                "CachePolicyId":"4135ea2d-6df8-44a3-9df3-4b5a84be39ad"}})
    add("WebPolicy","AWS::S3::BucketPolicy",Bucket=ref("Web"),PolicyDocument={"Version":"2012-10-17","Statement":[
        {"Effect":"Allow","Principal":{"Service":"cloudfront.amazonaws.com"},"Action":"s3:GetObject",
         "Resource":sub("${Web.Arn}/*"),"Condition":{"StringEquals":{"AWS:SourceArn":sub("arn:aws:cloudfront::${AWS::AccountId}:distribution/${Distribution}")}}}]})
    add("Pool","AWS::Cognito::UserPool",UserPoolName=NAME,AutoVerifiedAttributes=["email"],UsernameAttributes=["email"],
        AdminCreateUserConfig={"AllowAdminCreateUserOnly":False},Policies={"PasswordPolicy":{"MinimumLength":12}})
    add("Domain","AWS::Cognito::UserPoolDomain",Domain=prefix,UserPoolId=ref("Pool"))
    add("Client","AWS::Cognito::UserPoolClient",UserPoolId=ref("Pool"),GenerateSecret=False,
        AllowedOAuthFlowsUserPoolClient=True,AllowedOAuthFlows=["code"],AllowedOAuthScopes=["openid"],
        CallbackURLs=[sub("https://${Distribution.DomainName}/")],LogoutURLs=[sub("https://${Distribution.DomainName}/")],
        SupportedIdentityProviders=["COGNITO"],ExplicitAuthFlows=["ALLOW_USER_PASSWORD_AUTH","ALLOW_REFRESH_TOKEN_AUTH"],
        PreventUserExistenceErrors="ENABLED")
    add("Table","AWS::DynamoDB::Table",BillingMode="PAY_PER_REQUEST",
        KeySchema=[{"AttributeName":"owner","KeyType":"HASH"},{"AttributeName":"paper","KeyType":"RANGE"}],
        AttributeDefinitions=[{"AttributeName":"owner","AttributeType":"S"},{"AttributeName":"paper","AttributeType":"S"}],
        SSESpecification={"SSEEnabled":True,"SSEType":"KMS","KMSMasterKeyId":get("Key","Arn")})
    add("Group","AWS::OpenSearchServerless::CollectionGroup",Name=NAME,Generation="NEXTGEN",StandbyReplicas="ENABLED",
        CapacityLimits={"MinIndexingCapacityInOcu":0,"MinSearchCapacityInOcu":0,"MaxIndexingCapacityInOcu":2,"MaxSearchCapacityInOcu":2})
    add("Network","AWS::OpenSearchServerless::SecurityPolicy",Name=NAME,Type="network",
        Policy=json.dumps([{"Rules":[{"ResourceType":"collection","Resource":[f"collection/{NAME}"]}],"AllowFromPublic":True}]))
    add("Collection","AWS::OpenSearchServerless::Collection",Name=NAME,Type="VECTORSEARCH",CollectionGroupName=NAME,
        depends=["Group","Network"],EncryptionConfig={"KmsKeyArn":get("Key","Arn")})
    models = ["cohere.embed-multilingual-v3","amazon.nova-lite-v1:0"]
    for kind in ("Api","Worker","Question"):
        policies = [
            statement(["logs:CreateLogStream","logs:PutLogEvents"],get(kind+"RuntimeLogs","Arn")),
            statement(["dynamodb:GetItem","dynamodb:Query","dynamodb:PutItem","dynamodb:UpdateItem","dynamodb:DeleteItem"],get("Table","Arn")),
            statement(["s3:GetObject","s3:PutObject","s3:DeleteObject"],[sub("${Raw.Arn}/*"),sub("${Results.Arn}/*")]),
            statement(["kms:Decrypt","kms:GenerateDataKey"],get("Key","Arn")),
            statement(["bedrock:InvokeModel"],[sub("arn:aws:bedrock:${AWS::Region}::foundation-model/"+model) for model in models]),
            statement(["aoss:APIAccessAll"],get("Collection","Arn")),
        ]
        if kind == "Worker":
            policies[1] = statement(["dynamodb:GetItem","dynamodb:UpdateItem"],get("Table","Arn"))
            policies[2:3] = [statement("s3:GetObject",sub("${Raw.Arn}/*")),
                             statement(["s3:GetObject","s3:PutObject"],sub("${Results.Arn}/*"))]
            policies.append(statement(["textract:StartDocumentTextDetection","textract:GetDocumentTextDetection"],"*"))
        if kind == "Question":
            policies[1] = statement("dynamodb:Query",get("Table","Arn"))
            policies[2] = statement("s3:GetObject",sub("${Results.Arn}/*"))
            policies[3] = statement("kms:Decrypt",get("Key","Arn"))
        add(kind+"RuntimeLogs","AWS::Logs::LogGroup",LogGroupName=f"/aws/lambda/{NAME}-{kind.lower()}",RetentionInDays=14)
        add(kind+"Role","AWS::IAM::Role",**role("lambda.amazonaws.com",policies))
        add(kind+"Function","AWS::Lambda::Function",FunctionName=f"{NAME}-{kind.lower()}",Runtime="python3.12",Handler="index.handler",
            Role=get(kind+"Role","Arn"),Timeout=420 if kind=="Worker" else 28,MemorySize=512,
            Environment={"Variables":{"RAW":ref("Raw"),"RESULTS":ref("Results"),"TABLE":ref("Table"),"VECTOR":get("Collection","CollectionEndpoint"),"MODE":kind.lower()}},
            Code={"ZipFile":"def handler(event, context):\n    return {'statusCode': 503, 'body': 'Deploying ResearchMate'}"})
    add("DataAccess","AWS::OpenSearchServerless::AccessPolicy",Name=NAME,Type="data",Policy=sub(json.dumps([{
        "Rules":[{"ResourceType":"index","Resource":[f"index/{NAME}/papers"],"Permission":["aoss:CreateIndex","aoss:DescribeIndex","aoss:ReadDocument","aoss:WriteDocument"]}],
        "Principal":["${ApiRole.Arn}","${WorkerRole.Arn}"]},{
        "Rules":[{"ResourceType":"index","Resource":[f"index/{NAME}/papers"],"Permission":["aoss:ReadDocument"]}],
        "Principal":["${QuestionRole.Arn}"]}])))
    add("HttpApi","AWS::ApiGatewayV2::Api",Name=NAME,ProtocolType="HTTP",CorsConfiguration={
        "AllowOrigins":[sub("https://${Distribution.DomainName}")],"AllowMethods":["GET","POST","PATCH","DELETE","OPTIONS"],
        "AllowHeaders":["authorization","content-type"]})
    add("Authorizer","AWS::ApiGatewayV2::Authorizer",ApiId=ref("HttpApi"),Name="Cognito",AuthorizerType="JWT",
        IdentitySource=["$request.header.Authorization"],JwtConfiguration={"Audience":[ref("Client")],
        "Issuer":sub("https://cognito-idp.${AWS::Region}.amazonaws.com/${Pool}")})
    add("Integration","AWS::ApiGatewayV2::Integration",ApiId=ref("HttpApi"),IntegrationType="AWS_PROXY",
        IntegrationUri=get("ApiFunction","Arn"),PayloadFormatVersion="2.0",TimeoutInMillis=29000)
    add("Route","AWS::ApiGatewayV2::Route",ApiId=ref("HttpApi"),RouteKey="$default",AuthorizationType="JWT",
        AuthorizerId=ref("Authorizer"),Target=sub("integrations/${Integration}"))
    add("QuestionIntegration","AWS::ApiGatewayV2::Integration",ApiId=ref("HttpApi"),IntegrationType="AWS_PROXY",
        IntegrationUri=get("QuestionFunction","Arn"),PayloadFormatVersion="2.0",TimeoutInMillis=29000)
    add("QuestionInvoke","AWS::Lambda::Permission",FunctionName=ref("QuestionFunction"),Action="lambda:InvokeFunction",
        Principal="apigateway.amazonaws.com",SourceArn=sub("arn:aws:execute-api:${AWS::Region}:${AWS::AccountId}:${HttpApi}/*/POST/ask"))
    if enable_question_route:
        add("QuestionRoute","AWS::ApiGatewayV2::Route",depends="QuestionInvoke",ApiId=ref("HttpApi"),
            RouteKey="POST /ask",AuthorizationType="JWT",AuthorizerId=ref("Authorizer"),
            Target=sub("integrations/${QuestionIntegration}"))
    add("Preflight","AWS::ApiGatewayV2::Route",ApiId=ref("HttpApi"),RouteKey="OPTIONS /{proxy+}",
        AuthorizationType="NONE",Target=sub("integrations/${Integration}"))
    add("AccessLogs","AWS::Logs::LogGroup",LogGroupName=f"/aws/apigateway/{NAME}",RetentionInDays=14)
    add("Stage","AWS::ApiGatewayV2::Stage",ApiId=ref("HttpApi"),StageName="$default",AutoDeploy=True,
        DefaultRouteSettings={"ThrottlingBurstLimit":4,"ThrottlingRateLimit":1},
        AccessLogSettings={"DestinationArn":get("AccessLogs","Arn"),"Format":json.dumps({
            "requestId":"$context.requestId","route":"$context.routeKey","status":"$context.status","ms":"$context.responseLatency"})})
    add("Invoke","AWS::Lambda::Permission",FunctionName=ref("ApiFunction"),Action="lambda:InvokeFunction",
        Principal="apigateway.amazonaws.com",SourceArn=sub("arn:aws:execute-api:${AWS::Region}:${AWS::AccountId}:${HttpApi}/*"))
    add("StateRole","AWS::IAM::Role",**role("states.amazonaws.com",[statement("lambda:InvokeFunction",get("WorkerFunction","Arn"))]))
    def task(action, next_state, fail=True):
        state = {"Type":"Task","Resource":"arn:aws:states:::lambda:invoke","Parameters":{
            "FunctionName":get("WorkerFunction","Arn"),"Payload":{"action":action,"event.$":"$"}},
            "OutputPath":"$.Payload","Next":next_state}
        if fail:
            state["Retry"]=[{"ErrorEquals":["States.TaskFailed"],"IntervalSeconds":3,"BackoffRate":2,"MaxAttempts":2}]
            state["Catch"]=[{"ErrorEquals":["States.ALL"],"ResultPath":"$.failure","Next":"RecordFailure"}]
        return state
    states = {"StartAt":"Extract","TimeoutSeconds":900,"States":{
        "Extract":task("extract","OCRNeeded"),
        "OCRNeeded":{"Type":"Choice","Choices":[{"Variable":"$.job","IsPresent":True,"Next":"WaitOCR"}],"Default":"Index"},
        "WaitOCR":{"Type":"Wait","Seconds":8,"Next":"PollOCR"},
        "PollOCR":task("poll","OCRNeeded"),
        "Index":task("index","Complete"),
        "Complete":{"Type":"Succeed"},
        "RecordFailure":task("failed","Failed",False),
        "Failed":{"Type":"Fail","Error":"IngestionFailed"},
    }}
    add("State","AWS::StepFunctions::StateMachine",StateMachineName=NAME,RoleArn=get("StateRole","Arn"),Definition=states)
    add("EventsRole","AWS::IAM::Role",**role("events.amazonaws.com",[statement("states:StartExecution",ref("State"))]))
    add("OnUpload","AWS::Events::Rule",EventPattern={"source":["aws.s3"],"detail-type":["Object Created"],"detail":{
        "bucket":{"name":[ref("Raw")]},"object":{"key":[{"prefix":"papers/"}]}}},
        Targets=[{"Id":"Ingest","Arn":ref("State"),"RoleArn":get("EventsRole","Arn")}])
    outputs = {"Website":sub("https://${Distribution.DomainName}/"),"Api":get("HttpApi","ApiEndpoint"),"Pool":ref("Pool"),
               "Client":ref("Client"),"Auth":sub("https://${Domain}.auth.${AWS::Region}.amazoncognito.com"),
               "WebBucket":ref("Web"),"RawBucket":ref("Raw"),"ResultsBucket":ref("Results"),"Workflow":ref("State"),
               "Collection":get("Collection","CollectionEndpoint")}
    return {"AWSTemplateFormatVersion":"2010-09-09","Description":"ResearchMate private paper library and RAG lifecycle",
            "Resources":resources,"Outputs":{k:{"Value":v} for k,v in outputs.items()}}

if __name__ == "__main__":
    import sys
    print(json.dumps(build(enable_question_route="--prepare" not in sys.argv)))
