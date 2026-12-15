# TipPick

생활 속 문제를 바로 해결할 수 있는 팁을 모아 보여주는 콘텐츠 운영 플랫폼입니다.

TipPick은 단순한 블로그 화면을 넘어, 콘텐츠 요청을 접수하고 자료 수집·작성·검수·이미지 처리·발행까지 하나의 흐름으로 관리할 수 있도록 설계했습니다. 작은 팀이 반복적인 콘텐츠 운영을 안정적으로 이어갈 수 있도록 상태 보존, 재시작, 비용 상한, 독립 검수, 공개 게이트를 기본으로 둡니다.

## 포트폴리오에서 볼 수 있는 것

- Python 표준 라이브러리 중심의 Control.Web과 Blog.Web
- 자연어 업무 지시를 PM 중심의 단계별 작업으로 분리하는 오케스트레이션
- 팀별 메시지·작업 상태·사용량 영수증을 저장하는 SQLite 기반 상태 관리
- 생활·PC·모바일 콘텐츠를 위한 자료 수집, 작성, 사실 검토, 이미지 QA, 발행 흐름
- 안전한 Markdown 렌더링과 반응형 이미지 처리
- 실패한 작업의 증적을 보존하고 재시작 시 중복 처리를 막는 복구 설계
- `unittest` 기반의 회귀 테스트와 운영 예시 설정

## 실행

```bash
python3 -m unittest discover -s tests -q
python3 -m compileall -q src tests
python3 -m src.control.cli --db work/runtime/control.sqlite3 --host 127.0.0.1 --port 8731 serve
python3 -m src.blog.cli --db work/runtime/blog.sqlite3 --host 127.0.0.1 --port 8732 --base-path /blog
```

관리 화면은 `http://127.0.0.1:8731/`, 블로그는 `http://127.0.0.1:8732/blog/`에서 확인할 수 있습니다.

채팅 인스턴스 전환 계약은 `src/execution/`과 `src/chat_bridge/`에 격리되어 있습니다. 현재 bridge URL·로그인·모델 식별·첨부 회수의 live 증거가 없으면 `chat_web`은 `UNAVAILABLE`로 남고 기존 CLI로 자동 우회하지 않습니다. 상태는 관리 API의 `/control/providers`, 안전한 사전 점검은 다음 명령으로 확인합니다.

```bash
python3 tools/chat_bridge_probe.py --profile-dir work/runtime/chat-profile
```

## 프로젝트 구조

| 경로 | 내용 |
| --- | --- |
| `src/control/` | 업무 지시 접수, 상태 저장, 관리 화면, 실행기 |
| `src/content/` | 자료 수집, 콘텐츠 DAG, 이미지 스튜디오, 검수 흐름 |
| `src/blog/` | SQLite 저장소, 안전한 Markdown 렌더링, Blog.Web |
| `tests/` | API·콘텐츠·이미지·렌더링·복구 회귀 테스트 |
| `docs/` | 제품, 아키텍처, 운영, 보안, 팀 통신 설계 |
| `schemas/` | 작업 결과와 팀 메시지 계약 |
| `ops/` | 로컬 서비스와 reverse proxy 설정 예시 |
| `config/` | 운영 정책 예시와 모델·비용 게이트 |

## 설계 원칙

1. 완료는 모델의 말이 아니라 테스트와 저장된 실행 증적으로 판단합니다.
2. 미확정 사용량·권한·라이선스·비용은 추측하지 않고 안전하게 보류합니다.
3. 제3자 글과 이미지를 그대로 복제하지 않고, 사용 권한이 확인된 자료나 자체 제작 자산만 공개합니다.
4. 공개 서비스와 관리 서비스를 분리하고, 기존 서비스에 영향을 주지 않는 격리된 실행을 우선합니다.
5. 자동화에는 작업량·시간·비용 상한을 둡니다.

## 현재 범위

이 저장소는 홈서버에서 실행할 수 있는 포트폴리오용 구현과 설계 예시를 담습니다. 실제 배포 환경의 도메인, 인증서, 비밀값, 개인 데이터, 운영 DB는 포함하지 않습니다. 운영에 적용할 때는 `config/policy.example.json`과 `docs/06_SECURITY_DEPLOY.md`를 검토하고 별도 비밀 주입 방식을 사용해야 합니다.

## License

MIT License. 자세한 내용은 [LICENSE](LICENSE)를 참고하세요.
