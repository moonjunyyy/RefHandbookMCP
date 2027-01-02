# 앱을 선언하는 법

사이트의 앱은 파일 하나로 선언한다. 앱의 폴더에 `app.toml` 을 두고, `deploy/site.toml` 의 목록에 이름을 올린 뒤 `sudo deploy/install.sh` 를 돌린다.

| 파일 | 말하는 것 |
|---|---|
| `deploy/site.toml` | 어떤 앱이 있고(순서가 곧 메뉴의 순서), 어디서 오는가 |
| `<앱의 폴더>/app.toml` | 앱 하나: 화면, 서버, 위젯, 경로, 그리고 언어마다의 말 |
| `deploy/look.toml` | 설정의 '모양'에서 고를 수 있는 색, 글꼴, 모서리, 크기 |
| `deploy/site.local.toml` | 이 호스트만의 값. 저장소에 없고, `[site]`, `[source]`, `[storage]` 를 덮어쓴다 |

읽는 코드는 `src/portal/declared.py`, 값을 검사하는 코드는 `src/portal/site.py` 다. 모르는 칸이나 선언하지 않은 것에 붙은 말은 거절하므로, 오타는 설치 전에 드러난다. `sudo deploy/install.sh --check` 는 아무것도 바꾸지 않고 읽은 결과를 보여 준다.

## 가장 작은 앱

```toml
# 실험 일지 — 오늘 한 실험을 적는다.
id      = "lablog"
icon    = "🧪"
tags    = ["연구"]
storage = true          # 사람마다의 저장소
module  = "app.js"      # 화면을 그리는 모듈
build   = "dist"        # 빌드가 있는 곳. 이 폴더에서 시작한다

[ko]
title       = "실험 일지"
description = "오늘 한 실험을 한 줄씩"
about       = "실험을 날짜마다 적습니다. 적은 것은 계정에 남습니다."

[en]
title       = "Lab log"
description = "Today's experiments, a line each"
about       = "Write down experiments by day. What you write stays with your account."
```

이 앱은 `/apps/lablog/` 에서 열린다. 짓고 게시하는 법은 아래 "앱의 폴더"에, 화면의 규약(모듈이 받는 것)은 `docs/frame.md` §1.8 에, 사이트에서 가져다 쓰는 것(프레임, 파일 보기 같은 공유 모듈)은 §1.10 에 있다.

## 앱이 어디서 오는가

`apps` 에 적힌 이름은 `apps/<이름>/` 에서 찾는다. 다른 곳에 있으면 `[source]` 에 적는다.

```toml
apps = ["calendar", "eq-sandbox", "lablog"]

[source]
eq-sandbox = { path = "../equation-sandbox" }                          # 폴더. 이 저장소에서 시작한다
lablog     = { git = "https://github.com/me/lablog", rev = "v1.2" }    # 저장소와, 태그나 커밋
```

- **폴더**는 그 자리에서 읽는다. 상대 경로로 적으면 호스트와 샌드박스처럼 뿌리가 다른 곳에서도 같은 폴더를 가리킨다.
- **저장소**는 설치기가 `rev` 의 것을 `/opt/<이름>-site-apps/<앱>` 에 받는다. `rev` 가 바뀌면 전의 빌드를 지운다. 빌드는 하지 않는다: 빌드가 없으면 설치기가 칠 명령을 알려 주고, 그때까지는 이미 게시된 것이 그대로 열린다.
- **이 호스트에서만 다른 곳**이면 `site.local.toml` 의 `[source]` 에 적는다.
- 목록에 있는 앱이 그 자리에 없으면 설치기는 아무것도 건드리지 않고 멈춘다. 그대로 가면 앱이 말없이 사라지기 때문이다.

## 앱의 폴더

이 저장소의 앱은 `apps/<id>/` 한 곳에 다 있다. 위젯과 부품까지 있는 본보기는 할 일(`apps/todo/`), 저장소를 쓰는 본보기는 대화(`apps/inference/`)다.

