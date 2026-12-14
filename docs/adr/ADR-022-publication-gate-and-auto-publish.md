# ADR-022: 공개 발행 게이트와 자동 발행

상태: accepted, 2026-12-11. 소유자가 공개 발행 기능과 자동 발행 활성화를 요청했다.

## 결정

- 검수된 초안은 `POST /control/content/{article_id}/publish`와 관리 페이지의 `공개 발행` 버튼으로 공개한다.
- API는 콘텐츠 명령 연결, 완료 상태, 출처 사용 허용, 모든 claim 검증, content review PASS, 발행 일일 한도를 확인한다.
- `POST /control/policy/auto-publish`는 소유자 감사 이벤트를 남기고 자동 발행 정책을 변경한다.
- 자동 발행은 전체 콘텐츠 팀 흐름과 초안 저장이 끝난 뒤에만 수행한다.
- 공개 일시정지 또는 일일 한도 초과 시 초안으로 보관하고 공개하지 않는다.
- 공개된 글은 `PUBLISHED`와 published revision을 기록하고, 초안과 공개 결과를 UI에서 구분한다.

## 검증

- 기존 JSON 글을 게이트 통과 후 `PUBLISHED`로 전환했다.
- 로컬 블로그와 samsamoo.com 가상호스트에서 글 본문을 확인했다.
- 외부 도메인 직접 확인은 연결 시간 초과로 별도 인프라 점검 대상이다.
