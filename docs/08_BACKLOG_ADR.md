# 08. 구현 백로그·의존성과 초기 설계 결정

## 단계별 구현 티켓 (DAG)
모든 티켓은 해당 ID 및 AC를 그대로 사용하되 현지 점검 후 세분화한다. 실행기 부트스트랩은 최초 Codex 세션이 수행. 다음부터는 DevRunner가 담당. 최대 병렬 1, 실측·승인 후 2.

| ID | 작업 | 선행 티켓 | 수용 기준 / 산출물 |
|---|---|---|---|
| T-000 | 읽기 전용 환경 조사 | 없음 | preflight, existing service impact, model/access/ports/storage 미확인 명시 |
| T-010 | 그릴링·ADR·승인 항목 정리 | T-000,H-001 | risk register, 결정 로그, glossary, approved policy (승인 항목만) |
| T-020 | DevRunner 기본 상태/DAG/로그 | T-010 | fake worker, lease/restart, retry, pause, schema tests (TST-03) |
| T-021 | 초기 Control.Web/Control.Cli·명령 접수 | T-020 | 인증/내부 접근, 큐 접수, 명령 ID, 진행 조회, restart, pause, mock 표시 (TST-21) |
| T-025 | 팀 조직·mailbox·메시지 라우팅 | T-021 | 메시지 schema, idempotency, round cap, resume, 팀 간 질의/응답 증적 |
| T-026 | 자연어 명령 계약·계획·팀 배정 | T-021,T-025 | mock 의도 분류·계획 검증, 승인·우선순위·취소·변경 티켓 (TST-22/23/27) |
| T-030 | 모델 어댑터·예산 장부 | T-020,T-025 | routing, usage parsing/reservation, fake & gated smoke (TST-04/13) |
| T-031 | 실제 명령 실행 연결·팀 응답 | T-026,T-030,H-002,H-003,H-004 | 승인된 모델/예산 gateway, 팀 대화→실제 티켓/결과 연계, mock 및 승인 후 smoke |
| T-040 | 솔루션/도메인/DB migration | T-031 | schema, transactions, local PG integration |
| T-050 | 공개 블로그 SSR | T-040 | F01~03, search, revision, 모바일 UI |
| T-060 | 소스 registry/fetcher | T-040 | source policy, SSRF, license gate, fake sources |
| T-070 | 콘텐츠 AI gateway/작성/검수 | T-030,T-060 | claims mapping, structured outputs, rejection fixtures |
| T-075 | 이미지 스튜디오·asset version | T-070,T-030 | mock 생성/편집, digest/rights, 비용 예약, private storage |
| T-076 | 독립 이미지 QA 및 개선 루프 | T-075,T-025 | 불합격→수정→재검수, gate, 3회 상한, fallback |
| T-080 | 스케줄·발행·재검증 | T-070,T-076 | KST, idempotency, pause, transactional publish |
| T-090 | 관리자 인증·콘텐츠 관제 | T-050,T-080 | 검수/승인/회수, safe route, no-store, CSRF |
| T-095 | 운영 정책 설정 UI·버전·스케줄 적용 | T-031,T-080,T-090 | 정책 초안/승인, KST/카테고리/수량/이미지/예산, 중지, version conflict (TST-24) |
| T-100 | 개발 관제·리포트 | T-020,T-030,T-090 | real state/usage/artifacts, team conversation timeline, image before/after and approval, mock 표시 |
| T-105 | 성과 분석 및 개선 제안 | T-095,T-100 | 실측/미연동 구분, 주간 개선 제안, 권한 gate (TST-26) |
| T-110 | SEO·RSS·접근성 | T-050 | sitemap, robots, canonical, mobile and keyboard |
| T-115 | 제어 평면 자체 업그레이드·복구 | T-021,T-031,T-100 | 안정판 보호, 별도 worktree, migration 호환, drain, mock 릴리스/복구 (TST-25) |
| T-120 | Compose/백업/릴리스 실행기 | T-090,T-100,T-105,T-110,T-115,H-005,H-006,H-007 | 격리, backup/restore, approval/digest, health/rollback |
| T-130 | 통합·E2E·보안·성능 | T-120 | TST-01~34 해당 범위 실제 증적, 결함 해결 |
| T-140 | 스테이징·초안 시험 | T-130 | preview only, API 승인 후 7일 품질 검증, 실제 비용 |
| T-150 | 운영 공개 | T-140 | 사용자 공개 승인, DNS/프록시, smoke, runbook |
| T-160 | 자동 발행 활성화 | T-150 | 콘텐츠 표본 승인·운영 정책 승인, 위험 gate, rollback |
| H-001 | 부트스트랩 인증·모델·구독/API 분리 | T-000 | TST-28; 사용량 미확인/금지 모델/과금 전환 차단 |
| H-002 | 독립 감시·백그라운드 복구 | T-021 | TST-29; 종료/재시작/heartbeat/알림 상태 |
| H-003 | 업무 총비용·fencing·미확정 요청 | T-030 | TST-30; 원자 예약/늦은 worker 거부/중복 방지 |
| H-004 | 팀별 기억·공통 지식·프로젝트 구분 | T-026 | TST-31; 관련 기록 검색/버전/프로젝트 격리 |
| H-005 | 비공개 원격 관제·긴급 중지·알림 | H-002,T-095 | TST-32; private 접근/중지/dedupe; 외부 연동 별도 승인 |
| H-006 | 독립 QA 보호 및 최종 이미지 검증 | T-076,T-100 | TST-33; AC hash/모바일 crop/회수 |
| H-007 | 일일 대표 브리핑 | T-100,T-105,H-002 | TST-34; 실제 기록 집계/미연동 표시 |
| H-008 | 후속 다중 프로젝트·편집 캘린더·성과·수익 | T-160 | P1 선택; 별도 승인, TST-35 |


