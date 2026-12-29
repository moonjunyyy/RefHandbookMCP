# 대화 — 사이트에서 쓰는 추론서버 (2026-12-27)

사이트의 앱 하나(`apps/inference/`, 이름 '대화', `/chat`)가 사이트가 쓰는 언어 모델과 대화하는 화면이다. 모델은
다른 호스트의 추론서버(m00nny_utils `torch/inference/server.py`, OpenAI 호환 API)에서 돈다. 화면은 셸 안의 페이지라
머리글 · 테마 · 부품 · 키가 사이트의 것이다(docs/frame.md §1.8). 화면 · 말 · 스타일 · 시험은 그 폴더에 다 있고 따로 짓고
게시한다(docs/apps.md "앱의 폴더") — `web/` 에서 나온 첫 앱이다(2026-12-28). 주소와 계정에 남은 대화는 그대로다.

## 1. 길

    브라우저 ─ /chat/api/… ─▶ nginx ─ TLS(이 호스트의 클라이언트 인증서) ─▶ 추론서버 /v1/…

| 단계 | 무엇이 |
|---|---|
| nginx | 로그인을 확인하고(auth_request), 앱의 audience `inference` 로 만든 토큰을 `X-Auth-Token` 에 싣는다(portal/site.py). `/chat/api/` 는 `/` 로 바뀌어 간다: `/chat/api/v1/models` → `/v1/models` |
| TLS | 내부 CA 로 추론서버의 인증서를 확인하고(`proxy_ssl_verify`), 이 웹서버의 인증서를 내민다. 추론서버는 CA 가 없는 쪽을 handshake 에서 거절한다 |
| 추론서버 | 토큰을 SSO 의 공개키로 확인한다(aud `inference`, iss 는 사이트의 issuer, 1분, 여유 5초). 사람 = 토큰의 sub |
| 스트리밍 | 라우트의 `stream = true`: 버퍼 없이, 읽기 360초 |

## 2. 이 호스트의 설정

추론서버가 없는 사이트도 있으므로 앱은 이 호스트가 아래 넷을 줄 때만 있다(`requires`, portal/site.py): 없으면 그 앱의
카드 · 페이지 · 라우트 · 토큰의 audience 가 모두 없다. 넷은 `site.local.toml` 의 `[site]` 에 둔다(저장소에 없는 이 호스트의 값).

| 키 | 뜻 |
|---|---|
| `inference_upstream` | `https://<추론 호스트>:<포트>` — 끝의 `/` 없이 |
| `inference_ca` | 추론서버의 인증서를 낸 내부 CA (PEM 경로) |
| `inference_cert` · `inference_key` | nginx 가 내미는 클라이언트 인증서와 키 (PEM 경로, nginx 가 읽을 수 있게) — SAN 에 이 웹서버의 principal(예: `HTTP/www.m00nny.kr@M00NNY.KR`, otherName id-pkinit-san) |

추론서버 쪽(m00nny_utils):

    python -m m00nny_utils.torch.inference.server --model <체크포인트> --kv-bytes <바이트> \
        --cert <서버 인증서> --key <키> --ca <내부 CA> \
        --audience inference --issuer https://<사이트 도메인> --sso-public-key <sso-public.pem 의 사본>

`--issuer` 는 사이트의 `sso_issuer`(기본 `https://<domain>`), 공개키는 SSO 의 `sso-public.pem` 이다 — 비밀키는 추론
호스트에 가지 않는다.

## 3. 화면

- **옆 칸**: '새 대화', 대화 목록(최근 것부터; 이름은 그 대화로 가는 링크; 오른쪽 단추 · ⋯ 메뉴: 이름 바꾸기 · 지우기).
  좁은 창(≤ 760px)에서는 대화가 먼저이고 목록은 '목록' 아래로 접힌다(노트와 같은 꼴).
- **대화**: 머리(이름 · 모델 · 설정 · ⋯), 차례들(내 말은 쓴 그대로, 모델의 말은 노트와 같은 마크다운 — HTML 없이, `$…$` 수식),
  쓰는 칸. Enter 로 보내고 Shift+Enter 로 줄을 바꾼다. 한글을 조합하는 중의 Enter 는 조합만 끝낸다. 손가락 기기에서는
  Enter 가 줄바꿈이고 '보내기' 로 보낸다.
