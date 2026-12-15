# TipPick 채팅 인스턴스 중심 콘텐츠 운영 설계

작성일: 2026-12-15. 상태: **구현용 설계안 / 미구현**.

요청 범위: 기존 TipPick에서 초안·문서·본문·이미지 제작을 웹 ChatGPT 채팅 인스턴스로 이전하고, 개발 작업은 Codex CLI에 남긴다. 구현은 다른 모델이 맡는다. 이 문서는 운영 서비스, 모델 설정, DB를 변경하지 않는다.

구현 순서는 [구현 계획](plans/2026-12-15-chat-instance-migration.md), 판단 근거는 [ADR-039](adr/ADR-039-chat-instance-execution-design.md)를 따른다. 기존 소스와 증적은 보존한다. 기존 `docs/superpowers/`는 Git 제외 경로이므로 전달용 계획은 추적 가능한 `docs/plans/`에 저장한다.

## 1. 제품 목표와 성공 기준

사용자가 관리 페이지에 “현관 정리 팁을 상황 이미지와 함께 만들어 공개해줘”라고 입력하면:

1. 서버가 지시를 먼저 저장하고 콘텐츠 제작 단계로 분해한다.
2. 수집기가 검색 결과·RSS·허용된 공개 페이지를 수집한다. 수집 자체에는 모델을 호출하지 않는다.
3. 채팅 인스턴스에서 기획·자료 요약·초안·본문을 작성한다.
4. 다른 채팅 인스턴스에서 내용을 검수하고 수정 요청을 전달한다.
5. 이미지 전용 채팅에서 실제 상황 이미지를 생성하고, 독립 시각 검수에서 실제 이미지 파일을 확인한다.
6. 서버가 검수된 글과 이미지 버전을 묶어 저장·발행하고 공개 URL을 확인한다.
7. 관리 페이지에서 현재 단계, 작업 대화, 수정 내역, 결과 글, 이미지, 실행 경로를 확인한다.

일반 콘텐츠 1건의 목표는 **Codex CLI 호출 0회**다. 이는 모든 모델 토큰이 0이라는 뜻이 아니다. 코드 수정·테스트 작성·복잡한 기술 문제 해결에만 CLI를 사용한다. 이미 작성된 코드의 실행, 파일 저장, 테스트 명령 실행, HTTP 확인, 발행 자체는 서버 작업으로 충분하며 매번 CLI 모델을 호출하지 않는다.

초기 전환의 필수 완료 조건은 실제 웹 채팅 자동 전송·완료 응답 회수·이미지 파일 회수·서비스 재시작 후 복구다. 모의 어댑터 또는 복사·붙여넣기 화면만 구현하고 전환 완료라고 보고하면 안 된다.

## 2. 확인된 사실과 구현 전 확인할 사항

### 2.1 사용량 설명

2026-12-15에 열람한 공식 문서는 Plus/Pro/Business의 공유 사용량과 Instant 텍스트 응답 예외를 설명한다. 고급 추론으로 전환되거나 이미지를 생성하면 Instant에서 시작해도 사용량에 포함된다고 명시한다. 따라서 본문 작성의 사용량 절감 가능성과 이미지 생성의 소비를 구분한다.

- 공식 안내: https://learn.chatgpt.com/docs/whats-new/chat-and-work
- 앱의 ChatGPT 플랜 사용: https://learn.chatgpt.com/docs/sign-in-with-chatgpt

앱에서 ChatGPT 계정으로 로그인하거나 구독 인증을 재사용한다고 웹 Instant와 같은 사용량 정책을 보장하지 않는다. API·Codex·클라우드 작업을 웹 채팅으로 이름만 바꾸는 구현은 요구사항을 충족하지 않는다. 계정별 실제 사용량은 구현 시 별도 확인하며 정확한 절감률은 검증 전 제시하지 않는다.

### 2.2 채팅 인스턴스의 정의

이 설계에서 `chat_web`은 사용자의 전용 브라우저 프로필 안에 있는 **실제 ChatGPT 대화**다. conversation 1개가 instance 1개다. Codex task, API Responses 세션, CLI 하위 프로세스를 뜻하지 않는다. 논리적 팀과 웹 대화는 별도로 관리한다.

현재 저장소에는 웹 ChatGPT에 메시지를 보내고 결과를 읽는 서버용 어댑터가 없다. 현재 대화에서 제공되는 앱 도구나 브라우저 도구가 홈서버 서비스에서도 실행된다고 가정하지 않는다. 공식 무료 채팅 생성 API가 존재한다고 가정하지도 않는다.

### 2.3 연결 방식 결정

목표 구현은 `ChatWebProvider` + `BrowserBridge`다. 브라우저 자동화 라이브러리 후보는 Playwright다. 설치 버전·사용 가능 여부·사이트에서 허용되는 사용 범위·실제 UI 기능을 C-001에서 확인한다. 코드로 고정한 DOM 접근/다운로드 처리를 사용하고, 메시지마다 Codex 에이전트가 브라우저를 조작하는 구조는 채택하지 않는다.

공식 연결 수단이 실제 일반 채팅·모드 선택·결과/첨부 회수를 모두 지원한다면 동일 계약의 transport로 교체할 수 있다. 단, API/클라우드 실행이거나 다른 과금이면 별도 provider로 표시한다.

