# TipPick Chat Instance Migration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 초안·문서·본문·이미지를 실제 웹 채팅으로 처리하고, 일반 콘텐츠의 Codex CLI 호출을 0회로 만드는 기존 프로젝트 전환.

**Architecture:** 작업 종류별 provider 라우터와 영속 dispatcher를 도입한다. BrowserBridge가 실제 채팅을 전송·회수하며 서버가 상태·증적·파일·발행을 책임진다. 개발 작업은 기존 Codex 실행기로 유지한다.

**Tech Stack:** Python 3.12, SQLite, 기존 HTTP 서버와 unittest. BrowserBridge는 Playwright 후보, 이미지 디코더는 Pillow 후보이며 C-001에서 사용 가능 여부·출처·설치 버전을 검증한다.

**Spec:** `docs/14_CHAT_INSTANCE_ARCHITECTURE.md`, `docs/adr/ADR-039-chat-instance-execution-design.md`.

## Global Constraints

- 이번 문서는 계획이다. 체크박스는 구현·검증을 실제 수행한 구현자만 변경한다.
- Astra 금지, 모델 정체 확인 불가 시 실행 가능하다고 주장하지 않는다.
- 일반 콘텐츠 1건의 목표는 Codex CLI 호출 0회다. 이미지 생성 무료 또는 전체 모델 토큰0을 약속하지 않는다.
- 자동 CLI/API fallback 금지. 기존 작업·공개 글·미확정 호출·사용량 기록 보존.
- 정상 웹 완료 + `NOT_EXPOSED` 허용. `SEND_UNCERTAIN`은 해당 실행만 격리.
- 이미지 필수 요구사항 유지. 실제 공개 bytes를 독립 vision QA로 검수.
- 소스 변경 전 dirty tree를 확인하고 자기수정은 별도 staging checkout/worktree에서 진행한다.
- 운영 반영 전 기존 DB backup, 신규 workflow 필터, 서비스 설정·롤백 준비 필수.

## Review Focus

- 로그인 만료/페이지 변경/모델 표시 부족: 허위 READY·무한 전송이 발생하지 않는가? C-001/C-004.
- 전송 직후 장애와 lease 만료: 대화·콜백·게시글이 중복되지 않는가? C-002/C-004/C-007.
- 정상 웹 응답의 토큰 미제공: 과거 미확정 호출과 섞이거나 새 작업을 막지 않는가? C-003.
- 본문 수정/이미지 교체 후 예전 QA 재사용: 현재 bytes와 다른 승인으로 공개되지 않는가? C-006/C-007.
- CLI 또는 bridge 한쪽 장애: 독립 수집·다른 안건·관리 UI가 멈추지 않는가? C-005/C-008/C-009.

## 티켓 의존관계와 파일 소유권

`C-001 → C-002 → C-003 → C-004 → C-005 → C-006 → C-007 → C-008 → C-009`

C-004의 live 연결이 막혀도 C-002~003 및 mock 기반 C-005~008은 진행할 수 있다. 운영 전환은 실제 연결과 이미지 회수까지 검증된 경우만 가능하다. 다른 모델에게 티켓을 나눌 때 contracts/schema는 먼저 고정하고 각 파일의 동시 편집을 피한다.

아래 신규 파일은 계획상 생성 대상이며 아직 존재하는 것으로 가정하지 않는다. 공통 반환 타입은 spec 6절 계약을 사용한다. `Store`는 새 `ExecutionStore`, `Clock`은 UTC 시각을 반환하는 주입 가능한 callable이다.

## C-001: 실제 채팅 연결 가능성 검증

**Files:** Create `reports/chat-instance-migration/preflight.md`, `requirements-chat-bridge.txt`, `tools/chat_bridge_probe.py`, `tests/test_chat_page_adapter.py`.

**Interfaces:** Produces `CapabilityReport` 필드와 실제 UI 관측 fixture. 공개 보고서에는 개인 대화·계정·세션 비밀을 제외한다. probe는 provider 교체 없이 별도 테스트 대화만 사용한다.