| 자리 | 무엇 |
|---|---|
| `app.toml` | 선언. `module = "app.js"`, `build = "dist"` |
| `package.json` | 이름과 `"build": "node ../../web/app.mjs"` 한 줄. 의존하는 패키지가 있으면 여기에 적는다 |
| `tsconfig.json` | `{ "extends": "../../web/tsconfig.json", "include": ["src", "../*/src/parts.ts"] }` — 프레임과 공유 모듈의 타입, 다른 앱이 빌려주는 것의 타입이 따라온다 |
| `src/app.ts` | 화면. 짓고 나면 `dist/app.js` |
| `src/widgets.ts`, `src/parts.ts` | 있으면 홈의 위젯(`widgets = "widgets.js"`)과 다른 앱에게 주는 부품(`provides = "parts.js"`) |
| `src/i18n/index.ts`, `src/i18n/en.ts` | 앱의 말. 한국어가 원문이고 영어는 읽는 사람만 받는다 |
| `src/*.css` | 앱만의 스타일. 그것을 입는 모듈이 `export const styles = wears(new URL('./app.css', import.meta.url))` 로 말한다(`docs/frame.md` §1.8). 남의 페이지와 홈에 그려지는 것은 `parts.css` · `widgets.css` 로 갈라, 거기서 제 페이지의 것까지 받지 않게 한다. 색과 길이는 사이트의 토큰으로만 적는다 |
| `src/lib/` | 여러 화면이 함께 쓰는 것이 있으면 |
| `e2e/*.js` | 화면 시험. `web/e2e/kit.js` 의 `run` 위에 쓰고, `web/e2e/run.sh` 가 찾아, 고친 것이 닿는 것만 돌린다(`docs/tests.md`) |
| `e2e/site.js` | 시험의 모의 사이트(`web/e2e/mock.js`)가 이 앱의 서비스 대신 할 답과 그 상태(`mock.of('todo')`), 폭 · 배치를 재는 시험이 열어 볼 페이지. 서비스가 다른 앱의 것이면 답은 거기에 있다: 할 일은 캘린더의, 파일은 노트의 서비스다 |

```sh
npm run build -w apps/inference                              # 이 앱만 짓는다. 뿌리의 npm run build 는 모두
sudo deploy/install.sh --app inference apps/inference/dist   # 이 앱만 게시한다. 서비스는 그대로 돈다
sudo deploy/install.sh --back inference                      # 직전 게시로 되돌린다. 한 번 더 치면 다시 앞으로
```

- 앱은 제 주소를 모른다. 제 파일은 `import.meta.url` 로, 저장소는 `ctx.store` 로 찾는다. 폴더 밖의 파일은 부르지 않는다: 프레임과 공유 모듈은 주소로, 다른 앱의 것은 이름으로 청한다.
- 설치기는 지금 게시된 것과 같은 빌드를 다시 게시하지 않는다. 그래서 "직전 게시"는 늘 마지막으로 바뀌기 전의 것이다.
- 사이트에 없는 이름이나 모듈을 부르는 빌드는 게시하지 않고 무엇이 없는지 말한다. 새 프레임에 기대는 앱이면 사이트를 먼저 설치한다.
- 사이트와 앱은 같은 설치에서 함께 짓는다. 사이트는 지었는데 이 저장소의 앱 하나가 지어지지 않았으면, 설치기는 아무것도 건드리지 않고 그렇다고 말한다: 그대로 가면 그 앱의 주소에 답할 것이 없다.
- 되돌린 뒤 설치를 다시 돌리면 `dist` 에 있는 것이 게시된다. 되돌린 채로 두려면 고친 것을 지은 뒤에 설치한다.
- 빌드 도구가 따로 필요하면(글타래는 React 를 쓴다) `package.json` 의 `build` 가 제 것을 부르면 된다. 지켜야 하는 것은 `app.toml` 이 적은 모듈이 나오는 것뿐이다.

## 설치 없이 내는 앱