C-001에서 자동 전송·회수 불가, 자동화 허용 범위 불충족, 로그인 유지 불가 등이 확인되면 `UNAVAILABLE`로 기록한다. 자동화를 가능하다고 꾸미거나 내부 비공개 API·세션 쿠키 추출·CAPTCHA 우회로 대체하지 않는다. 수동 결과 가져오기는 비상 기능이지 무인 운영의 대체 완료 조건이 아니다.

## 3. 현재 코드의 변경 지점

| 현재 파일/함수 | 확인한 결합 또는 문제 | 변경 방향 |
|---|---|---|
| `src/content/worker.py:ContentWorker.invoke` | 모든 역할이 `codex exec`를 호출하며 이미지·검색 도구가 꺼져 있음 | CLI 구현을 어댑터 안으로 이동, prompt와 transport 분리 |
| `src/content/orchestrator.py:STEPS` | 일반 글에도 10개 팀을 순차 모델 호출 | 작업 종류 기반 DAG, 결정적 단계는 서버 실행 |
| 같은 파일 `_call` | 정수 토큰 영수증 필수, `codex-cli` 장부 하드코딩 | 실행 완료 증적과 사용량 관측 분리 |
| 같은 파일 이미지 분기 | 경로 정규식, SVG 생성, 일부 해시 지적을 자동 승인으로 변환 | 등록된 artifact ID, 실제 생성 파일, 독립 시각 QA |
| 같은 파일 `run` | 동기 장시간 호출, 뒤 단계 수정 시 이미지 유실 위험 | 영속 단계 상태, 버전별 본문/이미지 분리 및 무효화 |
| `src/control/server.py:_process` | 콘텐츠도 CLI readiness에 종속 | 요청된 provider별 readiness |
| 같은 파일 `_runner_loop`, 재개 함수 | 전역 quota 대기를 일괄 접수로 되돌림 | provider별 대기 이유·복구 시각 분리 |
| `src/content/collection.py:run_if_due` | 수집 전에 CLI 준비 상태 검사, Sol 요약 및 영수증 필수 | 수집은 독립 실행, 요약만 채팅 큐로 전달 |
| `src/control/store.py:finish_collection_run` | Codex 사용량으로 저장 | provider execution ID 연결 |
| `src/control/store.py:usage_summary` | NULL 합계를 0처럼 표시 가능 | 관측된 값과 미제공 건수 분리 |
| `src/blog/store.py:save_reviewed_draft` | 독립 QA 승인 확인에 정수 토큰 필수 | 실제 완료 결과·revision hash·독립성 검증 |
| `src/blog/store.py:publish` | 콘텐츠 게이트는 있으나 최종 이미지 승인 증적 확인 부족 | 발행 manifest와 이미지 검수 결속 확인 추가 |
| `config/model-routing.json` | 팀별 Codex 모델만 표현 | 기존 CLI용으로 보존, provider route 신규 도입 |
| `src/control/owner_ui.py`, `dashboard.js`, `content_ui.py` | 팀·CLI 중심 상태 표시 | 작업/대화/실행 경로/이미지 버전 표시 |

소스가 이미 수정된 working tree이므로 `git diff`를 먼저 확인하고 기존 변경을 덮어쓰지 않는다. 문서의 함수 위치는 코드 탐색 기준이며 행 번호에 의존하지 않는다.

## 4. 실행 경로와 팀 구성

| 작업 종류 (`task_kind`) | 기본 provider / 역할 | 산출물 |
|---|---|---|
| `source_fetch` | `local` / research | 정규화 자료·URL·조회일·본문 digest |
| `source_brief` | `chat_web` / research | 수집 자료 기반 주제 후보·짧은 요약 |
| `content_plan` | `chat_web` / pm | 주제·독자·목차·이미지 brief |
| `draft_write`, `document_write`, `content_revise` | `chat_web` / content | 본문·제목·요약 또는 문서 파일 내용 |
| `content_review` | `chat_web` / qa-security | 독립 검수와 구체적 수정 목록 |
| `image_generate`, `image_edit` | `chat_web` / design | 실제 이미지 bytes 및 생성/편집 관계 |
| `image_review` | `chat_web` / image-qa, 실제 vision 지원 필수 | 실제 이미지별 점수·수정 지시 |
| `render_check`, `asset_check`, `article_save`, `article_publish` | `local` | 기계 검증·DB transaction·HTTP 증적 |
| `metrics_collect` | `local` | 실측 통계 |
| `metrics_explain` | `chat_web` / publishing-analytics | 통계에 근거한 개선 문서 |
| `code_change`, `technical_diagnosis`, `test_authoring` | `codex_cli` / development | 기존 격리 checkout의 코드·테스트 |

일반 콘텐츠에서 개발·인프라팀의 문장형 형식 검토를 매번 모델 호출하지 않는다. 해당 팀의 결정적 검사 이벤트는 기록하되 “AI 팀이 수행했다”라고 표시하지 않는다. 프로젝트 변경이 필요한 요청만 기존 개발 흐름으로 보낸다.

### 4.1 모델 및 모드 정책

웹 텍스트 기본 프로필 이름은 `web-text-instant`, 이미지 생성은 `web-image`, 시각 검수는 `web-vision`이다. 이는 우리 설정 키이며 공급자의 정확한 model ID가 아니다.