- [ ] 기존 README/AGENTS/관련 ADR 및 현재 변경 내역을 읽고 CLI·브라우저·의존성·운영 서비스 실행 방식을 읽기 전용 확인한다.
- [ ] 공식 지원 방식 및 허용되는 자동화 범위, 실제 계정의 텍스트/이미지/vision 모드, 모델 식별 가능성을 확인해 결과를 문서화한다. 기능마다 `verified/unavailable/unverified`와 증거를 기록한다.
- [ ] `tests/test_chat_page_adapter.py`에 `test_mode_unknown_is_not_ready`, `test_login_expired_is_waiting_login`, `test_streaming_is_not_completion` fixture 테스트를 작성한다.
- [ ] `python3 -m unittest tests.test_chat_page_adapter -v`로 구현 전 실패를 확인한다.
- [ ] `probe_chat(profile_dir: Path) -> dict`를 구현해 승인된 전용 프로필로 짧은 텍스트 전송/회수, 파일 첨부, 실제 이미지 생성/다운로드, vision 첨부 수신을 각각 확인한다. 수행하지 않은 검사는 PASS로 적지 않는다.
- [ ] 같은 대화를 browser restart 뒤 다시 조회하고 기존 응답을 회수한다. 로그인 정보가 로그에 노출되지 않는지 확인한다.
- [ ] fixture 테스트를 통과시키고 비공개 live 증적의 해시/요약만 보고서에 기록한다. 사용 모델·mode를 검증할 수 없으면 운영 전환 blocker로 명시한다.
- [ ] 변경 파일만 검토·커밋한다. 통과 시 transport와 의존성 버전을 확정한다. 실패 시 이유를 기록하고 mock 가능한 후속 티켓을 계속한다.

## C-002: 영속 실행·outbox·migration

**Files:** Create `src/execution/__init__.py`, `contracts.py`, `store.py`, `migrations.py` in that directory; `schemas/execution-request.schema.json`, `schemas/execution-result.schema.json`; `tests/test_execution_store.py`. Modify `src/control/store.py`의 새 열과 INSERT 호환 코드.

**Interfaces:**

- Produces spec 6절의 모든 공통 타입.
- `ExecutionStore.reserve(request: ExecutionRequest) -> ExecutionHandle`.
- `ExecutionStore.claim(worker_id: str, now: datetime, ttl_seconds: int) -> dict | None`.
- `ExecutionStore.renew(execution_id: str, epoch: int, now: datetime) -> bool`.
- `ExecutionStore.apply_observation(observation: ExecutionObservation, epoch: int) -> bool`.
- `migrate(db: sqlite3.Connection) -> None`.

- [ ] `test_reserve_is_idempotent`는 같은 입력으로 실행/outbox가 각1개인지 검사한다. `test_stale_epoch_rejected`는 이전 lease의 결과가 현재 상태를 바꾸지 못하는지 검사한다.
- [ ] `test_migration_twice_preserves_legacy`는 기존 구조 fixture에 두 번 migration 후 명령·글 식별자·영수증이 그대로인지 검사한다. `test_request_saved_before_dispatch`는 DB 장애 시 외부 전송0회를 검사한다.
- [ ] `python3 -m unittest tests.test_execution_store -v`로 실패 확인 후 spec 7절 테이블과 additive migration을 구현한다. 기존 positional INSERT를 전부 열 이름 명시형으로 바꾼다.
- [ ] 동일 테스트를 통과시키고 데이터 보존 결과와 schema checksum을 기록한다.
- [ ] 이 티켓 변경만 검토·커밋한다.

## C-003: provider 라우팅과 사용량·완료 분리

**Files:** Create `src/execution/router.py`, `src/execution/usage.py`, `src/execution/providers/__init__.py`, `src/execution/providers/local.py`, `src/execution/providers/codex.py`, `config/execution-routing.example.json`, `tests/test_execution_routing.py`, `tests/test_execution_usage.py`. Modify `src/content/worker.py`, `src/control/store.py`, `schemas/task-result.schema.json`, `AGENTS.md`의 관련 계약.

**Interfaces:**