화면과 위젯, 사람마다의 저장소만으로 되는 앱은 설치하지 않아도 선다. 누구나 **앱 › 낸 앱**(`/apps/offers`)에서 앱의 폴더를 내고, 관리자가 승인하면 모두의 앱 목록에 선다. 담는 곳은 `src/portal/shelf.py`(앱 저장소의 서비스), 화면은 `web/src/pages/offers.ts` 다.

```
draft ── 내기 ──► offered ── 관리자 ──► on   (쓰던 판은 kept: 한 번에 되돌린다)
                                  └──► refused (까닭과 함께)
```

**내는 것**은 위의 `app.toml` 과 `build` 가 가리키는 폴더의 파일이다. 도구로 짓지 않아도 된다: `build` 를 적지 않으면 `app.toml` 옆의 파일이 그대로 앱이다.

```js
// app.js — 실험 일지의 전부
import { h, pageHead, replace, section } from '/auth/static/site.js';
export default async (host, ctx) => {
  const days = (await ctx.store.get('days')) ?? [];
  const text = h('input', { type: 'text', 'aria-label': '오늘 한 실험' });
  replace(host, pageHead('실험 일지'), section('', text, h('ul', null, days.map(d => h('li', null, d)))));
  text.addEventListener('change', async () => { await ctx.store.put('days', [text.value, ...days]); ctx.go(ctx.path); });
};
```

페이지와 목록의 머리, 몇 개인지, 때와 크기는 부품이 그린다: `pageHead(이름, 쪽들, 보기, {tools, up, says})`, `section({name, n, tools}, …)`, `when(초)`, `size(바이트)`. 그러면 이 사이트의 다른 앱과 같은 자리에 같은 모습으로 선다(`frame.md` §1.7 R22–R30).

폴더는 컴퓨터에서 고르거나 끌어다 놓고, 모델이 샌드박스에서 지은 것이면 그 경로를 적는다. `/apps/offers?from=/work/lablog` 는 그 폴더를 읽어 둔 화면을 연다.

**적을 수 있는 칸**은 `id` `icon` `tags` `module` `build` `widgets` `[widget]` `[ask]` `[kind]` `provides` `storage` 와 언어마다의 말이다. `[route]`, `groups`, `pages`, 서비스처럼 nginx 나 로그인이 알아야 하는 것은 설치하는 앱의 것이라 거절한다. 저장소는 사이트가 주는 만큼까지이고, 파일은 하나에 4 MB, 한 판에 32 MB와 400개, 한 사람이 앱 30개까지다. 사이트에 없는 모듈이나 이름을 부르는 판은 내는 자리에서 무엇이 없는지 말한다.

**승인이 하는 일.** 앱의 코드는 여는 사람의 권한으로 돈다. 브라우저 안에는 그것을 막을 자리가 없으므로 승인이 유일한 문이고, 화면은 그 판단에 쓰도록 되어 있다.

- 코드에 적힌 사이트의 API(어느 앱의 것인지), 사이트 밖의 주소, 글자를 코드로 실행하는 파일. 적힌 글자에서 읽은 것이라, 조각을 이어 만든 주소는 보이지 않는다.
- 쓰는 중인 판과 견주어 바뀐 파일, 새 파일, 없어진 파일, `app.toml` 의 앞뒤.
- 써 보기: `/apps/<id>/~<n>/`. 낸 사람과 관리자만 열린다. 낸 사람이 아니면 코드가 돌기 전에 한 번 묻는다. 주소를 받아 누르는 것만으로 남의 코드가 관리자의 권한으로 돌지 않게 하려는 것이다.
- 승인과 돌려보내기는 `/apps/site/api/v1/decisions/` 로 가고, 기억된 기기에서는 비밀번호를 다시 묻는다(`fresh`). 본 뒤에 새 판이 들어왔으면 승인되지 않는다.

**설치한 앱과의 관계.** nginx 에는 `/apps/` 하나만 더해지고, 설치한 앱의 주소는 그보다 길어서 늘 이긴다. 낸 앱의 이름으로 앱을 설치하면 설치한 것이 서고 낸 것은 비켜선다. 프레임은 `/auth/api/v1/me` 의 카드와 `/apps/site/api/v1/shelf` 의 카드를 합쳐 읽고, 그다음부터는 둘을 가리지 않는다. 내린 앱에 사람들이 남긴 것은 지우지 않으므로 같은 이름으로 다시 서면 이어진다.

