# 07. 테스트·관측 및 운영 대시보드

## 검증 원칙
실행 명령/exit code/시간/commit SHA/테스트 건수/실패 상세를 실행기에서 수집. 실제 테스트 없는 AI의 '완료' 선언은 인정하지 않음. 가짜 API는 mock 표시, 실제 API 테스트는 명시 승인·예산 내 별도 구분. 데이터/계정/서버는 test/staging 전용. 외부 의존성 실패로 미실행이면 통과가 아닌 BLOCKED.

| ID | 검증 | 합격 기준 |
|---|---|---|
| TST-01 | 빌드/단위 테스트 | dotnet restore/build/test, 실패 0; 핵심 budget/publish/state 로직 분기 검증 |
| TST-02 | DB 통합 | migration, unique/idempotency, revision 발행/수정/회수, concurrency/transaction |
| TST-03 | 개발 DAG | 순환·누락 의존 거부, 실패 후 재시도 상한, 병합 충돌 차단, 중단 재개 |
| TST-04 | 사용량 및 예산 | 동시 reservation, 80%/100% 경계, 누락 usage fail closed, 재시도 비용, 단가 계산 |
| TST-05 | 콘텐츠 | 출처 없음/만료/위험/저작권 불명/중복/인젝션 사례 모두 자동 발행 차단 |
| TST-06 | UI/E2E | 홈/카테고리/검색/상세/관리자 승인, 모바일 360/390 및 desktop 1280, 키보드 탐색 |
| TST-07 | SEO | 공개 페이지 SSR, canonical, sitemap에 draft 제외, structured data, noindex admin, 404 |
| TST-08 | 보안 | 관리자 인증/인가/CSRF, XSS/SSRF, rate limit, 비밀 마스킹, DB 외부 접근 금지 |
| TST-09 | 스케줄 | KST 06:00, UTC 변환, 동일 날짜 중복 방지, restart/lease/misfire |
| TST-10 | 배포 | 동일 이미지 staging, health failure 시 safe rollback, 변경 범위 검증 |
| TST-11 | 복구 | DB 및 media 복원, DevRunner state resume, 실측 RPO/RTO |
| TST-12 | 성능 | 합의된 미니PC 실측 조건에서 읽기 요청 p95 500ms 목표(동시 10, 1000 테스트 글), 자원 및 실패율 보고 |
| TST-13 | 실제 모델 | 지원 모델/effort/구조화 응답/usage, 권한, 검색 비용 smoke (승인 후) |
| TST-14 | 기존 서비스 보호 | 승인된 읽기 전용 비교, 신규 포트/volume/프로젝트 격리, 기존 설정 무변경 확인 |

CI는 `dotnet restore`/`dotnet build --no-restore`/`dotnet test --no-build` + integration/E2E 및 dependency/secret scan. 정확한 솔루션 경로/명령과 테스트 범주는 구현 시 확정. SQLite DB 단위 테스트와 실제 PostgreSQL 통합 테스트 구분. 테스트 로그는 TRX/JUnit 등 구조화 결과로 저장, Playwright 실패 스크린샷과 trace는 민감정보 없는 테스트에서만 보관. 성능 목표는 서버 사양에 따라 조정 ADR 필요.

## 개발 관제 화면 (내부 전용)
- 상단: 실행 ID/현재 단계/전체 필수 티켓 완료 비율/예산 소진율/최종 heartbeat. 상태는 DB 기반, 진척률은 완료 티켓 수로 계산(예상 소요 시간 아님).
- 작업 탭: 의존성 DAG, 역할/모델/effort, 상태, attempt, 실제 종료 코드, 변경 파일, 실패 원인, ADR 링크, 비용 추정/실제 구분.
- 작업 상세: 입력 spec hash, base/result SHA, 실행 로그 요약, 검토 판정, 테스트 건수 및 증적 위치. 모델의 비공개 추론이 아니라 결정 근거 요약.
- 비용 탭: 개발/콘텐츠/모델별 토큰, cache, 도구 비용, 예약금, 미확정 금액, 일/월/총 한도, 단가 버전. 실비와 추정 별도.
- 승인 탭: 승인 항목/변경 범위/위험/예상 비용/manifest hash/만료/승인 후 실행 범위. 승인 버튼은 실제 audit event와 연결.
- 제어 탭: 신규 작업 중지/재개, 발행 중지, 실패 티켓 재시도(정책 이내), 보고서 다운로드. 모델/예산 변경은 별도 권한·감사 필요.

