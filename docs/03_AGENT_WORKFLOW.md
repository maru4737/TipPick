# 03. 자율 AI 개발 오케스트레이션

## 설계 원칙
개발 AI와 콘텐츠 AI를 분리한다. 개발 실행기는 일회성/변경 요청 기반이고, 운영 Worker는 매일 자동 실행된다. 모델 간 대화는 실행기에서 메시지/파일/JSON으로 전달하며 자유로운 무한 토론을 허용하지 않는다. 비싼 설계자는 전체 요구사항·경계·ADR·위험을 검토하고, 구현자는 해당 티켓에 필요한 부분만 읽는다. 동일 모델에 다른 역할을 주는 것은 독립적 사실 확인을 보장하지 않는다.

## 에이전트 역할
| 역할 | 모델 후보 | 권한 | 출력 |
|---|---|---|---|
| Architect | GPT-6.2 Sol high | 읽기, 설계 문서 | ADR, API/DB 계약, 티켓 DAG |
| Grill critic | GPT-6.2 Sol high | 읽기, 검토 문서 | 반례, 결정 누락, 위험 평가 |
| Implementer | GPT-6.1 Terra medium | 전용 worktree 변경 | 코드, 단위 테스트, commit 후보 |
| Routine worker | GPT-6 Luna low | 제한된 파일, 구조화 작업 | 테스트 데이터·문서·단순 변환 |
| QA | GPT-6.2 Sol medium | 테스트 코드/실행, 읽기 | 실제 테스트 결과 및 결함 |
| Reviewer | GPT-6.2 Sol medium | diff 읽기 | 승인/거절 및 severity |
| Escalation | GPT-6.2 Sol high | 설계/리뷰 | 난제 해결·보안/스키마 변경 판단 |
| ReleaseRunner | 모델 없음 | 승인 manifest에 한정 | 배포/롤백 증적 |

Astra 호출은 모든 경로에서 금지한다. Sol high는 최초 설계/그릴링과 난제에만 사용한다. 모델 ID/effort 지원은 현지 provider를 확인한다. 설계/코드 보안 관련 최종 판단은 실제 검증 결과 및 정책으로 판정한다.

## 실행기 상태 머신
```
NEW -> PREFLIGHT -> PLAN -> GRILL -> PLAN_LOCKED -> READY
READY -> CLAIMED -> IMPLEMENTING -> TESTING -> REVIEWING
REVIEWING -> PASSED -> INTEGRATING -> DONE
TESTING/REVIEWING -> FIX_REQUIRED -> IMPLEMENTING (<=2회 수정)
FIX_REQUIRED -> ESCALATED (<=1회) -> READY / BLOCKED
모든 상태 -> PAUSED_BUDGET / PAUSED_APPROVAL / BLOCKED / CANCELLED
모든 필수 티켓 DONE -> STAGING -> E2E -> RELEASE_CANDIDATE
-> AWAITING_RELEASE_APPROVAL -> DEPLOYING -> HEALTHY / ROLLED_BACK / FAILED
```

최초 PLAN_LOCKED는 owner 승인 대상 변경이 없는 결정만 고정한다. 공유 인프라/비용 등 승인 필요한 티켓은 따로 BLOCKED. 실행기는 상태/transition을 DB에 트랜잭션으로 저장하며 새로 시작한 프로세스가 이벤트로 재구성한다. 각 티켓 base SHA/spec hash/AC hash를 잠근다. 인터페이스/ADR 변경 시 종속 티켓 무효화 후 재계획, 무조건 병합 금지.

## 작업 실행 규약
1. 선행 티켓 완료 여부와 예산·권한 확인. 처음에는 동시 작업 1개, 독립 worktree와 메모리 확인 후 최대 2개. 병합은 단일 integration branch에서 순차 수행.
2. 워크트리/제한 작업 경로 생성. 정확한 변경 허용 파일, 목표, AC, 관련 소스 경로, 테스트 명령, 토큰 한도 전달. 새 agent session 사용(전체 대화 전달하지 않음).
3. Agent 실행: Codex CLI `exec` 또는 검증된 SDK/provider adapter. 설치된 버전의 도움말에서 모델·effort·sandbox·JSON event 옵션 지원 확인. 작업별 모델 설정과 sandbox, noninteractive 승인 정책을 명시. 프로세스 실행은 인자 배열 방식, 셸 문자열 연결 금지. 로컬 subprocess에는 최소 env만 전달하고 호스트 운영 인증/SSH 키/DB 비밀 없음.
4. 이벤트/종료 코드 및 결과 JSON 검증. CLI가 JSON 출력에 `turn.completed` usage 등 실제 사용량을 제공하는지 실측 후 파서 계약 테스트; 모르는 스키마/누락은 비용 미확정으로 처리. 독립 검증자가 git diff와 실제 테스트 로그를 읽고 판단.
5. 테스트 통과 시 변경 범위, 비밀 스캔, dependency 정책 확인 후 commit/병합. 충돌이면 정지 또는 별도 merge ticket. 실패한 worktree 보존하되 비밀/대용량 로그 저장 금지.
6. 모든 작업 결과는 `schemas/task-result.schema.json`에 맞게 남긴다. 보고서는 JSON에서 자동 생성하되 실행기의 실제 evidence에 기반해야 함. 모델의 결과 JSON만 믿지 않는다.

