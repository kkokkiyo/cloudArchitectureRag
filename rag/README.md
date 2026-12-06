# ResearchMate RAG MVP

기존 ResearchMate의 CloudFront/S3와 HTTP API에 논문 질문 화면과 POST /ask를 추가한다. 논문의 Abstract를 바탕으로 정리한 한국어 요약 자료 열 편를 검색하고, Amazon Bedrock Nova Lite로 읽을 만한 답변을 만든다. 인용은 검색된 문단의 ID만 허용하며 출처를 원문 링크와 함께 돌려준다.

- `handler.py` Lambda 요청 처리, 문단 검색 및 답변 생성
- `corpus.json` 자료 열 편과 검색어, 원문 링크
- `index.html` 질문, 답변, 출처를 표시하는 브라우저 화면
- `deploy.py` 기존 AWS 리소스에 RAG 스택을 배포하고 검증 후 웹 파일 업로드

AWS CloudShell에서 저장소를 내려받고 지정된 AWS 계정에서 `python3 rag/deploy.py --expected-account <AWS-account-id>`를 실행한다. 스크립트는 질문 API를 먼저 확인하고 통과하면 웹 페이지를 업로드한다. 기획서의 OpenSearch 대신 이번 MVP는 소규모 한국어 요약 자료에 대한 어휘 검색을 사용한다. 사용자 문서 업로드, 원문 자동 수집, 인증은 후속 범위다.