- `resolve_route(task_kind: str, routing: dict) -> dict` returns `{provider, profile_key, route_version}`.
- `validate_completion(request: ExecutionRequest, observation: ExecutionObservation) -> None`.
- `validate_usage(provider: str, usage: dict) -> None`.
- `CodexProvider`, `LocalProvider` implement spec `Provider` protocol.
- CLI의 `ContentWorker.invoke`는 legacy wrapper로 유지하고 새 DAG에서 직접 호출하지 않는다.

- [ ] `test_text_routes_to_chat`, `test_code_routes_to_cli`, `test_crawl_routes_local`, `test_unknown_route_no_fallback`으로 spec 4절 매핑을 고정한다.
- [ ] `test_confirmed_web_without_tokens_is_valid`, `test_missing_completion_is_not_success`, `test_legacy_unknown_not_promoted`, `test_null_usage_is_not_displayed_as_zero`를 작성한다.
- [ ] `python3 -m unittest tests.test_execution_routing tests.test_execution_usage -v`로 실패를 확인한다.
- [ ] 설정·완료·사용량 검증 함수를 구현한다. 문자열 Instant를 CLI 모델 ID로 변환하지 않는다. 모델 검증은 별도 capability evidence를 사용한다.
- [ ] schema version2에 nullable model/사용량 및 evidence 필드를 명시하고 legacy schema 읽기를 보존한다. AGENTS의 정수 receipt 필수 조건을 ADR-039의 provider별 계약으로 갱신하되 금지 모델·권리·독립 QA는 유지한다.
- [ ] 관련 테스트와 기존 `tests.test_budget_watchdog`을 통과시키고 검토·커밋한다.

## C-004: ChatWebProvider와 BrowserBridge

**Files:** Create `src/execution/providers/chat_web.py`, `src/chat_bridge/__init__.py`, `service.py`, `page_adapter.py`, `journal.py`, `cli.py` in that directory; `tests/test_chat_bridge.py`, `tests/test_chat_recovery.py`. Extend C-001의 UI fixture tests.

**Interfaces:**

- `ChatWebProvider` implements `Provider` protocol; spec 5.2절 `ChatPageAdapter` 사용.
- `BridgeJournal.mark_submitting(execution_id: str, marker: str, conversation_id: str) -> None`.
- `BridgeJournal.find_turn(execution_id: str) -> dict | None`.
- `BridgeService.process(request: ExecutionRequest) -> ExecutionObservation`.

- [ ] `test_crash_after_send_observes_existing_turn`은 전송 성공 직후 장애/재기동에도 submit 호출1회를 검증한다.
- [ ] `test_login_expiry_keeps_job`, `test_dom_change_not_fake_completion`, `test_expired_image_url_not_asset`, `test_late_callback_after_cancel_ignored`, `test_concurrent_profile_owner_rejected`를 작성한다.
- [ ] `python3 -m unittest tests.test_chat_bridge tests.test_chat_recovery tests.test_chat_page_adapter -v`로 실패를 확인한다.
- [ ] C-001에서 관측한 UI만 사용하는 adapter·persistent profile·journal·인증된 bridge 통신을 구현한다. provider별 deadline과 준비 상태 확인을 생성 호출과 분리한다.
- [ ] 내부 API에 command/task 소유권·epoch·hash·크기 검사를 넣는다. private profile path는 외부 응답에서 제거한다.
- [ ] mock fault injection 테스트를 통과시킨다. C-001 통과 시 실제 대화1건을 restart 후 자동 회수하고 증적을 남긴다.
- [ ] 구현·한계·live 확인 여부를 검토·커밋한다. mock만 통과했으면 provider ready를 운영 기본값으로 켜지 않는다.

## C-005: 수집·기획·본문·문서 DAG

**Files:** Create `src/content/workflow.py`, `src/content/prompts.py`, `src/execution/dispatcher.py`, `tests/test_chat_content_workflow.py`. Modify `src/content/orchestrator.py`, `collection.py`, `worker.py`, `src/control/server.py`, `store.py`, `operations.py`.

**Interfaces:**

