"""Submit openly licensed PDFs and report a private AWS end-to-end verification."""
import json
import os
import secrets
import string
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import boto3

REGION = "us-east-1"
STACK = "researchmate-week14"
DEMO = [
    ("Self-RAG: Learning to Retrieve, Generate, and Critique through Self-Reflection",
     "Akari Asai et al.", "2023", "https://arxiv.org/abs/2310.11511"),
    ("RAFT: Adapting Language Model to Domain Specific RAG",
     "Tianjun Zhang et al.", "2024", "https://arxiv.org/abs/2403.10131"),
    ("Ragas: Automated Evaluation of Retrieval Augmented Generation",
     "Shahul Es et al.", "2023", "https://arxiv.org/abs/2309.15217"),
    ("ADCanvas: Accessible and Conversational Audio Description Authoring for Blind and Low Vision Creators",
     "Franklin Mingzhe Li et al.", "2026", "https://storage.googleapis.com/gweb-research2023-media/pubtools/1033936.pdf"),
    ("Ability Heuristics for Conducting Accessibility Inspections",
     "Claire L. Mitchell et al.", "2026", "https://faculty.washington.edu/wobbrock/pubs/chi-26.05.pdf"),
]

def run():
    session=boto3.Session(region_name=REGION)
    outputs=session.client("cloudformation").describe_stacks(StackName=STACK)["Stacks"][0]["Outputs"]
    config={item["OutputKey"]:item["OutputValue"] for item in outputs}
    username=os.getenv("RESEARCHMATE_DEMO_USER","researchmate-week14-verification@example.invalid")
    password="Rm!1"+"".join(secrets.choice(string.ascii_letters+string.digits) for _ in range(30))
    cognito=session.client("cognito-idp")
    try:
        cognito.admin_create_user(UserPoolId=config["Pool"],Username=username,
            UserAttributes=[{"Name":"email","Value":username},{"Name":"email_verified","Value":"true"}],
            MessageAction="SUPPRESS")
    except cognito.exceptions.UsernameExistsException:
        if username!="researchmate-week14-verification@example.invalid":
            raise
    cognito.admin_set_user_password(UserPoolId=config["Pool"],Username=username,Password=password,Permanent=True)
    auth=cognito.initiate_auth(ClientId=config["Client"],AuthFlow="USER_PASSWORD_AUTH",
        AuthParameters={"USERNAME":username,"PASSWORD":password})
    token=auth["AuthenticationResult"]["IdToken"]

    def api(path,method="GET",data=None,authenticated=True):
        headers={"Content-Type":"application/json"}
        if authenticated:
            headers["Authorization"]="Bearer "+token
        req=Request(config["Api"]+path,headers=headers,method=method,
                    data=json.dumps(data,ensure_ascii=False).encode() if data is not None else None)
        at=time.monotonic()
        try:
            with urlopen(req,timeout=33) as res:
                return res.status,json.load(res),round((time.monotonic()-at)*1000)
        except HTTPError as exc:
            return exc.code,json.load(exc),round((time.monotonic()-at)*1000)

    code,_,ms=api("/papers",authenticated=False)
    print(json.dumps({"check":"unauthenticated_list","http":code,"ms":ms}),flush=True)
    assert code==401
    registered={}
    for title,authors,year,url in DEMO:
        code,row,ms=api("/papers","POST",{"title":title,"authors":authors,"year":year,"url":url,"license":"CC BY 4.0"})
        print(json.dumps({"check":"registration","title":title,"http":code,"status":row.get("status"),
                          "error":row.get("error"),"ms":ms},ensure_ascii=False),flush=True)
        if code==200:
            registered[row["paper"]]=title
            if row.get("status")=="failed":
                time.sleep(1.2)
                retry, result, elapsed = api("/papers/"+row["paper"]+"/retry","POST",{})
                print(json.dumps({"check":"retry","title":title,"http":retry,"status":result.get("status"),"ms":elapsed}),flush=True)
        time.sleep(1.2)

    ready={}
    for _ in range(45):
        code,rows,_=api("/papers")
        if code!=200:
            raise RuntimeError(f"List returned HTTP {code}")
        tracked={r["paper"]:r for r in rows if r["paper"] in registered}
        ready={r["paper"]:r["title"] for r in tracked.values() if r["status"]=="ready"}
        print(json.dumps({"check":"ingestion","rows":[[r["title"],r["status"],r.get("failure")] for r in tracked.values()]},
                         ensure_ascii=False),flush=True)
        if len(tracked)==len(registered) and all(r["status"] in ("ready","failed") for r in tracked.values()):
            break
        time.sleep(12)
    assert ready, "No indexed paper"
    for id_,title in ready.items():
        time.sleep(1.2)
        code,result,ms=api("/papers/"+id_+"/summary")
        if code==200 and not result.get("sources"):
            time.sleep(1.2)
            code,result,ms=api("/papers/"+id_+"/summary","POST",{})
        print(json.dumps({"check":"summary","title":title,"http":code,"ms":ms,"sections":list(result),
                          "pages":[s["page"] for s in result.get("sources",[])]},ensure_ascii=False),flush=True)
    outcomes=[]
    for mark, terms, question in [
        ("chi",("ADCanvas",),"ADCanvas의 이용자와 화면해설 작성 기능은 무엇인가요?"),
        ("comparison",("Self-RAG","RAFT"),"Self-RAG와 RAFT에서 검색 문서를 사용하는 방법은 어떻게 다른가요?"),
        ("insufficient",(),"2099년 화성 대통령 선거에서 누가 이겼나요?"),
    ]:
        selected=[k for k,t in ready.items() if any(t.startswith(term) for term in terms)]
        if len(selected)!=len(terms):
            continue
        time.sleep(1.3)
        code,result,ms=api("/ask","POST",{"question":question,"papers":selected})
        print(json.dumps({"check":mark,"http":code,"ms":ms,**result},ensure_ascii=False),flush=True)
        expected = "insufficient_evidence" if mark=="insufficient" else "answered"
        outcomes.append(code==200 and result.get("status")==expected and
                        (mark=="insufficient" or bool(result.get("sources"))))
    print(json.dumps({"test":"completed","passed":sum(outcomes),"cases":len(outcomes),"ready":len(ready),"website":config["Website"]}),flush=True)

if __name__=="__main__":
    run()
