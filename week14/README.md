# ResearchMate 개인 논문 자료함

별도 us-east-1 스택이 전용 등록 Lambda·페이지 분할 및 색인 Lambda·전용 질문 Lambda와 Cognito JWT 기반 HTTP API, KMS 암호화 자료 버킷, DynamoDB, EventBridge, Step Functions, Textract, Bedrock, OpenSearch Serverless를 구성합니다. 기존 rag/의 공개 초록 기반 시연과 독립적으로 배포합니다.

`python3 week14/stack.py`로 템플릿을 생성해 researchmate-week14 스택에 배포합니다. 스택 생성이 끝나면 `bash week14/publish.sh`가 세 Lambda에 패키지를 업로드하고 CloudFront 웹 파일을 게시합니다. `python3 week14/demo.py`는 전용 검증 사용자로 CC BY 4.0 원문을 등록하고 처리 상태, 비인증 요청 차단, PDF 페이지 인용, 근거 부족 응답을 출력합니다.

운영 주소는 https://d3pcdku8t0pt4f.cloudfront.net/ 입니다. 2026년 12월 7일 KST에 AWS에서 원문 5편 등록과 색인, PDF 페이지가 포함된 요약 5편, 단일 논문 질문·비교·근거 없음 응답을 확인했습니다. 다른 사용자 문서 조회와 검색은 404, 비인증 자료함 조회는 401로 차단됐습니다. 이미지형 PDF는 사전 서명 업로드 후 Textract OCR과 색인을 거쳐 PDF 1쪽 근거를 반환했습니다.

NextGen 컬렉션 그룹은 대기 복제본을 활성화하고 최소 0 OCU, 최대 2 OCU를 읽기와 쓰기에 각각 지정합니다. API는 요청 제한을 적용합니다.

초기 통합 API가 있는 스택을 전환할 때는 `python3 week14/stack.py --prepare` 템플릿으로 새 질문 Lambda와 권한을 먼저 배포합니다. `publish.sh`로 코드 게시가 끝나면 기본 템플릿으로 갱신해 JWT 보호 `POST /ask`를 전용 Lambda에 연결합니다. 자료 등록은 기존 JWT 보호 등록 Lambda를 이용합니다.