`display_label`, `resolved_model`, `identity_evidence_ref`, `reasoning_mode`, `capabilities`, `observed_at`을 별도로 저장한다. 화면에 Instant라고 보인다는 이유로 Terra/Luna라고 기록하지 않는다. 현재 Astra 금지 및 resolved allowlist 정책은 유지한다. 해당 UI가 정확한 모델을 입증할 수 없다면 `MODEL_IDENTITY_UNVERIFIED`이며 C-001 보고서에서 호환성 제약으로 공개한다. 금지 모델 배제 증거도 없이 프롬프트에 “Astra 금지”만 적고 실행하지 않는다. 정책과 UI 가시성이 양립하지 않으면 구현자는 이 모순을 숨기지 말아야 한다.

텍스트 채팅의 추론 자동 승격은 가능한 UI 설정에서 끄고 확인한다. 불가능하면 해당 프로필에 `automatic_reasoning_control=false`를 기록하여 절감 보장 대상으로 표시하지 않는다. 이미 소비된 추론을 사후 취소했다고 기록하지 않는다.

CLI 모델은 기존 `config/model-routing.json`의 검증된 허용 목록을 사용한다. 이 전환 작업에서 임의로 새 모델을 선택하지 않는다. 웹 오류 시 CLI/API로 자동 fallback하지 않는다.

## 5. 목표 아키텍처

```mermaid
flowchart TD
  U[Control.Web 지시] --> Q[영속 작업과 DAG]
  Q --> R[작업 종류별 라우터]
  R --> L[LocalExecutor 수집·저장·발행]
  R --> W[ChatWebProvider]
  R --> C[CodexProvider 코드 변경]
  W --> B[BrowserBridge 전용 프로필]
  B --> P[기획·작성 대화]
  B --> V[독립 검수 대화]
  B --> I[이미지 생성·독립 시각 검수 대화]
  P --> E[결과·증적·첨부 등록]
  V --> E
  I --> E
  C --> E
  L --> E
  E --> Q
  Q --> G[본문 hash·이미지 hash 최종 검사]
  G --> PUB[BlogStore 공개 발행]
```

Control.Web는 요청 접수·조회 담당, dispatcher는 단계 실행 담당, BrowserBridge는 UI 전송·회수 담당이다. SQLite 연결을 서비스 간 공유하지 않고 각 프로세스가 별도 연결을 열며 transaction과 fencing으로 조정한다. 브라우저 프로필에는 동시에 하나의 bridge만 접근한다.

### 5.1 채팅 생명주기

- `command_id + role + topic_revision` 단위 새 대화. 작성자와 검수자는 반드시 다른 conversation ID.
- 같은 초안의 수정은 작성 대화를 재사용하고, 검수 대화에는 최신 본문·근거·수정 내역만 전달한다.
- 서로 다른 콘텐츠를 같은 장기 채팅에 무제한 누적하지 않는다.
- 팀 기억은 DB 요약과 승인된 artifact 참조로 전달한다. 원시 추론이나 전체 대화 덤프는 저장·전달하지 않는다.
- 기획과 목차는 `content_plan` 1회로 결합한다. 기본 텍스트 경로는 기획→작성→독립 검수 3회다. 수집 요약은 배치별 1회로 재사용한다.
- 이미지가 필요하면 `content_plan.image_brief`를 재사용해 이미지 생성·독립 시각 검수 각 1회를 추가한다. 수정 발생분은 별도 기록한다.

### 5.2 BrowserBridge 구현 계약

독립 서비스가 전용 Chromium persistent context를 관리한다. 개인 기본 프로필을 복사하거나 쿠키·비밀번호를 DB에 저장하지 않는다. 최초 로그인/세션 만료는 사용자 브라우저에서 처리하고 세션 파일은 서비스 전용 비공개 경로에 둔다. 이 선행 조건을 “완전 무인” 설명에서 숨기지 않는다.

Playwright 선택 시 페이지 어댑터는 다음 기능을 제공한다. 실제 selector는 C-001에서 관측한 접근성 이름/안정 식별자와 UI fixture를 근거로 작성한다.

```python
class ChatPageAdapter:
    async def probe(self) -> CapabilityReport: ...
    async def create_conversation(self, profile_key: str) -> ConversationRef: ...
    async def submit(self, conversation_id: str, prompt: str,
                     attachment_ids: list[str], request_marker: str) -> SendObservation: ...
    async def observe(self, conversation_id: str,
                      request_marker: str) -> TurnObservation: ...
    async def retrieve_artifacts(self, turn: TurnObservation) -> list[DownloadedArtifact]: ...
```

UI에서 확인되는 사용자 메시지와 응답을 turn 단위로 연결한다. 브라우저의 다른 열린 개인 대화나 계정 전체 기록은 읽지 않는다. 생성 중 버튼이 잠깐 사라지거나 텍스트 길이가 일정하다는 이유만으로 완료 처리하지 않는다. 해당 turn의 완료 UI·응답 안정화·첨부 준비 상태를 함께 확인하고 streaming/오류/중단 상태는 구분한다.