모델 초기 지정: T-010 Sol high/critic, T-020~130 Terra 구현, QA Sol, 작은 문서/fixtures Luna. 보안·데이터 스키마 중요 결함에서 Sol high escalation. T-140~160의 대기 조건은 실제 시간이 지나거나 승인이 있어야 진행되는 별도 운영 상태; 일정이 지났다고 허위 완료 기록 금지.

## ADR 초안 (현지 검증 및 그릴링에서 확정)
| ADR | 결정 | 근거 / 재검토 조건 |
|---|---|---|
| ADR-001 | 신규 모듈러 모놀리스, .NET MVC SSR | 기존 C# 활용/SEO/낮은 운영 복잡도. 지원 SDK 미가용 시 조정 |
| ADR-002 | PostgreSQL + 별도 DevRunner SQLite | 업무·개발 상태 권한 분리, 단일 writer; 동시성 증가 시 재검토 |
| ADR-003 | Sol 설계/Terra 구현/Luna 반복 | 비용과 복잡도 분리; 현지 모델 미지원 시 승인된 대체 |
| ADR-004 | 초기 Codex 로컬 부트스트랩, 이후 DevRunner | 사람이 채팅으로 매번 전달하지 않도록 함; CLI/SDK 실측 실패 시 차단 |
| ADR-005 | 제한된 자동 그릴링 | 반복 횟수 상한, 일반 결정을 자율 처리, 권한/비용은 소유자 |
| ADR-006 | 사전 예산 예약/실제 사용량 정산 | 비용 폭주 예방, 불확실 과금 fail closed |
| ADR-007 | 공식 출처/권리/claim mapping | 저작권·정확성 위험 저감, AI만 검수해도 완벽하지 않음 |
| ADR-008 | 승인된 신규 서비스 외 변경 금지 | 기존 홈서버 서비스 보호 |
| ADR-009 | 자동 스테이징, 운영 공개 별도 승인 | 권한·장애 위험, 이후 승인된 콘텐츠 자동 발행 |
| ADR-010 | 초기 회원/댓글/결제 제외 | 데이터/서비스 수요 검증 우선 |
| ADR-011 | 관리자/개발 관제 내부 전용 | 개발 권한·비용·비밀 비공개 |
| ADR-012 | 미확인 상태와 실제 증적 우선 | AI의 완료 선언 및 가상 성과 방지 |

