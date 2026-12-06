# ResearchMate 개인 논문 자료함

별도 us-east-1 스택이 Cognito와 JWT 기반 HTTP API, KMS 암호화 자료 버킷, DynamoDB, EventBridge, Step Functions, Textract, Bedrock, OpenSearch Serverless를 구성합니다. 기존 rag/의 공개 초록 기반 시연과 독립적으로 배포합니다.

`python3 week14/stack.py`로 템플릿을 생성해 researchmate-week14 스택에 배포합니다. 스택 생성이 끝나면 `bash week14/publish.sh`가 두 Lambda에 패키지를 업로드하고 CloudFront 웹 파일을 게시합니다. `python3 week14/demo.py`는 전용 검증 사용자로 CC BY 4.0 원문을 등록하고 처리 상태, 비인증 요청 차단, PDF 페이지 인용, 근거 부족 응답을 출력합니다.

운영 환경에서 Cohere Embed Multilingual v3의 1,024차원 응답을 확인했습니다. 신규 스택은 최초 생성이 실패했으며, 실패 이벤트 확인과 종단 간 검증이 필요합니다. 로컬에서 CloudFormation 검증, 인증·소유권 범위·입력 URL·페이지 추출의 기본 검사를 실행했습니다.