## 모델이 앱을 다루는 길

MCP로 이어진 모델은 두 도구로 모든 앱을 다룬다. 앱이 늘어도 도구는 늘지 않는다.

| 도구 | 하는 일 |
|---|---|
| `app_read(what, part)` | `<종류>`(그것이 무엇이고 어떤 칸이 있는지) · `<종류>?<물을 것>`(목록: `task?list=every`) · `<종류>:<id>`(하나와 그 판) · `app`(앱 목록과 내가 낸 앱) · `app:<id>` · `store:<앱>`(그 앱이 나를 위해 둔 이름들) · `store:<앱>/<키>`(값과 판) · `act:<id>`(기다리던 일이 어떻게 되었나). 긴 답은 나뉘어 오고, 몇째인지는 `part` 로 말한다 |
| `app_write(what, …)` | `<종류>` 와 `value`(새로 더하기, 목록을 주면 여럿) · `<종류>:<id>` 와 `value`, `rev`(바뀌는 칸만) 또는 `remove`, `rev` · `app` 과 `folder`(샌드박스에서 지은 앱 내기) · `app:<id>` 와 `remove`(낸 앱 거두기) · `store:<앱>/<키>` 와 `value`, `rev`(값 바꾸기, 지우기) |

앞의 낱말은 **종류**다. `app` 과 `store` 는 어느 사이트에나 있고(`src/refhandbook/acts.py` 의 `KINDS`), 나머지는 앱이 선언한다. 지금은 일정(`event`), 할 일(`task`), 노트(`note`)다. 종류를 하나 더 여는 데에는 도구도 핸드북의 코드도 고치지 않는다.

```toml
# apps/todo/app.toml
[kind]
task = { href = "/todo?t={id}", api = "/calendar/api/v1/tasks" }   # api: 모델도 다룰 수 있다

[ko.kind.task]
title = "할 일"

[ko.kind.task.fields]        # 승인 화면이 하려는 일을 이 말로 보인다
text  = "할 일"
due   = "기한"
state = { label = "상태", doing = "하는 중" }   # 값에도 말이 있으면
```

`api` 는 그 종류를 답하는 서비스의 주소다. 어느 서비스인지는 따로 적지 않는다. 그 주소를 받는 경로에서 나오고, 로그인이 필요한 경로가 아니면 설치 전에 거절된다. 서비스는 그 주소에서 어느 종류든 같은 길로 답한다(`src/portal/things.py`).

| 부르는 것 | 답 |
|---|---|
| `OPTIONS <api>` | 그것이 무엇인지: 칸, 고를 수 있는 값, 목록을 묻는 법. 모델에게 그대로 전해진다 |
| `GET <api>?…` · `GET <api>/<id>` | 목록 · 하나와 그 판(ETag) |
| `POST <api>` · `PATCH <api>/<id>` · `DELETE <api>/<id>` | 더하기 · 바뀌는 칸 · 지우기. 뒤의 둘은 읽은 판(`If-Match`)을 말해야 한다 |
| 위의 셋에 `?try=1` | 하는 것처럼 모두 살피고 아무것도 하지 않는다. 필요한 허락과 바뀌기 전 · 뒤가 온다 |

`?try=1` 덕분에 틀린 값은 사람에게 묻기 전에 드러나고, 승인 화면은 서비스가 말한 전과 뒤를 보인다. 노트의 글처럼 긴 것은 바뀌는 줄만 곁의 두 줄과 함께 보인다. 서비스의 다른 주소는 전처럼 닫혀 있다. 캘린더라면 구독 주소, 기기 비밀번호, 캘린더 자체를 만들고 지우는 일이 그렇고, 노트라면 볼트의 등록과 해제, 옮기기, 올리기가 그렇다.

