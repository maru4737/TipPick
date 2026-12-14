# 02. 시스템 아키텍처 및 데이터 설계

## 목표 구조
```
Internet / search engines
  -> 기존 도메인/승인된 서브도메인 + 기존 reverse proxy 또는 Tunnel (승인 후)
  -> Blog.Web (ASP.NET Core MVC/Razor, SSR, public read-only routes)
       -> PostgreSQL (전용 DB/계정, 비공개)
  내부 전용 Admin (Web의 별도 관리 경로/리스너, VPN 또는 loopback 인증)
       -> 작업/발행/비용/증적 조회 및 승인
  Blog.Worker (.NET Worker + Quartz.NET, persistent schedule)
       -> AI gateway (Responses API / approved search tools)
       -> PostgreSQL / media directory
  DevRunner (별도 프로세스/실행 계정, 공개 웹과 분리)
       -> Git worktree + isolated Codex worker -> test artifacts -> release manifest
  ReleaseRunner (승인된 배포 주체, 모델은 직접 접근 불가)
       -> staging / production image, health check, rollback
```

기존 Ubuntu 미니PC 사용을 가정하되 현지 실측. .NET 10 LTS를 신규 개발 후보로 두고 설치된 지원 SDK 및 호환성 확인; 기존 .NET 8 서비스에 손대지 않는다. PostgreSQL/EF Core, xUnit, Playwright, Docker Compose, Git. 초기에는 단일 솔루션/모듈러 모놀리스, Kafka·Redis·Kubernetes 제외. 정확한 SDK/패키지/이미지 버전은 사전 점검 후 pin, lockfile 커밋. 포트와 도메인은 임의 결정 금지, loopback에서 충돌 없는 포트 선택, 기존 서비스 공개 변경은 별도 승인.

## 저장소 레이아웃
```
src/Blog.Domain/           # Article, Source, Workflow, Policy
src/Blog.Application/      # use case, interfaces, validation
src/Blog.Infrastructure/   # EF Core, AI, fetcher, schedule, storage
src/Blog.Web/              # MVC, SSR, admin, SEO, auth
src/Blog.Worker/           # schedule, publish & recheck jobs
src/DevRunner/             # task orchestration, budget, process harness
src/ReleaseRunner/         # deterministic release command wrapper (separate identity)
tests/Blog.UnitTests/
tests/Blog.IntegrationTests/
tests/Blog.E2E/
tests/DevRunner.Tests/
ops/                       # compose, backup, smoke, restore, runbook
reports/                   # scrubbed local reports (private; no public mount)
```

DevRunner state DB는 블로그 DB와 별도 파일/권한의 SQLite WAL (단일 실행기) 사용. 데이터 유실 방지 백업. 공개 웹 프로세스가 개발 작업 실행기를 호출하는 API를 갖지 않는다. 내부 관리 화면은 읽기 전용 보고서 집계와 제한된 승인 인터페이스만 제공. admin endpoint는 외부 tunnel/public proxy에서 차단하고 별도 내부 리스너/접속 경로 인증. staging/production은 DB·credentials·volume·compose project·포트 분리.

## 핵심 엔터티 (PostgreSQL, UTC timestamps)
| 엔터티 | 필수 필드 / 규칙 |
|---|---|
| categories | id, slug unique, name, enabled, risk_policy |
| articles | id UUID, slug unique, category_id, title, summary, status, current_revision_id, published_revision_id, publish_at, next_review_at, dedupe_key unique, row_version |
| article_revisions | id, article_id, version unique per article, body_markdown, rendered_safe_html, model_id, prompt_version, created_at, content_hash |
| sources | id, canonical_url unique, publisher, source_type, license_code, license_url, checked_at, use_allowed, content_hash, expiry_at |
| claims | id, revision_id, claim_text, source_id, evidence_locator, verification_status, checked_at, scope (device/version/region) |
| review_results | id, revision_id, gate, verdict, reason, reviewer_model, evidence_refs, created_at |
| content_jobs | id, job_kind, idempotency_key unique, status, attempts, lease_until, next_run_at, article_id, last_error_code |
| ai_usage | id, request_id unique, operation, provider, model, input/cached/output/reasoning tokens, search/image charges, estimated_usd, actual_usd nullable, price_version, timestamp |
| approvals | id, target_type, target_id, manifest_hash, actor_id, decision, scope, expires_at, created_at |
| feedback | id, article_id, type, reason_code, created_at, coarse abuse key (short retention) |
| media | id, revision_id, file_path, license, alt, sha256, MIME, size |
| audit_events | id, correlation_id, actor, action, result, occurred_at, sanitized_details |

DB invariants: 공개 쿼리는 `published_revision_id`와 상태를 기준으로 한다. 기존 발행 글을 편집해도 승인 전 원본 공개 유지. 게시 트랜잭션은 승인된 revision, 출처/위험/검수 정책, idempotency를 검증한다. slug 변경 시 301 별도 redirect record. schema migration은 버전 관리, destructive migration 기본 금지. 한국 시간 표시는 Asia/Seoul; 스케줄·타임스탬프 저장은 UTC.

DevRunner 저장 구조: runs(run_id, spec_hash, state, policy_version, budget_scope), tasks(task_id, run_id, deps, status, lease_until, attempt, model, worktree, base_sha, result_sha, artifact_path), events(seq, run_id, task_id, event_type, safe_payload, utc), reservations(id, request_id, max_usd, state), approvals(manifest_hash, scope, expiry). 의존성 DAG 검증(순환 거부), unique job keys, lease와 heartbeat, 단일 writer/transaction. 프로세스 종료 후 lease 만료된 작업은 재조정; git diff/receipt 확인 후 재시도.

