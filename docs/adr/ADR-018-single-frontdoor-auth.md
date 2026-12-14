# ADR-018: Control.Web 단일 인증 경계

- 상태: Accepted
- 일자: 2026-12-10 KST

## 결정

외부 Control.Web의 인증은 기존 Nginx HTTPS Basic Auth 한 단계만 사용한다. Control.Web 화면의 `CONTROL_AUTH_TOKEN` 입력창, 브라우저 localStorage 토큰, API Bearer 검사는 제거한다.

Control.Web은 `127.0.0.1:8731`에만 바인딩되고, 외부 `/control/` 경로는 Nginx가 Basic Auth로 보호하므로 외부 공개 경계는 Nginx에 둔다. 로컬 관리 CLI도 별도 토큰 파일 없이 loopback API를 호출한다.

## 이유와 범위

- 사용자가 외부 로그인 한 번으로 관리 화면을 사용해야 한다.
- 이중 인증 UI가 외부 Basic Auth와 중복되어 접속을 막고 있었다.
- Nginx의 기존 `/control/` Basic Auth와 HTTPS 경로는 유지한다.
- API를 외부에 직접 노출하지 않도록 Control.Web loopback 바인딩은 유지한다.

## 검증

- 화면에 접속 인증/CONTROL_AUTH_TOKEN/localStorage가 없음
- loopback `/control/health`가 별도 Bearer 없이 응답
- Nginx 앞단 Basic Auth는 별도 증적에서 인증 HTTP 200 확인