**파일이기도 한 것.** 노트는 볼트 폴더의 파일이라, 그 폴더를 붙인 샌드박스의 컨테이너에서는 모델이 명령으로도 읽고 쓴다. 이 길은 막지 않는다. 사람이 허락하거나 거두는 것의 하나로 둔다. 그런 종류의 서비스는 `OPTIONS` 의 답에 폴더들(`folders`)을 적고, **앱 맡기기**는 그 폴더에 닿는 컨테이너를 아래에 모아 쓰기인지 읽기만인지를 고르게 한다. 이 길의 쓰기는 앱마다의 답과 따로이고, 하나하나 묻지 않는다.

**누가 어디까지.** 사람마다, 앱마다, 일마다 고른다. 일은 읽기 · 쓰기 · 지우기 · 함께 쓰는 것 넷이고, 답은 끔(`no`) · 물어보고(`ask`) · 바로(`yes`) 셋이다(읽기에는 `ask` 가 없다). 함께 쓰는 것(`share`)은 혼자 서지 않는다. 프로젝트의 일정이나 할 일처럼 남에게도 보이는 것을 쓰거나 지울 때 그 일과 함께 보고, 둘 가운데 더 좁은 답을 따른다. 내 것은 바로 쓰게 하면서 프로젝트의 것은 물어보게 할 수 있다. 고르는 자리는 **승인 › 앱 맡기기**(`/approvals/apps`)뿐이고, 비밀번호를 확인한 세션에서만 바뀐다. 아무도 고르지 않은 것은 사이트의 처음 값을 따른다.

```toml
# deploy/site.toml
[acting]
read   = "yes"
write  = "ask"
remove = "ask"
share  = "ask"
```

적지 않은 것은 `no` 다. 표가 없으면 이 사이트에서는 모델이 앱에 손대지 못한다.

**물어보고**이면 도구는 기다리지 않고 `act:<id>` 를 돌려준다. 하려던 일은 승인 화면에 바뀌기 전과 뒤로 서고, 단추는 이번만 · 이 앱은 앞으로 바로 · 거절이다. 승인하는 순간에 한 번 더 견준다. 보여 준 뒤에 폴더의 파일이나 값, 일정이 바뀌었으면 하지 않고 다시 물으라고 한다.

**지키는 것은 로그인 서비스다.** 도구나 화면이 아니라 토큰이 문이다(`src/portal/acting.py`, RFC 8693 토큰 교환).

1. 핸드북이 제 키로 "이 사람을 위해"라고 서명해 `/auth/exchange` 에 낸다. 키는 설치기가 만든다(`handbook-signing.pem`). 핸드북만 읽고, 로그인 서비스에는 공개 키만 있다.
2. 로그인 서비스가 그 사람의 선택을 본다. `no` 면 `access_denied`, `ask` 면 `interaction_required`. `ask` 는 승인을 누른 브라우저의 토큰(그 세션에서 비밀번호를 확인한 것)이 함께 와야 지난다.
3. 나오는 토큰에는 누가 대신하는지(`act`), 일(`scope`: `write` 또는 `write share`), 앱(`app`)이 적혀 있고, 그 일과 그 앱에만 통한다. 남에게 보이는 것인지는 서비스가 안다. `share` 가 없는 토큰으로 프로젝트의 것을 고치면 서비스가 거절한다. 서비스는 제 코드에 그렇게 적은 자리에서만 이런 토큰을 받는다(`tokens.verify`). 적지 않은 서비스는 모두 거절하므로, 새 서비스는 열기 전까지 닫혀 있다.

관리자의 모델도 관리자가 아니다. 낸 앱을 승인하거나 남이 낸 것을 보는 일은 이 토큰으로 되지 않는다.

**판.** 저장소의 값과 앱의 것 하나하나에는 판(ETag)이 있다. 모델은 읽은 판을 말해야 쓸 수 있고(말하지 않으면 428), 그사이 바뀌었으면 거절된다(412). 사람이 쓰는 화면은 말하지 않아도 된다.

## 칸

