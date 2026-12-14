# 06. 홈서버 보안·배포·복구 명세

## 사전 조사 및 권한 분리
새 서비스의 포트·볼륨·사용자·네트워크를 기존 것과 분리. 운영 중인 홈서버 서비스에 무관한 변경 금지. 도메인/프록시 정보는 현지 설정 또는 사용자로부터 확인; ChatGPT 기억 공유를 가정하지 않는다. 기존 도메인의 재사용 후보는 승인된 새 서브도메인, DNS/Tunnel/Nginx는 현재 구조 유지 우선. 기존 Cloudflare Tunnel이 있다면 기존 설정 백업 후 승인된 신규 라우트만 추가. 없다면 비용/보안/회선 약관 검토 후 제안. 직접 포트포워딩은 기본 제외. 운영 공개 전 회선 약관 및 도메인 소유/접근 권한 확인.

| 주체 | 권한 | 금지 |
|---|---|---|
| dev orchestrator | 작업 상태 및 지정 repo/격리 실행 | 운영 SSH, 기존 서비스 수정 |
| codex worker | worktree 읽기/쓰기, 허용된 테스트 | root, host Docker socket, prod credentials |
| content worker | 검색/AI 호출, 전용 DB 쓰기 | 개발/배포, 호스트 설정 |
| blog public | published data 읽기, 제한 feedback | AI 호출/관리자 작업/실행기 접근 |
| admin | 내부 인증, 검수/승인/상태 | 임의 shell 실행 |
| release runner | 승인된 신규 프로젝트 배포만 | 임의 명령 및 기존 서비스 수정 |

Docker daemon 접근은 호스트 관리자급 권한으로 간주. 테스트 빌드/DB/브라우저 테스트는 별도의 제한된 빌드 실행 계정/격리 환경에서 수행하고, 모델에 socket을 전달하지 않는다. 컨테이너 nonroot, read-only rootfs 가능한 경우 적용, cap_drop ALL, no-new-privileges, CPU/RAM/PID/디스크 상한, private network. 이미지/패키지 pin 및 스캔; 취약점·라이선스 확인. 런타임 컨테이너에 SDK나 dev tool 포함 금지.

## 비밀 및 네트워크
- API key는 전용 프로젝트별 발급(개발/콘텐츠 분리). root 소유 또는 승인된 서비스 계정만 읽는 권한 제한 파일/secret mount. `.env.example`에는 변수명만. secret 유출 탐지 시 중지·교체; 로그/프롬프트/리포트/URL에 비밀 전송 금지.
- 개발 모델 인증은 가능하면 trusted API proxy/별도 credential broker를 통해 전달하고, agent가 실행하는 빌드·테스트·dependency hook의 환경에는 CODEX_API_KEY/OPENAI_API_KEY 및 인증 파일이 존재하지 않도록 한다. Codex CLI 및 별도 tool subprocess의 env 분리가 실측으로 검증되지 않으면 실키를 전달하는 무인 실행을 차단한다.
- DB/내부 Admin은 WAN bind 금지. 내부 VPN/SSH forwarding 또는 접근통제된 관리 경로 + 강한 인증. 세션 secure/HttpOnly/SameSite, CSRF, brute force rate limit, 최소 권한. 외부 health에는 상태 코드만 제공.
- 수집기 SSRF 방어: 승인된 https 도메인, DNS 및 매 redirect 검증, IP literal/local/private/link-local/metadata 거부, timeout/size/redirect 제한, 가능하면 네트워크 레벨 outbound 정책. 파일 업로드는 MIME/크기/경로 검증, SVG/script 외부 입력 차단.
- HTML sanitization, CSP, HSTS(HTTPS 확인 후), X-Content-Type-Options, 안전한 error handling, dependency scan. 원문/사용자 입력의 prompt injection 무시. AI가 출력한 command는 실행기 정책 검증 없이 실행하지 않는다.

