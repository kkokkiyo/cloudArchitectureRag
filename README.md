# ResearchMate

논문 자료 관리와 근거 기반 질문·답변을 위한 RAG 챗봇 프로젝트입니다.

이번 주 소스는 AWS 배포 환경과 `GET /health`의 기본 응답을 확인하기 위한 것입니다.

- `web/index.html`: S3 웹 파일. 배포할 때 `__HEALTH_ENDPOINT__`를 API Gateway의 전체 `/health` URL로 바꿉니다.
- `api/lambda_function.py`: HTTP API의 Lambda 프록시 통합용 상태 확인 핸들러.

웹 파일은 비공개 S3 버킷에 저장하고 CloudFront OAC로 배포합니다. HTTP API에 CloudFront 주소를 CORS 출처로 등록합니다.