### 앱

| 칸 | 뜻 |
|---|---|
| `id` | 이름. `site.toml` 의 목록과 같아야 한다 |
| `icon`, `tags` | 이모지나 한두 글자, 태그는 연구 · 글쓰기 · AI · 도구 · 일정 · 자료 가운데서 |
| `module` | 화면을 그리는 ES 모듈. 제 빌드 안의 경로이거나 `/` 로 시작하는 주소 |
| `pages` | 그 모듈이 그리는 주소. `/` 로 끝나면 그 아래 전부. 빌드가 있는 앱은 적지 않으면 `/apps/<id>/` |
| `build` | 빌드가 있는 폴더. 있으면 사이트가 그 파일을 `/apps/<id>/` 에 낸다. `module` 이 적은 파일이 그 안에 있어야 게시된다 |
| `storage` | `true` 면 사람마다의 JSON 저장소를 `/apps/<id>/api/` 에 받는다. 둘 수 있는 양은 아래 "저장소의 양" |
| `values` | 모듈이 이름으로 읽는 수와 말. 아래 "모듈이 읽는 값" |
| `service` | 이 앱의 서버인 사이트의 서비스(`portal`, `calendar`, `vault`, `mail`, `handbook`, `apps`). 토큰은 앱의 `id` 앞으로 나온다 |
| `upstream`, `audience` | 서비스가 사이트의 것이 아니거나, 토큰의 주인이 `id` 와 다를 때 |
| `default` | `true` 면 새 계정에서 켜진 채로 시작한다 |
| `optional` | `false` 면 끌 수 없고 앱 가게에 서지 않는다 |
| `card` | `false` 면 카드가 없다 |
| `groups` | 볼 수 있는 그룹. 서버는 서버대로 확인한다 |
| `requires` | 이 호스트가 주어야 하는 `[site]` 의 값. 하나라도 없으면 앱이 없는 것과 같다 |
| `public` | `true` 면 파일을 로그인 없이 낸다 |
| `provides` | 다른 앱이 빌려 쓰는 부품의 모듈. 아래 "다른 앱에게 주는 것" |
| `reports` | 불편을 알리는 곳 `{ post, page }` |
| `open` | `true` 면 같은 빌드를 공개 호스트에도 내어 로그인하지 않은 사람이 쓴다(`docs/blog.md`) |
| `opens` | 글에 붙은 파일 가운데 이 앱이 여는 것: 파일 이름의 끝 → 여는 주소. `{file}` 에 파일의 주소가 들어간다 |
| `host` | 공개 호스트의 이름. 그 호스트의 모든 주소를 이 앱의 서비스가 답한다. 사이트에 하나이고, 블로그의 것이다 |

### 저장소의 양: `[storage]`

한 사람이 앱마다 둘 수 있는 항목의 수(`items`)와 항목 하나의 크기(`size`)다. 사이트의 값은 `deploy/site.toml` 에 한 번 적고, 다르게 할 앱만 제 파일에 적는다. 적은 칸만 바뀐다.

```toml
# deploy/site.toml
[storage]
items = 10000
size  = "1m"
```

```toml
# 앱의 app.toml
storage = { items = 50000 }
```

코드에는 대신할 값이 없다. 어디에도 적지 않으면 설치 전에 멈춘다. `size` 는 앱 저장소의 nginx 경로에 그대로 들어가고, 사이트와 앞단 라우터의 한도는 모든 경로 가운데 가장 큰 것을 따른다. 라우터의 설정은 설치기가 만들어 주지만 옮기는 것은 관리자다.

### 모듈이 읽는 값: `[values]`

모듈이 코드에 적었을 수와 말 — 간격, 몇 개, 하는지 마는지 — 은 app.toml 에 이름으로 적고, 모듈은 `ctx.values` 에서
그 이름으로 읽는다(docs/frame.md). 셸이 받는 `/auth/api/v1/me` 의 `pages` 에서 그 앱의 것에 `values` 로 실린다.

```toml
[values]
look     = 1.0    # 초
files    = 8
thinking = true
```