- `build_workflow(command: dict, source_refs: list[str]) -> list[dict]`; node는 `{step_key, task_kind, role, dependencies, input_refs, image_requirement}`.
- `advance_command(command_id: str, store: ExecutionStore) -> str`는 가능한 단계를 예약하고 즉시 반환한다.
- `build_prompt(task_kind: str, context: dict) -> str`; 텍스트 JSON과 이미지 생성 prompt를 분리한다.
- `Dispatcher.tick(now: datetime) -> int`는 진행한 실행 수를 반환한다.

- [ ] `test_content_completes_when_cli_disabled`에서 Codex subprocess를 호출하면 즉시 실패하도록 mock하고 본문 생성 완료를 검증한다.
- [ ] `test_source_fetch_survives_chat_outage`, `test_document_request_not_published`, `test_repair_reexecutes_only_dependents`, `test_writer_and_reviewer_separate_chats`, `test_provider_quota_wait_not_blindly_requeued`를 작성한다.
- [ ] `python3 -m unittest tests.test_chat_content_workflow tests.test_collection -v`로 신규 실패/기존 기준을 확인한다.
- [ ] 수집과 요약을 분리하고 3회 기본 텍스트 DAG를 구현한다. content run의 route/workflow version을 시작 시 고정한다. 서비스의 콘텐츠 readiness를 CLI readiness에서 분리한다.
- [ ] `_call`의 신규 경로를 실행 ID 조회/예약/결과 적용으로 연결한다. legacy CLI 흐름은 기존 run에만 유지한다. 새 상태·사용량을 `_process`, waiter, operations, watchdog 조회에 일관되게 반영한다.
- [ ] 신규 테스트와 기존 `tests.test_content_execution`, `tests.test_content_recovery`, `tests.test_daily_content`를 통과시킨다. 구형10팀 테스트는 legacy에 유지하고 신규DAG에는 별도 기대값을 사용한다.
- [ ] 입력·결과 계약과 CLI 호출0 증적을 검토·커밋한다.

## C-006: 실제 이미지 회수·독립 vision 검수

**Files:** Create `src/content/assets.py`, `src/content/image_workflow.py`, `tests/test_chat_image_workflow.py`, `tests/test_asset_ingestion.py`. Modify `src/content/pipeline.py`, `workflow.py`, `orchestrator.py`, `schemas/image-review.schema.json`의 필요 호환 필드.

**Interfaces:**

- `ingest_image(execution_id: str, staged_path: Path, provenance: dict) -> str` returns artifact ID.
- `prepare_public_image(artifact_id: str) -> str` returns derivative artifact ID.
- `validate_visual_review(review: dict, artifact_id: str, brief_hash: str, content_hash: str) -> None`.
- `advance_image_workflow(command_id: str) -> str`.

- [ ] `test_required_image_not_downgraded`, `test_real_image_attachment_required`, `test_hash_only_review_rejected`, `test_writer_repair_preserves_image`, `test_changed_derivative_invalidates_review`를 작성한다.
- [ ] `test_path_escape_rejected`, `test_symlink_rejected`, `test_fake_png_rejected`, `test_pixel_bomb_rejected`, `test_unapproved_asset_not_public`를 작성한다.
- [ ] `python3 -m unittest tests.test_chat_image_workflow tests.test_asset_ingestion -v`로 실패를 확인한다.
- [ ] 이미지 수신·decode·metadata 제거·derivative·첨부 전송·수정 요청·parent version을 구현한다. 원시 파일은 기존 공개 assets에 직접 놓지 않는다.
- [ ] `_call`의 실제 이미지 입력 없는 해시 자동 승인을 신규 경로에서 제거한다. 이미지 생성과 시각 QA는 독립 conversation이어야 한다.
- [ ] fixture 이미지로 기술 검사와 실제 첨부 참조 계약을 통과시킨다. live 연결 가능 시 상황 이미지1개 생성→독립 시각 검수→회수까지 확인한다. mock을 실제 시각 검수로 보고하지 않는다.
- [ ] 파일 hash·검수 hash 연결과 수정 후 재검수 증적을 검토·커밋한다.

## C-007: provider 독립 발행 gate와 재시작