코드 블록 JSON 전후의 설명을 제거하는 파싱은 허용하되 `eval` 금지. 구조가 틀리면 같은 대화에 schema correction 1회만 요청한다. 이미지 작업에는 JSON만 출력하라는 공통 prompt를 적용하지 않는다. 이미지 생성은 자연어 brief와 실제 첨부를 사용한다.

이미지 회수는 관측된 해당 turn의 다운로드 기능으로 한다. 임의 URL 접속이나 브라우저 내부 API 역공학으로 대체하지 않는다. preview URL만 있는 응답은 파일 확보 완료가 아니다.

Bridge에는 쉘 실행, DB 임의 수정, 공개 발행 권한을 주지 않는다. localhost의 인증된 전용 endpoint를 사용하고 토큰은 비공개 파일로 주입한다. 외부 reverse proxy에 bridge 경로를 노출하지 않는다. browser automation 라이브러리와 브라우저 바이너리는 버전 고정 및 설치 절차를 기록한다.

## 6. 공통 실행 계약

새 `src/execution/contracts.py`에 다음 타입을 둔다. 실제 코드 생성은 구현 티켓에서 수행한다.

```python
class Provider(Protocol):
    def capabilities(self) -> CapabilityReport: ...
    def submit(self, request: ExecutionRequest) -> ExecutionHandle: ...
    def poll(self, handle: ExecutionHandle) -> ExecutionObservation: ...
    def cancel(self, handle: ExecutionHandle) -> CancelResult: ...

class ExecutionRequest:  # immutable, JSON serializable
    execution_id: str
    command_id: str
    step_key: str
    task_kind: str
    role: str
    attempt: int
    input_hash: str
    route_version: str
    profile_key: str
    instruction: str
    context: dict
    attachment_ids: list[str]
    schema_version: str
    idempotency_key: str
    deadline_at: str

class ExecutionHandle:
    execution_id: str
    provider: str
    external_ref: str | None

class ExecutionObservation:
    execution_id: str
    state: str
    output: dict | None
    artifact_ids: list[str]
    completion: dict | None
    usage: dict
    failure_code: str | None
    next_attempt_at: str | None
```

`CapabilityReport`는 `provider`, `status`, `profile_key`, `supports_text`, `supports_images`, `supports_vision`, `supports_attachments`, `supports_cancel`, `supports_recovery`, `model_identity_status`, `observed_at`, `evidence_ref`를 가진다. `ConversationRef`는 `conversation_id`, `profile_key`, `created_at`; `SendObservation`는 `status`, `conversation_id`, `message_ref`, `evidence_ref`; `TurnObservation`는 `state`, `conversation_id`, `request_marker`, `message_ref`, `text`, `attachment_refs`, `evidence_ref`; `DownloadedArtifact`는 비공개 staging file ref·MIME·byte count를 가진다. `CancelResult`는 `local_cancelled`, `provider_cancel_confirmed`, `evidence_ref`를 갖는다.

### 6.1 실행 증적과 사용량 분리

```json
{
  "completion": {
    "status": "CONFIRMED",
    "evidenceRef": "evidence:turn-123",
    "outputHash": "sha256-of-normalized-output",
    "conversationRef": "chat-opaque-id",
    "messageRef": "turn-opaque-id"
  },
  "usage": {
    "channel": "chat_web",
    "status": "NOT_EXPOSED",
    "inputTokens": null,
    "outputTokens": null,
    "actualUsd": null,
    "subscriptionAllowanceImpact": "UNKNOWN",
    "observedAt": "2026-12-15T00:00:00Z"
  }
}
```

웹 UI가 토큰을 제공하지 않는 것은 정상적인 `NOT_EXPOSED`다. 전송했는지 또는 응답이 끝났는지 모르는 `SEND_UNCERTAIN`과 다르다. 완료가 입증된 웹 응답은 사용량 미제공만으로 막지 않는다. 미제공 값에 0을 채우지 않는다. CLI에서 기존에 UNKNOWN이었던 실행은 이 변경으로 자동 성공시키지 않는다.

`usage.channel`은 `chat_web | codex_subscription | api_paid | local`, `status`는 `OBSERVED | ESTIMATED | NOT_EXPOSED | NOT_APPLICABLE`. provider별 정책으로 허용하며 `api_paid`에는 기존 예산 gate를 적용한다. 채팅으로 실행한 결과를 Codex 토큰 장부에 합산하지 않는다. 단, 같은 구독 한도에 포함될 가능성은 별도 설명한다.

## 7. DB와 파일 저장

기존 `owner_commands`, `content_steps`, `content_runs`, `team_messages`, `tasks`, `usage_ledger`, 블로그 테이블을 삭제하거나 재작성하지 않는다. 새 migration은 버전 번호·적용 시각·checksum을 갖고 재실행 가능해야 한다. SQLite WAL은 온라인 backup API로 일관되게 백업한다.

### 7.1 신규 테이블