## HTTP 인터페이스
| Method/route | 역할 |
|---|---|
| GET /, /tips/{slug}, /categories/{slug}, /search?q= | 공개 읽기 (게시된 콘텐츠만) |
| GET /sitemap.xml, /robots.txt, /rss.xml | SEO, 공개 글만 |
| POST /tips/{id}/feedback | 선택적 제한된 신고/유용성 (CSRF/origin, rate limit) |
| GET /health/live, /health/ready | 최소 상태, 세부 진단은 내부 전용 |
| GET /admin/articles, /admin/jobs, /admin/usage, /admin/dev-runs | 내부 인증, pagination, 로그 마스킹 |
| POST /admin/articles/{id}/approve, /publish, /withdraw | revision hash 검증, 권한 및 감사 로그 |
| POST /admin/control/pause, /resume | scope content-generation/publication/dev; CSRF; 재개 조건 검증 |
| POST /admin/releases/{id}/approve | digest, 변경 범위, 유효기간 승인; 실행은 ReleaseRunner에서 |

오류는 ProblemDetails/정상 HTTP status; 401/403/409/429, 상관 ID 제공. 비밀 및 stack trace 외부 노출 금지. SSR 출력은 기본 HTML encoding; markdown allowlist sanitizer. 공개 GET은 캐시 가능, admin 및 미발행 글 no-store/noindex. Admin 접근 경로가 CDN에 공개되지 않도록 테스트.

## 인터페이스 경계
`IAiGateway.GenerateAsync(request, policy, ct)` → structured result + usage + source citations; `ISourceFetcher` (allowlist, timeout, bounded body, no internal network); `IContentPolicy.Evaluate` (deterministic); `IPublishService` (transaction); `IAgentRunner` (capabilities/model/usage/process logs); `IBudgetLedger` (reserve/reconcile); `IReleaseRunner` (manifest only). 모든 외부 통합은 fake로 테스트 가능해야 한다. 개발과 콘텐츠 API 키/프로젝트 예산 분리.

## V2 추가 데이터 모델
개발 SQLite: team, agent, discussion, team_message(id, run_id, discussion_id, task_id, sender, recipient, type, body, evidence_refs, in_reply_to, idempotency_key unique, created_at), inbox_delivery, decision, message_usage_ref. 콘텐츠 PostgreSQL: 별도 운영 team_message 테이블 또는 동일 인터페이스 구현; article revision 연계. image_asset(id, article_revision_id, purpose, required, status, approved_version_id); image_version(id, asset_id, parent_version_id, sha256, private_path, prompt_hash, provider_model, source_rights, created_at); image_review(id, version_id, article_revision_id, reviewer_role, checks, score, verdict, issues, created_at); image_job(request_id unique, reservation_id, status, provider_receipt). 스테이징 private volume과 공개 immutable derivative 분리. 승인/발행 트랜잭션이 정확한 revision·digest를 검증. 기존 서비스 경로 공유 금지.


## V3 제어 평면 분리 (기존 관리자 경계보다 우선)
`src/Control.Web/` (내부 전용 독립 ASP.NET Core 호스트), `src/Control.Contracts/` (명령/정책 DTO), `src/Control.Cli/` (로컬 비상 도구), `tests/Control.Tests/`. Control.Web은 Blog.Web, 콘텐츠 DB, 공개 도메인 또는 실제 모델에 의존하지 않고 부트스트랩 가능. 안정된 Control.Web과 DevRunner 실행 프로세스 분리. 공개 Blog.Web은 control 명령 제출/실행 권한 없음. 내부 Blog admin의 콘텐츠 전용 권한도 개발 명령과 구분.
SQLite 단일 writer 계약 유지: 초기 Control.Web 및 CLI는 전용 ControlStore 서비스에 로컬 인증된 IPC로 명령 등록/조회 요청. 개발 초기에는 단독 store 호스트가 처리하고 이후 DevRunner가 같은 계약을 소비. IPC 불가 시 명령 제출 실패를 명시하고 성공을 가장하지 않음. UI 또는 CLI가 SQLite를 임의 수정하지 않음. UI에서 셸/Docker/비밀 접근 금지. 이벤트 스트림은 SSE 또는 SignalR 읽기 전용, reconnect cursor 사용.
추가 테이블: owner_commands(id, actor_id, client_request_id, target_team, text, state, priority, created_at, correlation_id, policy_version, unique(actor_id,client_request_id)); command_plans(id, command_id, version, intent, impact, cost_estimate, approval_required, plan_hash, status); command_task_links(command_id, task_id, kind); policy_revisions(id, base_version, patch, hash, proposed_by, status, effective_at); command_events(seq, command_id, type, sanitized_payload, utc); analysis_reports(id, window, source, coverage, proposal_refs); service_versions(component, deployed_sha, protocol_version, health). 실행 상태와 대화 메시지 ID 연계. 상세 계약은 문서 12.
내부 API: POST /control/commands, GET /control/commands/{id}, GET /control/commands/{id}/events, POST /control/commands/{id}/cancel, POST /control/commands/{id}/reprioritize, POST /control/policies/proposals, POST /control/policies/{id}/approve, GET /control/teams, GET /control/health, GET /control/reports. 인증·권한·CSRF·rate limit·idempotency·audit 필수. 모든 변경 승인 hash/expiry 검증. 외부 접근 차단, 실제 경로는 현지 승인 후 확정.