**Files:** Create `src/content/publication.py`, `tests/test_publication_manifest.py`. Modify `src/blog/store.py`, `src/content/orchestrator.py`, `src/content/workflow.py`, `src/blog/server.py`의 자산 제공 경계.

**Interfaces:**

- `build_manifest(command_id: str) -> dict`.
- `validate_manifest(manifest: dict) -> None`.
- `publish_manifest(manifest_id: str) -> dict` returns `{article_id, revision_id, public_path}`.

- [ ] `test_web_review_without_usage_can_publish`, `test_stale_content_review_rejected`, `test_missing_required_image_rejected`, `test_crash_after_blog_commit_no_duplicate`, `test_cancel_before_publish_rejected`를 작성한다.
- [ ] `python3 -m unittest tests.test_publication_manifest tests.test_blog -v`로 실패와 기존 gate를 확인한다.
- [ ] `save_reviewed_draft`의 신규경로에서 정수 토큰 대신 completion·독립성·현재 hash로 검수 증거를 확인한다. legacy 데이터는 adapter로 읽는다.
- [ ] 승인된 derivative만 immutable URL로 제공하고 BlogStore transaction에서 현재 revision을 재확인한다. control/blog 두 DB 사이 장애 후 manifest를 대조해 복구한다.
- [ ] 취소·재기동·중복 callback·수정 후 hash 변경 테스트를 통과시킨다. 공개 HTTP 검사는 정확한 본문/이미지 bytes를 대조한다.
- [ ] 발행 경계 변경을 독립 검토 후 커밋한다.

## C-008: 관제 UI·설정·사용량 표시

**Files:** Modify `src/control/server.py`, `owner_ui.py`, `dashboard.js`, `content_ui.py`, `store.py`; create `tests/test_provider_control.py`; extend existing UI/API tests.

**Interfaces:** spec 10절 API. provider별 `status`, `reason`, `capabilities`; 실행 응답의 `provider`, `role`, `stage`, `summary`, `conversationRef`, `artifactRefs`, `usage`를 UI에 전달한다. 세션 비밀은 반환하지 않는다.

- [ ] `test_missing_usage_shows_unavailable`, `test_flow_click_opens_stage`, `test_followup_keeps_parent_command`, `test_provider_outage_not_global_failure`, `test_internal_bridge_route_not_public`를 작성한다.
- [ ] `python3 -m unittest tests.test_provider_control tests.test_control -v`로 실패를 확인한다.
- [ ] 단계별 한국어 설명·대화·이미지 비교·수정 요청·실행 경로 설정을 구현한다. 일반 화면에 raw JSON을 노출하지 않는다. 설정 변경은 이후 신규 실행에만 적용한다.
- [ ] 360px/desktop에서 실제 UI로 지시→진행 node 클릭→수정 요청→공개 글 이동을 검사한다. reduced motion도 확인한다.
- [ ] 기존 UI 검사와 신규 API 검사를 통과시키고 화면 증적을 검토·커밋한다.

## C-009: 무인 서비스·전환·복구·최종 인수

**Files:** Create `ops/ai-blog-factory-chat-bridge.service.example`, `ops/run-chat-bridge.sh`, `reports/chat-instance-migration/acceptance.md`; modify `ops/run-control.sh`가 필요하면 호환적으로 수정, `src/control/watchdog.py`, `daily_content.py`, `README.md`. Create `tests/test_chat_operations.py`.

**Interfaces:** `python3 -m src.chat_bridge.cli serve`; 기존 Control.Web/Blog.Web 실행 명령 유지. 서비스 경로·포트는 기존 인벤토리와 충돌하지 않게 구현 시 확정하고 공개 문서에 비밀을 적지 않는다.