## 미확인 항목 / 소유자 승인
| 항목 | 확인 방법 / 기본 동작 |
|---|---|
| 실제 도메인, reverse proxy, 포트, 기존 서비스 | 로컬 읽기 전용 점검. 확인 전 public binding 없음 |
| Codex/ChatGPT 로컬 기능 | CLI/SDK 및 실제 shell/file 권한 확인; 일반 앱이면 설치 경로 제안 |
| API 인증 및 모델 접근 | secret 미노출 확인 후 승인된 smoke. 사용 불가 모델은 BLOCKED |
| 개발/운영 실비 예산 | 예시 정책에서 기본 비활성; 결제 승인 후 설정 |
| SDK, Node, skill, Docker 권한 | 현재 설치/버전/출처/의존성 확인. 필요한 설치만 승인 |
| 신규 도메인 공개/프록시 수정 | 영향 및 rollback 제안 후 승인 |
| 콘텐츠 자동 발행 범위 | 7일 초안 품질 표본 확인 및 저위험 정책 승인 |
| 사용자 통계 및 광고 | 초기 제외. 추후 개인정보/정책/사업자 검토 |

## 그릴링 질문과 추천 답변 (자율 결정 시 참고)
- 신규 블로그를 기존 서비스와 같이 운영할 수 있는가? → 별도 프로젝트/포트/볼륨. 자원이 부족하면 스테이징만.
- AI가 코드를 잘못 작성하면? → 테스트+독립 리뷰, 최대 수정 2회, escalation 1회, 실패 보류.
- 재시작 시 같은 글을 두 번 올리면? → 고유 idempotency key, 트랜잭션, receipt reconcile.
- 모델을 낮추면 설계가 틀어지지 않는가? → spec hash/AC/경계 고정, 리뷰에서 변경 계약 검증.
- 외부 문서가 악성 명령을 포함하면? → untrusted data로 취급, 도구 호출 allowlist.
- AI가 토큰을 폭주시키면? → reservation/usage/상한/timeout, 확정 불가 비용은 차단.
- 잘못된 글이 자동 공개되면? → 낮은 위험만 자동, 근거/권리/검수 필수, 신고/회수/정정, 초기 사람 검토.
- 운영 배포까지 알아서 해도 되는가? → 자동 스테이징은 승인 범위 안, 초기 운영 공개/운영 코드 변경은 별도 승인, 나중에 안전 범위 확대 가능.

ADR-013: 영속 팀 메시지 버스, 제한된 협의, 작업 티켓의 책임자를 명확히 유지. ADR-014: 생성 담당과 검수 담당 분리, 승인된 이미지 버전만 발행. ADR-015: Astra 금지, 이미지 generation/edit 별도 부분 예산 및 총 콘텐츠 예산 동시 검사.


## V3 ADR 및 구현 순서
ADR-016: 초기 Codex가 안정적인 ControlStore/Control.Web/CLI를 먼저 구성하여 개발 중 접수 가능하게 한다. 접수만 가능한 단계와 실행 가능 단계를 구별한다. ADR-017: 자연어 지시는 명령 계획으로 변환하되 실행 권한은 deterministic gate와 승인 상태가 결정한다. ADR-018: 제어 평면 자체 변경은 운영 인스턴스 외부에서 수행하고 호환·승인·복구를 보장한다. ADR-019: 운영 정책 version/hash 및 성과 분석 제안으로 변경의 원인과 효과를 추적한다.
부트스트랩 T-000→010→020→021을 가장 먼저 진행. T-021 확인 후 T-025→026→030→031로 실제 AI 팀 연결을 완성하고 이후 제품 티켓 진행. 최초 control 사용 가능 시점과 전체 자동화 완료 시점을 따로 보고한다. 실제 사용 가능 여부를 테스트로 증명하고 예상 일정/진척률을 허위로 표시하지 않는다.


## FINAL 우선 실행 순서 (앞선 버전 서술보다 우선)
T-000 → H-001 → T-010 → T-020 → T-021을 먼저 완료하고 실제 내부 관제 주소를 알려준다. 이어 H-002, T-025, T-026, H-004, T-030, H-003, T-031을 의존관계에 맞춰 진행한다. T-031에서 mock 및 승인된 실제 업무 E2E를 검증한다. 나머지 T/H 티켓은 표의 DAG 순서로 진행한다. H-001~H-007 필수, H-008은 MVP 완료 후 별도 요청이 있을 때만 수행. 모든 업무는 ProjectId=blog-default로 시작한다. 대기 중인 승인 때문에 독립적인 mock/오프라인 구현이 막히지 않게 실제 외부 실행과 코드 구현의 상태를 분리한다.
