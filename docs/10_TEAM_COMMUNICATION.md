# 10. AI 조직 및 팀 간 커뮤니케이션 (V2)

## 조직 및 역할
| 팀 | 책임자 / 실무자 | 권한·출력 |
|---|---|---|
| PM/아키텍처 | Sol high 설계, Terra 기획 | PRD, ADR, 티켓, 범위·우선순위 |
| 개발 | Sol medium 팀장, Terra FE/BE, Luna 반복 | 작업별 worktree, 코드, 테스트 후보 |
| QA/보안 | Sol medium 팀장, Terra 테스트 | 독립 실행 및 결함 티켓, 변경 승인 권한 없음 |
| 인프라 | Terra 구성 설계, Sol 난제 | 배포 manifest 제안, 실제 실행은 제한 runner |
| 콘텐츠 리서치/편집 | Sol 검증, Terra 작성, Luna 분류 | claim/source, article revision |
| 디자인 스튜디오 | Terra 디렉터, GPT Image 계열 생성/편집 adapter | brief, asset version, 수정 결과 |
| 이미지 QA | Terra vision 검수, Sol 복합 검토 | 독립 판정·구체적 수정 요구, 제작 권한 없음 |
| 발행/성과 | Luna 정리, Terra 분석 | 승인 revision과 asset digest 전달, 통계 |

역할은 상시 모델 프로세스가 아니라 지속되는 논리적 agent identity와 mailbox. C# orchestrator가 이벤트 기반으로 필요한 역할만 호출한다. 개발과 운영 메시지/비밀/비용 장부 분리. 모델은 실제 provider 지원 확인 후 고정. Astra 금지.

## 통신 계약
각 메시지는 `schemas/team-message.schema.json` 검증. REQUEST/QUESTION/ANSWER/PROPOSAL/REVIEW/FIX_REQUEST/DECISION/HANDOFF/STATUS/BLOCKER로 분류. 동일 팀/승인된 타팀에 지정 수신자로 직접 전송. 다른 agent를 자체적으로 실행하거나 broadcast 금지. 실행기만 enqueue 및 deliver. 본문은 4,000자 이내, 문서 경로·sha·테스트 로그 ID 등의 증거는 참조로 전달. 수신자가 필요한 근거만 로드. 메시지 ID·reply-to·discussion/task/run ID와 UTC 저장, KST 표시. 메시지에 모델 호출 usage ID 연결; raw chain-of-thought 저장 금지. 콘텐츠 보완 자동 HANDOFF는 한 실행에서 최대 3회로 제한하고, 동일 검수 단계는 한 번만 수정·재검수한다.

## 협의 규칙
PM이 티켓의 owner와 reviewer, 선행조건, 대화 참가자, 결정 권한을 등록. 메시지는 DB transaction/outbox로 저장하며 중복 idempotency key 차단. 상대팀이 질문에 답변하거나 수정 요청을 생성. 논의당 최대 3라운드, 총 메시지 8건, 호출당 inbox 최대 4건, 타팀 escalation 1회. 한 라운드는 제안/반론/응답 묶음; 상태 이벤트는 회의 카운트와 별개이나 유료 호출을 유발하지 않는다. 결론을 ADR/티켓에 고정하고 대화를 종료한다. 미합의는 PM이 안전한 가역 결정을 선택하거나 BLOCKED. 비용/공유 인프라/외부 공개는 사용자 승인. 팀장은 하위 팀의 자기 승인이나 검수 우회 금지. 설계 수정은 spec hash 변경 및 종속 티켓 무효화.

## 예시: 개발팀과 QA팀
PM→개발: T-080 중복 발행 차단, AC 명시. 개발→QA: commit SHA와 테스트 후보. QA→개발: concurrent test 실패, 증적 E-12. 개발→QA: 수정 SHA와 재현 결과. QA→PM: 독립 통과. PM→Runner: 통과한 SHA만 병합. QA의 직접 수정과 자기 승인 금지.

## 예시: 편집팀과 디자인팀
편집팀→디자인: 검증 완료 글 revision, 썸네일·도식 brief. 디자인→이미지 QA: asset v1 digest. QA→디자인: 잘못된 설정 화면, 텍스트 깨짐, 개선 요구. 디자인→QA: v2 digest와 수정 내용. QA→발행: v2 승인 또는 보류. 발행기는 검수 결과와 현재 digest 일치 확인 후만 발행.

## 관제 및 재시작
팀별 backlog, 현재 agent, 메시지 타임라인/참조, 결정, 블로커, 비용(실제/추정/미확정), 재시도 횟수 표시. agent 발언과 runner 실제 이벤트 구분. 메시지 재전송은 dedupe, lease 만료 복구, 불명확 외부 실행은 receipt 대조 전 재실행 금지. 취소 후 대기 inbox가 새 호출을 일으키지 않도록 gate. 초기 max concurrency 1로도 모든 팀이 교대로 소통 가능; 독립 작업과 메모리 실측 후 2 허용. 관리자 내부 전용.


## V3 대표와 팀 간 대화
소유자는 PM 또는 지정 팀 채널에 지시·질문을 남긴다. 원문 지시는 owner_commands에, 팀 답변·요청·결정은 기존 team_message에 연결한다. 소유자 identity는 인증된 actor로 생성하며 AI가 소유자를 사칭하거나 승인 메시지를 만들어낼 수 없다. 팀 직접 요청도 등록된 티켓·비용·권한·독립 검수 계약을 준수. 상태 조회와 단순 정책 표시에는 모델 호출을 하지 않는다. 질문/후속 지시는 새 명령 ID와 parent link를 사용한다. 자연어 메시지가 release 승인 버튼을 대체하지 않는다.
