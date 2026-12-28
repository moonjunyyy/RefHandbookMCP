# 글타래

소설 창작용 무작위 한국어 키워드 생성기와 집필 메모. 수식어·명사·동사 어휘 풀(약 5천 개, 사물·인물·공간·주제
네 영역)에서 "오래된 은시계", "은시계를 불태우다" 같은 구절을 뽑고, 쉼표 목록으로 복사하거나 세트로 저장합니다.

- 사이트의 앱입니다(`/apps/wordgen/`): `src/page.tsx` 의 모듈을 사이트의 셸이 그립니다(저장소 뿌리의 `docs/frame.md` §1.8).
  머리글 · 모양 · 부품 · 알림 · 대화상자는 사이트의 것이고, 앱은 어휘와 그것으로 하는 일만 가집니다.
- 저장한 세트, 집필 메모, 직접 추가한 단어는 **계정에** 남아 어느 기기에서나 같습니다(셸이 주는 `ctx.store`). 저장이
  실패하면 이 브라우저에 그 계정의 사본이 남습니다. 계정과 이어지지 않은 예전 브라우저 자료는 물어본 뒤에만
  가져옵니다 (`src/lib/legacy.ts`).

## 개발

```sh
npm ci           # 저장소의 뿌리에서: 작업 공간 하나로 받는다
npm run dev      # http://localhost:8180/apps/wordgen/ (이 저장소의 프레임, 로그인하지 않은 상태: 브라우저 저장)
npm test         # 생성기·저장 테스트
npm run build    # dist/app.js(셸이 부르는 모듈), dist/app.css, dist/index.html(제 문서)
```

## 사이트에 올리기

`npm run build` 뒤 `sudo deploy/install.sh` 가 다른 것과 함께 올립니다(`deploy/site.toml` 의 `build`). 이 앱만 올리려면:

```sh
sudo deploy/install.sh --app wordgen apps/WordGenerator/dist
```

## 구조

- `src/data/lexicon/` 어휘 풀 (수식어·명사·동사, 영역별)
- `src/utils/wordPoolManager.ts` 풀과 사용자 단어 (중복 없이), `generator.ts` 구절 합성, `grammar.ts` 조사
- `src/components/` 화면(사이트의 부품으로), `public/app.css` 앱에만 있는 표시
- `src/lib/legacy.ts` 예전 브라우저 자료
