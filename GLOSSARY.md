# Glossary

| 용어 | 의미 |
|---|---|
| Control.Web | 공개 블로그와 분리된 내부 loopback 업무 지시/관제 호스트 |
| ControlStore | 단일 writer 계약을 지향하는 SQLite WAL 영속 상태 저장소 |
| WAITING_FOR_RUNNER | 명령은 접수·계획·대화 증적까지 저장됐지만 실제 DevRunner/모델이 연결되지 않은 상태 |
| WAITING_APPROVAL | 정책/콘텐츠/공개 영향 때문에 소유자 승인 전 실행하지 않는 상태 |
| MOCK_ONLY | 실제 AI/API가 아닌 결정적 로컬 흐름 |
| NOT_CONNECTED | 외부 모니터/API/분석 등 연결 증적이 없는 상태 |
| planHash | 검증된 명령 계획의 canonical JSON SHA-256 |
| idempotency | 같은 actor/client request 또는 message key의 재전송을 한 번만 처리하는 계약 |
| fencing | 만료된 worker가 늦게 side effect를 커밋하지 못하게 하는 epoch/attempt 검증 |
| 독립 QA | 제작/구현 주체와 다른 권한 경계에서 실제 결과를 검수하는 역할 |
| 실비 | 공급자가 실제 반환한 receipt/usage와 승인된 가격표로 확정된 비용 |
| 추정비 | 계획/가격표/토큰 추정치로, 실비와 별도로 표시 |