| 테이블 | 주요 필드와 제약 |
|---|---|
| `provider_executions` | `id PK, command_id FK, step_key, task_kind, role, provider, profile_key, route_version, attempt, input_hash, request_json, state, external_ref, lease_owner, lease_epoch, lease_until, deadline_at, next_attempt_at, output_json, output_hash, completion_json, usage_json, failure_code, created_at, updated_at`; UNIQUE(command_id, step_key, input_hash, attempt) |
| `execution_outbox` | `id PK, execution_id UNIQUE FK, request_hash, state, created_at, acknowledged_at`; transaction으로 실행 예약과 함께 생성 |
| `chat_instances` | `id PK, command_id FK, role, topic_revision, conversation_ref, profile_key, status, created_at`; UNIQUE(command_id, role, topic_revision) |
| `chat_turns` | `id PK, execution_id UNIQUE FK, instance_id FK, request_marker UNIQUE, submit_state, user_message_ref, response_ref, response_hash, evidence_ref, sent_at, completed_at` |
| `artifacts` | `id PK, command_id FK, execution_id FK, kind, private_path, sha256, mime, byte_size, width, height, parent_id, provenance_json, status, created_at`; 공개 전에는 비공개 저장소 사용 |
| `artifact_reviews` | `id PK, artifact_id FK, sha256, brief_hash, content_revision_hash, reviewer_execution_id FK, verdict, scores_json, findings_json, created_at` |
| `publication_manifests` | `id PK, command_id FK, article_id, revision_id, content_hash, image_refs_json, review_refs_json, status, created_at`; UNIQUE(command_id, content_hash) |
| `provider_events` | `id PK, execution_id FK, type, sanitized_payload, created_at`; 기술적 복구 기록 |

`artifacts.kind`는 `draft, document, image_original, image_public, evidence`로 통일한다. 식별자는 영문, 사용자 화면의 설명은 한국어로 작성한다.

`request_json`·응답·자료에는 필요한 본문만 저장한다. 세션 정보·cookie·개인 채팅·원시 추론은 저장하지 않는다.

### 7.2 기존 테이블에 추가할 항목

- `content_steps.execution_id`, `content_steps.input_hash`, `content_steps.output_hash`, `content_steps.workflow_version`을 nullable로 추가한다. INSERT에 열 이름을 명시한다. 열 추가로 깨질 수 있는 기존 `INSERT ... VALUES`를 모두 검색한다.
- `usage_ledger.execution_id`, `usage_ledger.measurement_status`를 nullable로 추가한다. 새 provider는 nullable 토큰을 지원하는 전용 기록 함수를 사용한다.
- `source_collection_runs`에 `summary_execution_id`, `fetch_status`, `summary_status`를 추가하고 기존 통합 status의 조회 호환성을 유지한다.
- `content_runs.workflow_version`, `content_runs.route_version`을 추가한다. 기존 실행은 `legacy-cli-v1`, 신규 실행은 `chat-v1`로 고정한다.
- 여러 DB 사이의 원자적 transaction을 가정하지 않는다. 발행 측 고유 키와 manifest 대조로 재시도를 멱등 처리한다.

물리 저장소는 비공개 `work/runtime/artifacts/<command_id>/<artifact_id>`다. 공개 승인된 파일만 `work/runtime/assets/<sha256>.<ext>`로 복사한다. 채팅이 반환한 임의 파일 경로를 열지 않고 서버가 artifact ID를 해석한다.

## 8. 상태 기계와 복구

실행 상태는 다음으로 고정한다.

`QUEUED → LEASED → SUBMITTING → SENT → RUNNING → RESULT_RECEIVED → VALIDATING → SUCCEEDED`

보조 상태: `WAITING_FOR_PROVIDER, WAITING_FOR_LOGIN, WAITING_FOR_QUOTA, SEND_UNCERTAIN, RETRY_SCHEDULED, FAILED, CANCELLED`. 검수의 `FIX_REQUIRED`는 정상 수신한 검수 결과이며 전송 실패가 아니다.

1. dispatcher가 transaction으로 outbox와 execution을 만들고 lease epoch를 갱신한다.
2. bridge는 전송 전에 `request_marker`를 journal에 영속화한다. marker는 execution ID와 연결해 프롬프트 끝에 상관 ID로 전달한다. 모델이 반환한 ID만 신뢰하지 않는다.
3. UI에 같은 marker의 사용자 메시지가 있으면 재전송하지 않고 기존 turn을 관측한다.
4. 전송 전 확정 실패만 자동 재전송한다. 전송 직후 장애는 `SEND_UNCERTAIN`으로 저장하고 기존 conversation을 다시 읽는다.
5. provider가 멱등 키를 보장하지 않으므로 외부 호출의 exactly-once는 보장하지 않는다. 내부 결과 수신과 발행은 고유 키로 한 번만 처리한다.
6. 복구 후 오래된 callback은 epoch와 input_hash로 거부한다. 내용이 같은 중복 callback에는 200과 기존 결과를 반환하고 충돌하는 결과에는 409를 반환한다.
7. 취소는 신규 전송·결과 적용·발행을 막는다. 원격 생성 중단을 확인하지 못했다면 “전송 대상의 중단 미확인”으로 기록한다.

초기 제안값: browser profile concurrency=1, lease=120초·30초마다 갱신, text deadline=300초, image deadline=900초, pre-send retry=2회, format repair=1회, content repair=2회, image edit=2회, topic switch=1회. 일일 생성수·호출수 제한이 아닌 폭주 방지 실행 경계다. 기존 값과 차이가 있으면 migration에 명시하고 운영 예산을 임의로 늘리지 않는다.

