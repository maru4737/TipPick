# ADR-017: 모델·비용 gate와 Astra 차단

- 상태: accepted
- 날짜: 2026-12-09

## 결정

프로젝트 정책상 허용 모델은 로컬 캐시에서 확인한 gpt-5.6-sol/terra/luna로 한정하고 Astra 문자열 및 허용 목록 밖 fallback은 차단한다. 현재 구현은 모델 adapter를 호출하지 않으며, 구독 사용량과 운영 API 장부를 별도 표시한다.

## 이유

- Codex config는 gpt-5.6-luna를 사용하고, 현재 task의 실제 운영 API 인증/가격/잔액은 확인되지 않았다.
- policy.example.json의 paidApiEnabled=false, allowSilentFallback=false, unknown usage hold-and-block을 준수한다.
- 사용량을 구독 한도에서 USD로 추정하거나 API 과금으로 자동 전환하면 안 된다.

## 미완료

- T-030에서 실제 provider usage schema와 pricing version을 승인된 방식으로 검증해야 한다.
- 모델/API smoke는 명시적 승인과 별도 예산 없이는 실행하지 않는다.