이름은 영문 소문자 · 숫자 · `_`, 값은 수 · 글 · 참거짓 하나다. 그렇지 않으면 설치 전에 멈춘다. 어떤 이름이 있어야
하는지는 그 모듈이 안다: 모듈은 없는 값을 대신할 값을 갖지 않고, 없으면 그 이름을 말하며 멈춘다(대화: `apps/inference`).

### 말: `[ko]`, `[en]`

`title`(이름), `description`(한 줄), `about`(두세 문장), `menu`. 다른 언어에 없는 말은 한국어로 보인다. 모든 언어에서 같은 이름이면 파일의 맨 위에 `title = "MCP"` 처럼 한 번만 적는다.

아래의 링크, 위젯, 고르는 것의 말도 언어 아래에 이름으로 모은다: `[ko.link]`, `[ko.widget]`, `[ko.ask]`, `[ko.connect]`.

### 링크: `[link]`

```toml
[link]
graph = "/handbook"
users = { href = "/account/admin/users", groups = ["admin"] }   # 이 그룹에만 보인다

[ko.link]
graph = "지식 그래프"
users = "사용자 관리"
```

적은 순서로 선다. 화면이 하나뿐인 앱은 적지 않는다: 앱의 이름으로 첫 주소를 연다.

### 홈의 위젯: `[widget]`, `[ask]`

```toml
widgets = "widgets.js"                         # 위젯을 그리는 모듈

[widget]
upcoming = { size = "1x2", ask = ["days", "calendar"] }

[ask]                                          # 위젯을 놓을 때 고르는 것
days     = { choices = ["3", "7", "14"], default = "7" }
calendar = { from = { path = "/calendar/api/v1/calendars", list = "calendars", value = "id", label = "name" } }

[ko.widget]
upcoming = { title = "다가오는 일", description = "앞으로 7일의 일정" }

[ko.ask]
days     = { label = "기간", choices = { 3 = "3일", 7 = "7일", 14 = "14일" } }
calendar = { label = "캘린더", all = "모든 캘린더" }
```

`size` 는 `icon` 이거나 `1x1` 에서 `4x4` 까지의 칸(가로 x 세로)이고, 적지 않으면 `1x1` 이다. `from` 은 그 사람의 것 가운데서 고르게 하고, `all` 은 거르지 않을 때의 말이다. 다른 앱에서 옮겨 온 위젯은 `was = "calendar/tasks"` 로 전의 자리를 잇는다.

### 다른 앱에게 주는 것: `[kind]`, `provides`

```toml
provides = "parts.js"   # 다른 앱이 빌려 쓰는 부품

[kind]
project = "/projects/{id}"
person  = { href = "@@portal_root@@/admin/users/{id}", groups = ["@@admin_group@@"] }   # 이 그룹에만 링크다
```

`api` 와 `[ko.kind.<이름>]` 은 모델도 다루는 종류에 적는다(위 "모델이 앱을 다루는 길"). 읽을 수만 있는 종류는 `only = "read"` 라고 적는다(메일). 그러면 도구가 쓰는 법을 말하지 않고, "앱 맡기기"에는 읽기만 선다.

다른 앱은 이 앱의 주소를 적지 않고 `ref('project', 'lab')` 처럼 종류로 묻는다(`docs/frame.md` §1.9). `{id}` 는 그것의 이름이 들어갈 자리이고, 없어도 된다. 주소는 이 앱의 `pages` 안이어야 하고, 한 종류는 한 앱의 것이다. 둘 다 설치 전에 확인한다. 짧은 이름은 이 저장소의 앱의 것이고, `[source]` 에서 온 앱의 종류에는 앱의 이름이 앞에 붙는다: `lablog` 가 적은 `entry` 는 밖에서 `lablog.entry` 다. 그래서 나중에 온 앱이 남의 이름을 차지하지 못한다.

`provides` 는 부품을 내는 모듈이다. 그 모듈이 내보내는 것이 다른 앱에게 약속한 것 전부이므로, 더할 수는 있어도 있는 것의 뜻은 바꾸지 않는다.

