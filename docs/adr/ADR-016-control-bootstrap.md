# ADR-016: 독립 Control.Web bootstrap

- 상태: accepted for local bootstrap
- 날짜: 2026-12-09
- 범위: T-020/T-021

## 결정

Control.Web과 ControlStore를 Blog.Web/콘텐츠 DB/실제 LLM에서 분리하고, .NET SDK가 없는 현재 환경에서는 Python 3.12 표준 라이브러리와 SQLite WAL로 최소 구현한다. HTTP 계약과 저장소 경계를 고정하여 이후 승인된 .NET 호스트로 교체할 수 있게 한다.

## 이유

1. 설계는 Control.Web이 블로그보다 먼저 독립 기동해야 한다.
2. 외부 패키지 설치와 .NET SDK 설치는 승인 전 금지다.
3. 표준 라이브러리로 인증·상태·감사·명령 idempotency를 실제 테스트할 수 있다.

## 안전 경계

- bind default: 127.0.0.1
- bearer token: runtime-generated, file mode 0600
- public proxy/DNS/systemd activation: not performed
- actual model/API calls: disabled
- mock runner completion: never reported as completed

## 재검토 조건

.NET SDK/패키지 설치가 승인되고, 동일 API 및 persistence E2E를 통과한 교체 구현이 준비되면 재검토한다.