- **답**은 오는 대로 그려진다. '멈추기'(또는 Esc)는 요청을 끊는다 — 서버는 연결이 끊기면 생성을 멈춘다 — 받은 데까지가
  '멈춤' 표시와 함께 남는다.
- **실패**: 그 차례 아래에 까닭과 '다시 시도'가 선다. 보낸 말은 남는다.
- **설정**(대화마다): 시스템 지시, 온도, top_p, 최대 토큰. 새 대화는 마지막으로 정한 설정을 받는다.
- **키**: `n` 새 대화, `/` 쓰는 칸, Esc 멈추기, `?` 키 목록.

## 4. 저장

대화는 그 사람의 것이다(협업이 아니다): 앱의 저장소(portal/apps.py, 앱 `inference`)에, 계정에 남아 어느 기기에서나 잇는다.

| 키 | 값 |
|---|---|
| `chats` | `{ list: [{ id, title, updated }] }` — 최근 것부터 |
| `c.<id>` | `{ id, title, created, updated, settings, messages: [{ role, content, at, stopped?, error? }] }` |
| `settings` | 새 대화가 받는 설정 `{ system, temperature, top_p, max_tokens }` |

페이지는 먼저 계정이 가진 키의 목록을 읽고(`store.keys()`, docs/frame.md §1.8) 거기 있는 키만 묻는다 — 첫 방문에 없는 키를
물으면 404 다. 둘 수 있는 양은 사이트가 정한다(`deploy/site.toml` 의 `[storage]`) — 넘으면 저장이 거절되고 화면이 그렇게 말한다(이 브라우저의 사본은 남는다).
서버에는 대화 전체(시스템 지시를 앞에)와 `session` = 대화 id 를 보낸다: 서버는 사람 · 대화마다 KV 캐시를 두고, 이어
쓰는 대화의 앞부분을 다시 계산하지 않는다.

## 5. 통과 조건

- `tests/portal/test_site.py`: `requires` 의 키가 없으면 그 앱이 없고 그 앱의 자리표도 채우지 않는다; 키가 있으면 앱과
  `/chat/api/` 의 위치가 있고, 거기에 토큰(audience `inference`), `proxy_ssl_*` 지시, 스트리밍 지시가 있다; 잘못된 `requires` 는 거절된다.
- `apps/inference/e2e/chat.js`(모의 사이트, `site.js` 의 모의 추론서버): 빈 계정의 /chat, 보내기와 그려진 답(마크다운), 대화가 저장소에 남고 주소가
  `/chat/<id>`, 다음 요청에 앞의 차례와 `session`, 새 대화와 목록의 링크, 설정이 요청에 실림, 멈추기, 서버가 닿지 않을 때의
  까닭과 다시 시도, 이름 바꾸기와 지우기, 한글 조합 중의 Enter, 폰 폭의 '목록', 긴 대화에서 보낸 자리로 따라가기, 대화 사이를 오갈 때 앱의 스타일이 벗겨지지 않음 — 그리고 `web/e2e` 의 모든 페이지의 폭 · 배치 · 링크 검사에 /chat 이 든다.

## 6. 하지 않은 것

- 실제 nginx 와 추론서버 사이의 연결(검사는 모의 업스트림이다) — 배포 뒤 확인한다.
- 대화마다 어댑터 · prompt 고르기: 서버에는 `adapter` 확장이 있지만 화면에는 아직 없다.

## 7. 공지 초안 (다음 판)

> **대화 — 사이트의 언어 모델과 이야기하기**
>
> 앱 가게에 '대화'가 생겼습니다(이 사이트에 추론서버가 연결된 경우). 켜면 머리글에서 열립니다. 답은 쓰이는 대로
> 보이고, 언제든 '멈추기'로 끊을 수 있습니다. 대화와 그 설정(시스템 지시 · 온도 · 최대 길이)은 계정에 남아 다른 기기에서도
> 이어 씁니다. Enter 로 보내고, 줄을 바꾸려면 Shift+Enter 를 누르세요.