- [ ] `test_schedule_dedupes_kst_day`, `test_cli_outage_keeps_chat_collection`, `test_restart_recovers_external_turn`, `test_rollback_does_not_dispatch_new_workflow`를 작성한다.
- [ ] `python3 -m unittest tests.test_chat_operations -v`로 실패를 확인한다.
- [ ] service·환경변수·profile 소유권·watchdog·기동 readiness를 구현한다. terminal 종료와 재시작 테스트는 승인된 서비스에서 수행하고 임시 foreground 실행으로 대체하지 않는다.
- [ ] `python3 -m unittest discover -s tests -v`, `python3 -m compileall -q src tests`, `git diff --check`와 프로젝트의 기존 frontend/build 검사를 실행한다. 실패를 환경 오류와 코드 오류로 분리해 해결한다.
- [ ] DB 복사본으로 migration/rollback을 검증한다. 운영 backup과 수신 명령 수·공개 글 ID 대조를 준비한다.
- [ ] 실제 Control.Web에서 텍스트1건·이미지1건을 접수해 공개 URL과 이미지 표시까지 확인한다. 별도 작업을 실행 중에 service 재시작하고 중복 없이 완료되는지 확인한다.
- [ ] AC-01~12의 actual/mock/not_run 결과, Codex 호출수, web 대화수, 관측 사용량, 남은 제약을 acceptance.md에 기록한다. 충족되지 않은 live 기능이 있으면 운영 기본 경로 전환을 완료 처리하지 않는다.
- [ ] 신규 지시만 chat-v1으로 전환하고 재확인한다. 변경 파일·실제 테스트·운영 상태·롤백 방법을 보고한다. 별도 요청이 없으면 저장소 push는 하지 않는다.

## 다른 구현 모델에 전달할 프롬프트

```text
현재 TipPick 프로젝트의 채팅 인스턴스 전환을 구현해줘.
먼저 README.md, AGENTS.md, docs/14_CHAT_INSTANCE_ARCHITECTURE.md,
docs/adr/ADR-039-chat-instance-execution-design.md,
docs/plans/2026-12-15-chat-instance-migration.md를 읽어.

목표는 초안·문서·본문·이미지 제작을 실제 웹 채팅 인스턴스로 옮기고,
일반 수집·저장·발행은 서버 코드로, 프로젝트 코드 변경은 Codex CLI로 처리하는 것이다.
채팅이라는 이름의 Codex/API wrapper나 매번 사람이 붙여넣는 흐름으로 대체하지 마.
일반 콘텐츠 생성에서 CLI 호출0회를 검증하되 이미지/추론 사용량까지 무료라고 주장하지 마.

C-001부터 순서대로 구현하고 현재 dirty tree를 보존해.
실제 웹 자동 전송·결과 회수·이미지 다운로드·모델 확인·로그인 유지부터 검증해.
웹 모델을 확인할 수 없다면 Astra 금지 정책과의 충돌을 정확히 기록하고
검증되지 않은 모델을 허용한 것으로 처리하지 마. 이 경우 mock 가능한 개발은 계속해.
provider별 실행 완료와 usage 미제공을 분리하고 이전 미확정 호출을 덮어쓰지 마.
이미지는 실제 bytes를 독립 vision QA에 첨부하고 승인된 최종 hash만 공개해.
신규 실행만 새 workflow를 쓰고 이미 공개된 글과 진행 중 작업을 보호해.
실제 관리 화면에서 텍스트/이미지 콘텐츠 생성→검수→수정→공개→재시작 복구를 검증해.
구현·테스트·증적·한계를 티켓별로 저장하고 확인하지 않은 항목은 완료 처리하지 마.
이번 요청은 구현이며 별도 승인 없이 API 유료 경로로 전환하거나 git push하지 마.
```

## 설계 자체 검토

- 요청한 작업 분리: C-003/C-005. 문서 생성은 공개 글과 분리했다.
- 실제 웹 연결과 무인 결과 회수: C-001/C-004/C-009. 앱 전용 도구에 대한 서버 의존을 배제했다.
- 기존 영수증 결합 제거: C-003/C-005/C-007. 과거 미확정 실행과 신규 미제공 usage를 구분했다.
- 이미지 누락/실제 시각 검수: C-006/C-007.
- 기존 데이터·서비스·사용량 보존과 UI: C-002/C-008/C-009.
- 미해결 외부 전제: 실제 계정의 자동화 가능성·정확한 모델 식별·vision/이미지 기능. C-001에서 확인하며 가짜 endpoint나 무료 가정을 사용하지 않는다.