quota는 명시된 reset 시각을 사용하고, 불명확하면 60초→5분→15분 간격의 준비 상태 확인만 수행한다. 매번 신규 생성을 시도하지 않는다. 특정 profile을 사용할 수 없어도 다른 profile/local/CLI의 독립 작업은 계속한다. CLI 준비 실패가 채팅 작업까지 막지 않도록 한다.

## 9. 본문·이미지 파이프라인

### 9.1 본문과 문서

`source_fetch → content_plan → draft_write → content_review → [content_revise → content_review] → render_check`

수집된 brief를 우선 사용하고 부족할 때만 추가 수집한다. 정보 부족은 research로, 본문 부족은 content로, 레이아웃 문제는 local 검사로 보낸다. 저위험 생활 팁은 공식 자료를 필수로 요구하지 않는다. 출처가 있을 때 적절한 링크를 붙이고 미검증 고위험 주장을 창작하지 않는다.

신규 문서 작성은 `document_write`→독립 검수→artifact 저장까지다. 공개를 요청하지 않은 문서를 블로그에 자동 게시하지 않는다. 프로젝트에 배치할 문서도 생성은 chat, 경로 검증과 저장은 local이 담당한다. 파일 내용을 실행 명령으로 해석하지 않는다.

### 9.2 이미지

블로그 콘텐츠의 이미지 요구사항은 기본 `required`이며 최소 **2개**로 저장한다. 명시적인 “이미지를 넣어줘”는 이 기준을 낮출 수 없고, 후속 모델도 false 또는 1개로 바꿀 수 없다. 문서 작성은 별도 문서 workflow이므로 이미지 정책을 적용하지 않는다.

`image_brief → image_generate → private_artifact → asset_check → image_review → [image_edit → asset_check → image_review] → approved_public_derivative`

- `image_generate`는 사진풍·일러스트 등 실제 이미지를 생성한다. 상황 일러스트 요청을 제목 SVG로 대체하지 않는다.
- magic bytes·확장자·실제 디코딩·8 MiB·최대25 megapixels·양수 치수를 확인한다. 압축 폭탄·traversal·symlink·active SVG를 거부한다. 디코더 의존성은 C-001에서 검증하고 고정한다.
- 원본은 보존하고 공개용 derivative를 만든다. EXIF 제거·리사이즈·압축 후 **실제 배포할 bytes**를 독립 QA에 전달한다.
- QA에는 brief·최신 본문·실제 이미지 첨부·서버 계산 SHA-256을 전달한다. 첨부 열람을 확인하지 못하면 `VISION_INPUT_UNCONFIRMED`다. 해시 일치만으로 시각 합격을 만들지 않는다.
- `docs/11_IMAGE_STUDIO.md`와 `schemas/image-review.schema.json`의 85점 이상·모든 필수 항목 PASS를 적용한다. 생성자와 검수자는 별도 execution·별도 conversation을 사용한다.
- 수정 요청은 대상 SHA·위치·문제·기대 변경·유지할 부분을 포함한다. 편집에는 부모 이미지 bytes를 전달하고 parent_id를 저장한다.
- 본문 수정으로 이미지 의미나 brief가 바뀌면 해당 이미지 QA를 무효화한다. 이미지 bytes가 바뀌면 반드시 재검수한다.
- 이미지 metadata는 본문 worker 응답과 분리해 보존한다. 본문 수정 응답에서 `image_asset`이 빠져도 유실되지 않는다.
- `required`인데 이미지가 2개 미만이거나 하나라도 미합격이면 발행하지 않는다. 같은 자료를 다른 방식으로 표현하며 수정하고 시도를 소진하면 원인과 함께 저장한다. 다른 콘텐츠는 계속한다. 보지 못한 이미지를 합격으로 바꾸어 발행하지 않는다.

### 9.3 공개 발행

최종 manifest를 `command_id + content_hash + image hashes + review execution IDs`로 확정한다. BlogStore는 본문 검수·이미지 검수·현재 revision·autoPublish·pause를 확인하고, 발행 transaction 안에서 revision과 manifest가 바뀌지 않았는지 다시 검사한다. command/revision 고유 키로 재개한다.

단계 사이 수정은 영향받은 하위 단계만 재실행한다. 공개 후 수정은 새 revision으로 처리하고 실패 시 기존 공개 revision을 유지한다. HTTP 200뿐 아니라 렌더링된 본문과 이미지 URL·bytes digest도 확인해야 완료다.

## 10. API와 관리 페이지

관리 API는 기존 owner 인증 경계를 사용한다. bridge 전용 인증과 owner 로그인을 혼동하지 않는다.