## 콘텐츠 관제 화면
일일 후보/작성/보류/승인/발행 수, 카테고리별 생산, 글별 출처 및 주요 주장 확인, 정정/만료, 유용성 및 신고, 평균 글당 비용. Search Console 연동 전 검색 방문자 지표는 미연동 표시. 그래프 가상값 사용 금지(데모는 DEMO 표기).

## 로그와 알림
구조화 로그 JSON (timestamp, correlation_id, job_id, task_id, component, event, duration, outcome, error_code), 개인/비밀/내부 주소 마스킹. 일별 로테이션/14일 보존 제안, 용량 제한. 상세 로그/테스트 증적은 내부 전용. 감사 기록 90일 제안, DB 상태/승인 기록 별도 보존. 지표: queue depth, task failures, token cost, content rejection, publish counts, last success, memory/disk, readiness. 오류/예산 80%/heartbeat 지연/백업 실패는 대시보드 알림; 외부 알림 연동은 별도 승인.

## 최종 보고서 템플릿 (`reports/FINAL.md`)
```
Run ID / spec hash / commit / environment / start-end timestamps
1. 결론: READY / BLOCKED / RELEASE_CANDIDATE / HEALTHY
2. 기능별 완료·미완료 및 AC 증거
3. 실제 build/test/E2E/보안/복원 결과 + artifact 경로
4. 모델별 사용량·비용(실비/추정/미확정), 승인 예산 대비
5. 신규 설치·파일 변경·포트·도메인(내부 보고서에서만 필요한 정보)
6. 위험/결함/가정/미확인 사항, 기존 서비스 영향
7. 승인 필요한 변경과 안전한 재개/중지/롤백 명령
8. 현재 상태·다음 티켓·실패 시 원인
```

## Definition of Done
모든 MVP 필수 기능 AC + TST-01~14 중 해당 필수 테스트가 실제 통과하고 증적 존재, 알려진 critical/high 보안 결함 없음(미확인 구분), 정책에 따른 상태 복구 확인, 작업 실행기/게시 Worker를 독립적으로 중지·재개 가능. 실제 API/운영 공개 승인이 없다면 스테이징까지만 완료이고 운영 완료로 표시하지 않음. 초기 목표 및 사람 검토를 거쳐 자동 콘텐츠 발행 정책 활성화.

## V2 필수 테스트
- TST-15: 팀장 질의→다른 팀 응답→수정 요청→결정; 중복 메시지·재시작·라운드 제한, 불허 수신자, 전달 참조 및 usage linkage.
- TST-16: 이미지 생성 mock의 손상 파일·해상도·확장자 위조·EXIF·용량·경로 침범 차단.
- TST-17: 독립 시각 검수 실패→구체적 수정 요청→동일 이미지 기반 편집→새 digest 재검수. 제작자 자기 승인 금지, 기존 승인 이미지 변조 시 publish 차단.
- TST-18: 이미지 예산/횟수 초과와 provider unknown usage에서 유료 호출 정지; 텍스트 허용 글만 fallback, 필수 이미지 글 보류.
- TST-19: 공개 HTML에서 미승인 이미지 접근 불가, alt/캡션/모바일 crop, 저작권/실제 UI 오인 차단, dashboard before/after 및 audit.
- TST-20: Astra 이름 및 alias/하위 agent fallback 차단, provider가 돌려준 모델이 허용 목록과 다르면 중지.
관리 화면에 팀별 inbox/활동/누적비용, 회의/메시지 타임라인, image brief→v1→검수→v2→판정, 실제 썸네일/크롭 미리보기, 각 버전 비용 및 수정 사유를 표시. 원시 추론/비밀/개인정보는 표시하지 않는다.