## 릴리스 정책
초기 자동 스테이징만 허용(권한/경로 승인 후). 최초 운영 도메인 공개 및 운영 코드 변경은 소유자 승인. 이후 제한된 자동 운영 릴리스 허용은 별도 ADR/승인(기본 OFF). `ReleaseManifest`: commit SHA, image digest, migration plan, test summary hash, 대상 environment, backup receipt, rollback target, 허용 범위, 만료, 승인자. manifest 변경 시 승인 무효. 배포기는 allowlist 명령, 프로젝트명/경로 고정, 동일 digest만 실행. 신뢰된 runner만 Docker 작업 수행. 모델이 생성한 shell command를 바로 운영에서 실행 금지.

### 배포 체크리스트
1. staging에서 동일 이미지·설정 형태로 DB migration 및 smoke/E2E 통과. 운영과 다른 secrets/volume. 이전 버전과 DB 호환 가능한 확장형 migration 우선.
2. 이미지 digest/변경 목록/취약점/백업/예상 영향 확인. PostgreSQL `pg_dump` 및 미디어/설정 백업, 복원 시험. 신규 서비스만 대상으로 함.
3. 승인된 Compose 파일/프로젝트로 pull/up(실행 경로는 로컬에서 검증). DB health 후 migration 실행. liveness/readiness, 공개 홈/상세/검색/sitemap, 관리자 차단, Worker 상태 확인.
4. health 실패 시 이전 digest로 복귀(스키마 호환성 확인). DB 변경이 비호환이면 무조건 자동 복원/삭제하지 않고 stop 및 운영자 통보. 백업 복원은 명시 승인, 발행 이후 신규 데이터 손실 영향 설명.
5. 배포 후 증적: 이전/신규 SHA/digest, 실제 명령/코드, health 결과, rollback 여부, 시작/종료. 이전 운영 서비스 상태 비교(읽기 전용).

## 백업 및 장애 대응 (초기 제안)
DB/미디어/DevRunner 상태/설정 매일 백업, 암호화된 홈서버 외부 저장소 승인 후 사용. 보존 7일 일간 + 4주 주간(실제 용량 확인). 주 1회 비운영 복원 검증, RPO 24h/RTO 2h 목표(실측 필요). 디스크 80% 알림/90% 신규 생성 일시 중지, 기존 서비스 보호. OOM/정전/회선 장애 후 재시작, lease reconcile. 기존 서비스 로그/볼륨 삭제로 용량 확보 금지. 백업 암호·원격 저장소 인증은 별도 보안 절차.


## V3 제어 평면 보안 및 자체 업그레이드
Control.Web은 기본 loopback, 별도 인증 및 RBAC(owner/operator/viewer), 공개 reverse proxy 경로/컨테이너에서 접근 금지. 권한 확인 없는 팀 직접 지시 금지. 로컬 CLI 또한 OS 전용 사용자/IPC ACL로 보호하고 모든 상태 변경 감사. 지시 본문과 웹 자료를 신뢰하지 않으며 실행 명령 또는 승인으로 해석하지 않는다. 제어 API는 요청 길이, 속도, CSRF/origin, 중복 키, 세션 만료, XSS 방어. 원문 및 첨부는 비공개, 비밀 업로드 금지 및 마스킹; 외부 모델에 필요한 최소 텍스트만 전달.
자체 업그레이드 전 제어 DB 백업/복구 시험 및 호환성 확인, 신규 업무 접수는 유지하거나 명시적 maintenance/503 상태를 제공. 실행 drain 및 heartbeat 후 별도 ReleaseRunner가 승인된 digest만 교체. 새 버전 실패 시 호환 가능한 이전 버전으로 rollback, 비호환 DB는 자동 덮어쓰기 금지 및 복구 승인 요청. emergency CLI는 안정 버전에 포함하며 프로세스 재시작/중지 권한도 별도 정책에 따름.