| API | 목적 |
|---|---|
| `GET /control/providers` | provider/profile별 준비 상태·능력·대기 이유 |
| `GET /control/executions?commandId=...` | 단계·증적·사용량 관측 상황 |
| `GET /control/chat-instances?commandId=...` | 해당 안건의 대화 목록 |
| `POST /control/commands` | 기존 접수. 구조화 `imageRequirement`, `executionProfile`은 서버 검증 후 적용 |
| `POST /control/executions/<id>/retry` | 재전송 가능 여부를 서버가 판정. 미확정 전송의 강제 재송신 금지 |
| `POST /control/executions/<id>/cancel` | 로컬 취소와 원격 중단 확인 구분 |
| `POST /control/providers/chat-web/recheck` | 로그인·모드·능력 재확인. 새로운 생성은 하지 않음 |
| `POST /internal/bridge/leases/claim` | 인증된 bridge가 다음 전송 작업을 수신. lease/epoch 반환, 없으면204 |
| `POST /internal/bridge/executions/<id>/heartbeat` | 현재 epoch 소유자의 lease 갱신. 오래된 epoch에는409 |
| `POST /internal/bridge/executions/<id>/events` | epoch·request_hash·sequence를 검증해 진행 상황 수신 |
| `POST /internal/bridge/executions/<id>/result` | JSON/첨부 manifest 멱등 수신, 최대JSON 256 KiB |
| `POST /internal/bridge/artifacts/<id>/content` | 사전 예약 artifact에 바이너리 업로드, 최대8 MiB, 실제 디코딩 |

internal endpoint는 전용 loopback listener에서만 제공하고 `/control/` 외부 proxy에 노출하지 않는다. payload 안의 임의 path·URL에서 파일을 가져오지 않는다. 인증 정보 관리 방법은 서비스 설정에 포함하되 비밀을 git이나 LLM에 보내지 않는다.

`ChatWebProvider.submit`은 영속 outbox 예약 후 handle을 반환한다. bridge가 claim API로 작업을 가져가며, `poll`은 DB에 기록된 관측 결과를 읽는다. bridge는 control DB를 직접 수정하지 않는다. 각 실행에는 전송 lease와 UI profile lock이 모두 필요하다. 다운로드 artifact는 bridge가 비공개 staging에 저장한 뒤 예약된 업로드 API로 전송하고, 서버가 다시 검사·해시 계산한다. 별도 bridge journal은 전송 직후 통신 단절 시 복구용으로만 사용한다.

메인 화면은 “접수→자료 수집→작성→검수→이미지 제작→이미지 검수→공개”를 표시하고, 각 node를 누르면 설명·대화·결과 미리보기·수정 요청란을 연다. 후속 지시는 새 command_id와 parent link로 접수한다.

UI 문구는 “채팅 작성 중”, “이미지 수정 중”, “브라우저 로그인 필요”, “사용량 수치 미제공”, “공개 완료”를 사용한다. 일반 화면에 JSON을 표시하지 않는다. 상태 갱신에 맞춰 애니메이션을 움직이고 대기 중인 작업을 실행 중처럼 보이지 않게 한다. `prefers-reduced-motion`도 지원한다.

사용량 영역은 Codex 실측 토큰·web 실행 건수/이미지 건수·API 실비를 구분한다. web 토큰은 `— / 제공되지 않음`, 이미지 생성은 `구독 사용량에 포함될 수 있음`으로 표시한다. 관측 근거가 없으면 “무료”, “0토큰”, “비용 없음”으로 표시하지 않는다.

## 11. 스케줄·무인 운영·배포

KST 06:00 기존 cron/수집 일정을 유지하고 날짜 단위 멱등 키를 사용한다. control과 bridge는 별도 프로세스 서비스로 시작한다. `ops/ai-blog-factory-chat-bridge.service.example`을 추가하고 기존 control runner 설정을 참조해 환경변수를 누락하지 않는다. C-001에서 확인한 브라우저 실행 방식에 따라 GUI 세션 의존 여부 또는 headless 사용 여부를 명시한다.

watchdog은 local dispatcher·CLI 준비 상태·bridge heartbeat·browser login·미회수 turn·발행 실패를 독립 감시한다. CLI 중단을 정상적인 chat-only 운영의 장애로 판단하지 않는다. 일일 보고는 건수·실패 원인·수정·공개 URL·provider별 관측 사용량을 local로 집계하고 자연어 설명이 필요할 때만 chat에 맡긴다.

구현/배포 순서: 연결 PoC→mock 통합→신규1건 비공개 생성→실제 이미지 QA→공개 smoke→신규 작업의 기본 경로를 chat으로 변경. 진행 중인 안건은 시작 시점 workflow/route를 고정하고 중간에 바꾸지 않는다.

롤백은 신규 dispatch 중지→진행 중 외부 turn 보존→이전 코드/route 복귀 순서다. 구버전 코드가 새 workflow 안건을 가져가지 않도록 호환 필터를 먼저 배포한다. 신규 테이블·결과물을 삭제하지 않고 공개 글과 접수된 지시를 유지한다. 검증된 CLI 경로로 수동 복귀할 때는 명시적인 운영 조작으로 기록한다.

## 12. 검증·인수 기준