## V3 필수 테스트 (기존 TST-01~20에 추가)
- TST-21 초기 Control.Web/CLI: 블로그·LLM 없는 상태에서 실제 로그인, 지시 접수, ID 조회, 상태 구분, 재시작 후 영속성; unauthenticated/public proxy 접근 차단.
- TST-22 자연어 명령 E2E: PM/지정 팀 라우팅, 여러 의도 분리, 계획 hash 및 검증, 실행/결과 linkage, 동일 client key 중복 방지. 모호하거나 권한 밖 지시는 보류하고 허위 완료 금지.
- TST-23 진행 중 변경: 우선순위/취소/pause 안전 지점, 진행 중 티켓 입력 불변, 의존성 stale 및 재계획, 다른 작업 독립 실행. 즉시 발행 정지와 in-flight 작업 공개 gate 재검사.
- TST-24 운영 정책 UI: KST/수량/카테고리/이미지/예산/발행 모드 검증, 기본 OFF, version conflict, 권한 승인 및 audit, 예산 자동 증액 불가, scheduler 변경 중복 방지.
- TST-25 제어 평면 자체 업데이트: 안정 버전 접수 유지 또는 명시적 maintenance, 백업/호환성/릴리스 승인, 실패 복구, 접수/작업 중복/유실 방지, 로컬 CLI fallback.
- TST-26 성과 개선: 실제 source provenance/coverage, 미연동 상태, 분석→제안→정책 gate→실행→측정, 저품질/권한/예산 우회 거부.
- TST-27 직접 팀 지시·악성 텍스트·가짜 승인·비밀 노출·공개 API 접근을 차단하고 AI 미사용 중지 제어가 정상 작동하는지 검증.
V3 완료 조건은 TST-01~27 중 해당 필수 테스트 실제 통과 및 E2E 증적. 관리 UI는 초기 접수/팀 라우팅/개발/콘텐츠/이미지 QA/비용/정책/승인/분석/장애복구 탭을 제공한다. 모든 가상 데이터는 명시 DEMO, 미연동은 NOT_CONNECTED.


## FINAL 필수 테스트 (TST-01~27에 추가)
- TST-28: 실제 모델 확인, Astra/fallback 차단, 구독/API 장부 분리, auth/quota 상태 및 자동 과금 전환 금지.
- TST-29: 세션 종료·서비스 재시작 후 명령 보존, watchdog stale/backoff, 외부 감시 미연동 표시.
- TST-30: 업무 전체 호출·토큰·시간 상한, 동시 예약, 미확정 receipt 보류, stale worker fencing.
- TST-31: 팀 기억 복구/관련 지식만 전달, 오래된 요약의 정책 변경 차단, project scope 검사.
- TST-32: 비공개 관리자 접근 및 공개 proxy 차단, 알림 중복/실패, 긴급 중지 범위별 gate.
- TST-33: 독립 테스트 manifest 보호, 이미지 최종 derivative/mobile crop, 반복 오류 보류, 정정/회수.
- TST-34: 일일 보고 실제 DB/로그 대조, 비용 상태, 장애/승인/미연동 표시.
- TST-35 (P1, 별도 승인): 프로젝트 격리, 편집 일정 및 성과/수익 데이터 검증.
FINAL 완료는 TST-01~34 해당 필수 항목 실측 증적을 요구한다. 승인되지 않은 외부 실행은 BLOCKED/NOT_CONNECTED로 보고한다. H-008/TST-35는 MVP 완료 조건이 아니다.
