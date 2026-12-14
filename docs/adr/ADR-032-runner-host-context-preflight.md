# ADR-032 — runner 호스트 실행 컨텍스트 사전 점검

2026-12-14

## 문제

Control.Web가 Codex의 제한된 작업 셸 안에서 수동 기동되면, 개발팀의 Codex CLI가 중첩 `bwrap` 격리를 만들 때 `RTM_NEWADDR`/`NETLINK_ROUTE` 권한 오류로 실패했다. 기존 `runner.status()`는 CLI 파일과 프로젝트 경로만 확인했기 때문에 이 상태를 `READY`로 표시했고, 모델 호출 뒤에야 실패가 드러났다.

## 결정

- `CodexRunner.status()`가 실제 `bwrap --unshare-user --unshare-net` 사전 점검을 통과한 경우에만 `READY`를 반환한다.
- 점검 실패 시 모델을 호출하지 않고 `BLOCKED`와 원인 증적을 저장한다. sandbox를 끄거나 `--dangerously-bypass-approvals-and-sandbox`를 사용하지 않는다.
- 격리 점검 오류의 stderr에서 비밀을 포함하지 않는 마지막 원인 한 줄만 저장한다.
- Control.Web 복구는 기존 승인된 호스트 실행 서비스 경로에서 수행한다. 작업 셸 안에서 임시로 띄운 프로세스는 runner의 실제 실행 컨텍스트로 간주하지 않는다.

## 검증

- 호스트 실행 컨텍스트의 `bwrap` 사전 점검: PASS
- `/control/runner`: `READY`, `sandboxReady: true`, workspace write: true
- 전체 Python 회귀 테스트: 94개 통과
- 대시보드 테스트: 16개 통과
- 빌드: PASS

과거 `BLOCKED` 기록과 미확정 호출은 삭제하거나 중복 재실행하지 않는다. 새 안건은 현재 runner 상태를 먼저 통과해야 실행된다.