### 자리에 없을 때 알리는 것: `[notice]`

```toml
[notice]
waits  = "/approvals"                          # 이름과, 누르면 열리는 곳
alarms = { href = "/calendar", each = true }   # each: 하나하나가 따로 뜬다. 없으면 새것이 앞의 것을 대신한다

[ko.notice]
waits = { title = "답을 기다리는 것", description = "모델이 물어본 것, 앱에서 하려는 일, 요청한 실행, 넓어지는 권한과 규칙" }
```

사람이 **설정 › 알림**에서 켜고 끄는 것이 이 이름이다. 적는 것만으로는 아무것도 오지 않는다: 그 앱에 답하는 서비스가 지금 남아 있는 것을 말하면 새것만 그 사람이 켠 기기에 뜬다(`docs/notices.md`). 서비스가 없는 앱, 설치 없이 낸 앱은 적을 수 없다.

### 경로: `[route]`

서버가 받는 주소다. 흔한 꼴은 한 낱말로 적고, 다른 것만 덧붙인다.

| `as` | 뜻 | 대신하는 값 |
|---|---|---|
| `api` | 화면이 부르는 JSON. 로그인이 필요하고, 401 도 JSON 으로 답한다 | `limit = "api"`, `burst = 40`, `body = "64k"`, `signin = false` |
| `form` | 아직 계정이 없는 사람의 양식 | `auth = "public"`, `limit = "login"`, `burst = 5`, `body = "16k"` |
| `open` | 로그인 없이 연다 | `auth = "public"` |

```toml
[route]
"/calendar/api/"      = { as = "api" }
"/vault/api/"         = { as = "api", body = "5m" }
"/.well-known/caldav" = { to = "/calendar/dav/" }     # 다른 주소로 보낸다
```

| 칸 | 뜻 |
|---|---|
| `limit`, `burst` | 요청 수의 한도(`login`, `oauth`, `api`, 파일 여럿을 하나씩 보내는 `send`)와 한꺼번에 받는 수 |
| `body` | 받는 크기(`64k`, `5m`) |
| `stream` | 답을 모으지 않고 흘려보낸다 |
| `signin` | `false` 면 401 을 로그인 페이지로 보내지 않고 그대로 답한다 |
| `fresh` | 기억된 기기로 들어온 세션이면 비밀번호를 한 번 더 묻는다 |
| `match` | `exact`(그 주소만), `priority`(정규식보다 먼저). `^` 로 시작하는 주소는 정규식이다 |
| `upstream` | 앱의 것이 아닌 다른 서버 |
| `nginx` | 위로 안 되는 것의 nginx 지시문. 그대로 들어가므로 설정처럼 검토한다 |

### 연결 주소: `[connect]`

화면 대신 주소를 주는 앱의 것이다. 하나면 `connect = "https://…"`, 여럿이면 `[connect]` 에 이름마다 적고 `[ko.connect]` 에 어느 프로그램의 것인지 적는다. `{user}` 는 보는 사람의 이름이 된다.

### 자리표

`@@domain@@`, `@@portal_root@@` 처럼 적으면 이 사이트의 값이 들어간다(`src/portal/facts.py`). `[site]` 에 적은 칸도 같은 방식으로 부른다.

## 모양: `look.toml`

목록마다 첫째가 기본값이다. 글꼴은 `[font]` 에 한 번 적고 `type`(본문), `heading`(제목), `mono`(코드)가 이름으로 부른다. 색은 `[palette.<이름>]` 이 밝은 화면과 어두운 화면에서 같은 토큰을 바꾸고, 글자와 바탕의 대비 4.5:1 은 시험이 확인한다(`tests/portal/test_site.py`).

## 설치된 자리

`/etc/<이름>/` 에 같은 파일이 나란히 선다: `site.toml`, `look.toml`, `apps/<id>.toml`. 서비스는 이것을 읽는다. 고칠 때는 저장소의 파일을 고치고 설치기를 다시 돌린다.