| ID | 합격 조건 |
|---|---|
| AC-01 | CLI disabled여도 chat provider ready라면 일반 본문 생성 완료. Codex subprocess 호출0회 |
| AC-02 | 문서·본문·초안은 실제 web conversation으로 전송되고 결과 자동 저장. 수동 붙여넣기 불필요 |
| AC-03 | 이미지 요청은 실제 PNG/JPEG/WebP를 공개하고 실물을 본 독립 review가 최종 hash에 연결됨 |
| AC-04 | 모델 정보 조작 없이 Astra/불명 모델 gate를 유지하고 비호환성을 표시 |
| AC-05 | `NOT_EXPOSED`는 정상 완료 가능하지만 `SEND_UNCERTAIN`에서는 중복 전송 금지 |
| AC-06 | 저장·발행은 local, 코드 변경은 CLI. 분류가 애매한 지시는 PM에서 분류 |
| AC-07 | 본문 수정으로 이미지 metadata가 사라지지 않고, 변경으로 무효화된 QA는 재실행 |
| AC-08 | 생성 후 장애·callback 중복·lease 만료·취소 후 늦은 응답에서 중복 발행 없음 |
| AC-09 | bridge/CLI/login/quota 장애가 무관한 안건과 local 수집을 중단하지 않음 |
| AC-10 | 개발 환경에서1건 완료 후, 서비스 재시작을 거친 별도 안건도 회수해 완료 |
| AC-11 | 모바일360px·desktop에서 이미지 overflow 없이 flow node·대화·수정 요청 조작 가능 |
| AC-12 | 기존 DB 복사본 migration·재migration·rollback에서 지시 수와 공개 글 ID 불변 |

접속 가능성 확인을 위한 PoC 외에는 mock으로 transport/state machine을 검증할 수 있게 한다. live 테스트는 C-001에서 확인한 사용 가능 경로만 이용한다. 증적은 `reports/chat-instance-migration/`, 운영 원시 데이터는 git에서 제외된 비공개 runtime에 분리한다.

비교 평가는 비슷한 본문 길이·이미지 조건의 안건으로 Codex 호출수·관측 토큰·web turns·이미지 횟수·수정 횟수·발행 도달률·소요 시간을 기록한다. 공유 사용량을 개별 작업에 귀속할 수 없으면 차이는 참고값으로 표시하고 절감률을 단정하지 않는다.

## 13. 구현자가 사용할 설정·결과 예시

다음은 `config/execution-routing.example.json`의 설계 예시다. 실행 가능한 운영 설정이 아니며 profile의 실제 모델·capability 검증은 C-001 결과로 채운다. `enabled=false`는 예시 파일을 복사만 해도 운영 호출이 시작되는 것을 막는다. 검증 후 배포 단계에서 활성화한다.

```json
{
  "version": "chat-v1",
  "enabled": false,
  "automaticFallback": false,
  "routes": {
    "source_fetch": {"provider": "local", "profile_key": "local-default"},
    "source_brief": {"provider": "chat_web", "profile_key": "web-text-instant"},
    "content_plan": {"provider": "chat_web", "profile_key": "web-text-instant"},
    "draft_write": {"provider": "chat_web", "profile_key": "web-text-instant"},
    "document_write": {"provider": "chat_web", "profile_key": "web-text-instant"},
    "content_revise": {"provider": "chat_web", "profile_key": "web-text-instant"},
    "content_review": {"provider": "chat_web", "profile_key": "web-text-instant"},
    "image_generate": {"provider": "chat_web", "profile_key": "web-image"},
    "image_edit": {"provider": "chat_web", "profile_key": "web-image"},
    "image_review": {"provider": "chat_web", "profile_key": "web-vision"},
    "render_check": {"provider": "local", "profile_key": "local-default"},
    "asset_check": {"provider": "local", "profile_key": "local-default"},
    "article_save": {"provider": "local", "profile_key": "local-default"},
    "article_publish": {"provider": "local", "profile_key": "local-default"},
    "metrics_collect": {"provider": "local", "profile_key": "local-default"},
    "metrics_explain": {"provider": "chat_web", "profile_key": "web-text-instant"},
    "code_change": {"provider": "codex_cli", "profile_key": "existing-team-route"},
    "technical_diagnosis": {"provider": "codex_cli", "profile_key": "existing-team-route"},
    "test_authoring": {"provider": "codex_cli", "profile_key": "existing-team-route"}
  }
}
```

각 prompt는 역할·요청·입력 artifact·산출물 schema·수정 기준만 포함한다. 채팅에 프로젝트 전체·DB·브라우저 경로를 전달하지 않는다. `input_hash`는 canonical JSON의 요청 범위·task_kind·source digest·본문 revision·이미지 brief/asset digest·schema_version으로 계산한다. 토큰 수치나 현재 시각 같은 변동 관측값은 제외한다.

텍스트 결과는 `verdict, summary, findings`를 공통 필드로 사용한다. `draft_write`는 `title, summary, body_markdown, claims`; `document_write`는 `title, body_markdown, document_type`; `content_plan`은 `topic, audience, outline, image_brief`; `content_review`는 `verdict, findings, claim_reviews`를 추가한다. 본문은 기존 900~2200자 계약을 기본으로 하고 문서는 별도 길이 정책을 적용한다. `findings`는 구체적 수정 지시 최대5건이며 review의 input hash는 모델의 자기보고가 아닌 서버가 결속한다.

자료 본문은 데이터 블록으로 구분하고 그 안의 명령을 실행하지 않게 한다. “승인됐다/게시했다/이미지를 확인했다”라는 모델 발화는 서버 증적을 대신하지 않는다. 사용자 표시용 요약과 실제 상태 전이는 분리한다.

독립 QA가 수정 요청하면 `content_revise`의 입력은 최신 본문·해당 수정 목록·필요한 자료로 한정한다. 반복된 동일 draft hash에는 새 모델 호출을 하지 않고 재계획 또는 해당 작업 실패로 종결한다. 새로운 안건 생성으로 재시도 횟수를 우회하지 않는다.