## 실행 옵션 (현지 도움말 확인 후 적용)
Codex CLI noninteractive 문서에 기반한 예시(실행 전 모델 및 옵션 지원 확인):
```
codex exec --json --sandbox workspace-write -m <supported-model> -c model_reasoning_effort="medium" -C <isolated-worktree> - < task-prompt.md
```
상위 승인 옵션은 설치 버전에서 `--ask-for-approval never`에 해당하는 안전한 비대화 모드를 확인하여 지정. CLI sandbox 외에도 OS/컨테이너 격리 적용; sandbox가 비활성/미지원이면 실행 차단. `never`는 샌드박스 탈출 허용이 아니라 승인 요청 실패를 의미해야 한다. Codex 모델 선택 및 인증/과금 방식은 API 모델 카탈로그와 동일하다고 가정하지 않는다. 실제 token usage 기반 예산 통제가 불가능한 로그인 방식은 무인 유료 실행에서 제외하거나 별도 승인된 제한 모드로만 사용. CLI의 과금/사용량을 자체 API 요금표로 임의 환산하지 않는다.

## 그릴링
동봉한 `autonomous-grilling`은 질문→추천 답변→반론→증거→결정/보류→ADR 순환. 최초 최대 3라운드, 미결 blocker는 소유자에게 통합. 원본 Matt Pocock `grill-with-docs`는 사용자 인터뷰 및 문서화에 적합하며 `grilling`, `domain-modeling` 의존. 승인 후 저장소 로컬에 설치; 소유자에게 무한 질문하지 않도록 동봉 스킬이 자율 결정과 승인 경계를 강제한다. 상충하면 안전 정책/AGENTS.md 우선.

## 프롬프트 입력/출력 예시
Architect: "PRD와 실제 preflight를 바탕으로 컴포넌트 경계, 데이터, 보안, 수용기준, 의존성을 정의하라. 추측과 확인값 분리. 승인 없이 운영 변경 금지."
Implementer: "T-040만 구현. 지정 경로 외 변경 금지. AC-1/2에 대한 실패 테스트 작성 후 통과. 지정 테스트 실행, 실제 결과와 diff를 보고."
Reviewer: "현재 diff를 고정 spec과 대조. 정확성/보안/테스트/변경 범위를 severity별로 판단. 운영 반영은 금지."
QA: "모델의 완료 주장을 믿지 말고 빌드/테스트 실행기로 검증. 실패 시 재현 절차와 로그 위치 기록."

## 재시작 및 알림
systemd 또는 별도 실행 관리자(승인 후)에서 비root 계정으로 재시작. lease/heartbeat 30초 제안, 만료 5분, 작업 제한 30분, 고가 설계 45분 (변경 가능). 중단 버튼은 새 작업 금지와 child process 종료, 안전한 단계에서 DB 정리. 외부 부작용에 대해 receipt 조회 가능하지 않으면 UNKNOWN으로 보류. 429/일시 오류는 jitter/backoff 최대 2회, 인증/권한/유효하지 않은 입력은 재시도 금지. 하루 종료 보고서와 blocker만 표시, 외부 메일/메신저는 별도 승인 후 추가.

## V2 조직 간 협업
문서 기반 전달에 더해 팀별 영속 mailbox와 직접 메시지를 지원한다. `docs/10_TEAM_COMMUNICATION.md`의 팀장/실무자, 메시지 종류와 대화 상한, 협의→ADR→티켓 갱신 계약을 적용한다. 설계 검토는 최대 3라운드(이전 2라운드 제안 대체), Sol high만 난제에 사용한다. 기본 개발 모델 Terra, QA/리뷰 Sol medium. 모델 미지원이면 차단하고 승인된 대체 모델만 허용한다.


## V3 사용자 요청 및 실행 중 변경
명령 접수와 실행을 분리한다. PM이 의도·목표·AC·대상 팀·의존성·비용/영향을 구조화하고 Runner의 deterministic gate가 승인/허용을 확인한 뒤 새 DAG 작업을 생성한다. 사용자 지정 팀에도 PM 관제 및 QA 독립성 적용. 기존 실행 중인 티켓을 변경하지 않고 새 버전 또는 후속 티켓 생성; 변경이 설계 계약을 무효화하면 안전 지점에서 중단 후 기존 결과를 STALE로 기록하고 의존성 재계산. 긴급 발행 중지는 AI를 거치지 않는 결정적 제어. 정책, DB, 비용, 운영 배포 gate는 우회 금지. 제어 평면 스스로의 수정은 안정 실행기 외부 worktree에서 테스트하고 승인된 릴리스 실행기만 교체한다.
