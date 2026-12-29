BEGIN TRANSACTION;
CREATE TABLE blobs (sha TEXT PRIMARY KEY, size INTEGER NOT NULL, data BLOB NOT NULL);
INSERT INTO "blobs" VALUES('add92daa14351452cf72962c66fe0b48c74936c1877460384f1a961288de4786',21968,X'3C21646F');
INSERT INTO "blobs" VALUES('d7ebb526da5c71c2926b5cfa724dca18fce3d7da147f7c71b71635a42d6c7ed4',44590,X'7B0A2022');
INSERT INTO "blobs" VALUES('aa264e478d7252399b9a97227dcf01ae2ddcc084e15638ba7e47661e4e83bb2e',148864,X'25504446');
INSERT INTO "blobs" VALUES('b495c4ce50943ebc8096cbc3762a87591ee4c5e65750c774371d7902d22f93dd',129641,X'3C3F786D');
INSERT INTO "blobs" VALUES('8f114de0821687a7f3e3642f128dfe6e2552bde2426855a15b5d8823bfbc2de2',136235,X'3C3F786D');
INSERT INTO "blobs" VALUES('da2174d6df1723b35d692081408d2271c23a6f8ed6108d872ed399a08416d565',168281,X'3C3F786D');
INSERT INTO "blobs" VALUES('50e561c719d249c750721c6aff14ad4b693ea773214e090806b56fb730f95a34',121470,X'52494646');
INSERT INTO "blobs" VALUES('ffe2462e5e0cecc533eec20910481497bf800862e81e77a15c6076174ca79d45',115566,X'52494646');
INSERT INTO "blobs" VALUES('3be572913749979f1e600d5b9d54a197ce99372aec243efcef06cd37ae1a60b1',39,X'3C21646F63747970652068746D6C3E3C7469746C653E313C2F7469746C653E3C703E313C2F703E');
CREATE TABLE blogs (
  owner TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, title TEXT NOT NULL, about TEXT NOT NULL DEFAULT '',
  dress TEXT NOT NULL DEFAULT '{}', created REAL NOT NULL, updated REAL NOT NULL);
INSERT INTO "blogs" VALUES('mina','mina','미나의 공책','지도와 수학','{}',1.79852348427381539e+09,1.79852348427381539e+09);
INSERT INTO "blogs" VALUES('sora','소라','소라네','','{}',1.79852348428881359e+09,1.79852348428881359e+09);
CREATE TABLE files (
  post TEXT NOT NULL REFERENCES posts(id) ON DELETE CASCADE, name TEXT NOT NULL, sha TEXT NOT NULL, PRIMARY KEY (post, name));
INSERT INTO "files" VALUES('149a03344698','conjugate.html','add92daa14351452cf72962c66fe0b48c74936c1877460384f1a961288de4786');
INSERT INTO "files" VALUES('149a03344698','phase.board.json','d7ebb526da5c71c2926b5cfa724dca18fce3d7da147f7c71b71635a42d6c7ed4');
INSERT INTO "files" VALUES('9253329f1401','duality-fourier.pdf','aa264e478d7252399b9a97227dcf01ae2ddcc084e15638ba7e47661e4e83bb2e');
INSERT INTO "files" VALUES('9253329f1401','page-1.svg','b495c4ce50943ebc8096cbc3762a87591ee4c5e65750c774371d7902d22f93dd');
INSERT INTO "files" VALUES('9253329f1401','page-2.svg','8f114de0821687a7f3e3642f128dfe6e2552bde2426855a15b5d8823bfbc2de2');
INSERT INTO "files" VALUES('9253329f1401','page-3.svg','da2174d6df1723b35d692081408d2271c23a6f8ed6108d872ed399a08416d565');
INSERT INTO "files" VALUES('eb45f54aaacd','em-1.webp','50e561c719d249c750721c6aff14ad4b693ea773214e090806b56fb730f95a34');
INSERT INTO "files" VALUES('eb45f54aaacd','em-2.webp','ffe2462e5e0cecc533eec20910481497bf800862e81e77a15c6076174ca79d45');
INSERT INTO "files" VALUES('08cb41fd746f','plane.html','3be572913749979f1e600d5b9d54a197ce99372aec243efcef06cd37ae1a60b1');
CREATE TABLE given (name TEXT PRIMARY KEY, at REAL NOT NULL);
INSERT INTO "given" VALUES('conjugate-planes',1.79852346550456404e+09);
INSERT INTO "given" VALUES('duality-fourier',1.79852346557924962e+09);
INSERT INTO "given" VALUES('field-equations',1.79852346562554383e+09);
CREATE TABLE moved (slug TEXT PRIMARY KEY, post TEXT NOT NULL REFERENCES posts(id) ON DELETE CASCADE);
CREATE TABLE named (name TEXT PRIMARY KEY, owner TEXT NOT NULL);
CREATE TABLE posts (
  id TEXT PRIMARY KEY, slug TEXT NOT NULL UNIQUE, author TEXT NOT NULL DEFAULT '', title TEXT NOT NULL,
  summary TEXT NOT NULL DEFAULT '', tags TEXT NOT NULL DEFAULT '[]', lang TEXT NOT NULL DEFAULT 'ko',
  body TEXT NOT NULL DEFAULT '', version INTEGER NOT NULL DEFAULT 1, created REAL NOT NULL, updated REAL NOT NULL,
  shown TEXT, path TEXT NOT NULL DEFAULT '', blocked TEXT NOT NULL DEFAULT '');
INSERT INTO "posts" VALUES('149a03344698','conjugate-planes','','공액 복소평면으로 읽는 회로','전압과 전류를 함께 돌리면 전류의 공액은 반대로 돈다. 둘을 곱하면 공통 위상이 사라지고 위상차만 남는다.','["회로", "복소수"]','ko','전압 $V$와 전류의 공액 $I^*$를 높이가 다른 두 복소평면에 놓았습니다. 아래의 슬라이더를 움직이면 두 화살표가 함께 바뀝니다.

![위 평면은 전압, 아래 평면은 전류의 공액입니다. 원의 반경과 화살표의 길이가 크기입니다.](conjugate.html)

## 공통 위상은 사라진다

전류의 위상을 $\theta$, 전압이 그보다 앞선 각을 $\varphi$라고 하면

$$V I^* = |V|e^{j(\theta+\varphi)}\,|I|e^{-j\theta} = |V||I|\,e^{j\varphi}$$

입니다. **공통 위상 회전**을 누르면 위 화살표와 아래 화살표가 서로 반대로 돕니다. 그동안 오른쪽의 $S$는 움직이지 않습니다. 시간의 기준을 어디에 잡아도 전력이 같은 까닭입니다.

실수부와 허수부로 나누어 써도 같습니다. $|V||I|$로 나누면 유효전력은 $\cos(\theta+\varphi)\cos\theta + \sin(\theta+\varphi)\sin\theta$이고, 여기에 덧셈정리를 쓰면 $\theta$가 없어집니다.

![1을 누르고 ''표준 무브로도 되는 것''을 펼치면 덧셈정리(Real.cos_sub)가 있습니다. ''기호·도구''의 **간단히**는 $\cos\varphi$까지 한 번에 갑니다. 고친 것은 이 브라우저에만 남습니다.](phase.board.json)

## 크기는 반경으로, 위상차는 각으로

- **전류 크기**를 바꾸면 아래 원의 반경과 $|S|$가 함께 바뀝니다. 각은 그대로입니다.
- **위상차** $\varphi$를 바꾸면 $S$의 각이 바뀝니다. $|S|$는 그대로이고, 유효전력 $P$와 무효전력 $Q$가 서로 나누는 몫이 달라집니다.
- **저항**은 $\varphi = 0^\circ$, **코일**은 $+90^\circ$, **커패시터**는 $-90^\circ$입니다. 코일과 커패시터에서는 $P$가 0이 되고 $Q$의 부호가 반대입니다.

## 다른 장에서 볼 것

| 장 | 볼 것 |
|---|---|
| 네 직사각형 | 두 복소수의 곱을 넓이 네 개로 펼칩니다. 전류를 바꾸면 넓이도 그만큼 바뀝니다. $P = ac + bd$, $Q = bc - ad$ |
| 전류와 저항 | 전압이 10 V로 고정되면 $\lvert I\rvert \times \lvert Z\rvert$의 넓이가 보존됩니다 |
| 직렬과 병렬 | 직렬은 전류를, 병렬은 전압을 공유합니다. 더해지는 것은 나머지 하나입니다 |
| 코일과 커패시터 | 같은 전류에서 두 전압이 반대 방향입니다. 에너지는 자기장과 전기장에 저장됩니다 |
| 르장드르 변환 | 같은 저항을 두 그래프로 읽습니다. 한쪽의 좌표가 다른 쪽에서는 접선의 기울기이고, 한쪽의 높이가 다른 쪽 접선의 절편입니다 |
| 푸리에 변환 | 변환과 역변환의 핵이 서로 공액이라 반대로 돕니다 |

회로의 쌍대성과 푸리에 변환은 [맞바꾸어 읽기](/duality-fourier)에서, 전기장과 자기장은 [전기장과 자기장, 그리고 필터](/field-equations)에서 이어집니다.
',1,1.79852346544084596e+09,1.79852346544084596e+09,'{"title": "공액 복소평면으로 읽는 회로", "summary": "전압과 전류를 함께 돌리면 전류의 공액은 반대로 돈다. 둘을 곱하면 공통 위상이 사라지고 위상차만 남는다.", "tags": ["회로", "복소수"], "lang": "ko", "body": "전압 $V$와 전류의 공액 $I^*$를 높이가 다른 두 복소평면에 놓았습니다. 아래의 슬라이더를 움직이면 두 화살표가 함께 바뀝니다.\n\n![위 평면은 전압, 아래 평면은 전류의 공액입니다. 원의 반경과 화살표의 길이가 크기입니다.](conjugate.html)\n\n## 공통 위상은 사라진다\n\n전류의 위상을 $\\theta$, 전압이 그보다 앞선 각을 $\\varphi$라고 하면\n\n$$V I^* = |V|e^{j(\\theta+\\varphi)}\\,|I|e^{-j\\theta} = |V||I|\\,e^{j\\varphi}$$\n\n입니다. **공통 위상 회전**을 누르면 위 화살표와 아래 화살표가 서로 반대로 돕니다. 그동안 오른쪽의 $S$는 움직이지 않습니다. 시간의 기준을 어디에 잡아도 전력이 같은 까닭입니다.\n\n실수부와 허수부로 나누어 써도 같습니다. $|V||I|$로 나누면 유효전력은 $\\cos(\\theta+\\varphi)\\cos\\theta + \\sin(\\theta+\\varphi)\\sin\\theta$이고, 여기에 덧셈정리를 쓰면 $\\theta$가 없어집니다.\n\n![1을 누르고 ''표준 무브로도 되는 것''을 펼치면 덧셈정리(Real.cos_sub)가 있습니다. ''기호·도구''의 **간단히**는 $\\cos\\varphi$까지 한 번에 갑니다. 고친 것은 이 브라우저에만 남습니다.](phase.board.json)\n\n## 크기는 반경으로, 위상차는 각으로\n\n- **전류 크기**를 바꾸면 아래 원의 반경과 $|S|$가 함께 바뀝니다. 각은 그대로입니다.\n- **위상차** $\\varphi$를 바꾸면 $S$의 각이 바뀝니다. $|S|$는 그대로이고, 유효전력 $P$와 무효전력 $Q$가 서로 나누는 몫이 달라집니다.\n- **저항**은 $\\varphi = 0^\\circ$, **코일**은 $+90^\\circ$, **커패시터**는 $-90^\\circ$입니다. 코일과 커패시터에서는 $P$가 0이 되고 $Q$의 부호가 반대입니다.\n\n## 다른 장에서 볼 것\n\n| 장 | 볼 것 |\n|---|---|\n| 네 직사각형 | 두 복소수의 곱을 넓이 네 개로 펼칩니다. 전류를 바꾸면 넓이도 그만큼 바뀝니다. $P = ac + bd$, $Q = bc - ad$ |\n| 전류와 저항 | 전압이 10 V로 고정되면 $\\lvert I\\rvert \\times \\lvert Z\\rvert$의 넓이가 보존됩니다 |\n| 직렬과 병렬 | 직렬은 전류를, 병렬은 전압을 공유합니다. 더해지는 것은 나머지 하나입니다 |\n| 코일과 커패시터 | 같은 전류에서 두 전압이 반대 방향입니다. 에너지는 자기장과 전기장에 저장됩니다 |\n| 르장드르 변환 | 같은 저항을 두 그래프로 읽습니다. 한쪽의 좌표가 다른 쪽에서는 접선의 기울기이고, 한쪽의 높이가 다른 쪽 접선의 절편입니다 |\n| 푸리에 변환 | 변환과 역변환의 핵이 서로 공액이라 반대로 돕니다 |\n\n회로의 쌍대성과 푸리에 변환은 [맞바꾸어 읽기](/duality-fourier)에서, 전기장과 자기장은 [전기장과 자기장, 그리고 필터](/field-equations)에서 이어집니다.\n", "files": {"conjugate.html": "add92daa14351452cf72962c66fe0b48c74936c1877460384f1a961288de4786", "phase.board.json": "d7ebb526da5c71c2926b5cfa724dca18fce3d7da147f7c71b71635a42d6c7ed4"}, "at": 1798426800.0, "edited": 1798426800.0}','','');
INSERT INTO "posts" VALUES('9253329f1401','duality-fourier','','맞바꾸어 읽기: 회로의 쌍대성과 푸리에 변환','전류와 전압, 시간과 주파수, 곱셈과 합성곱. 짝을 맞바꾸어도 식의 모양은 그대로다. 세 장으로 정리했습니다.','["회로", "푸리에"]','ko','전류와 전압, 시간과 주파수, 곱셈과 합성곱은 서로 짝입니다. 한쪽의 식에서 짝을 맞바꾸면 다른 쪽의 식이 됩니다.

## 전류와 전압을 맞바꾸면

![직렬의 저항과 병렬의 컨덕턴스, 코일과 커패시터가 같은 모양의 식을 가집니다.](page-1.svg)

미분을 $j\omega$를 곱하는 것으로 바꾸면 코일은 $V = (j\omega L)I$, 커패시터는 $I = (j\omega C)V$가 됩니다. 두 식의 $j$가 만드는 $\pm 90^\circ$는 [공액 복소평면](/conjugate-planes)의 **코일과 커패시터** 장에서 돌려 볼 수 있습니다.

## 파형을 주파수로 읽는 법

![코사인은 실수 계수의 짝, 사인은 부호가 반대인 허수 계수의 짝이 됩니다.](page-2.svg)

짧은 펄스는 넓은 스펙트럼이 되고, 긴 펄스는 좁은 스펙트럼이 됩니다. 폭 $T$와 첫 영점 $2\pi/T$의 곱은 언제나 $2\pi$입니다.

## 샘플링하면 왜 겹칠까?

![일정한 간격으로 재면 스펙트럼이 $f_s$마다 되풀이됩니다. 간격이 좁으면 되풀이된 것끼리 겹칩니다.](page-3.svg)

가장 높은 주파수를 $f_{\max}$라고 하면, $f_s > 2f_{\max}$일 때 원래 대역만 잘라 되돌릴 수 있습니다. $f_s < 2f_{\max}$이면 겹친 부분이 어느 주파수에서 왔는지 구분할 수 없습니다.

세 장을 한 문서로 내려받기: [duality-fourier.pdf](duality-fourier.pdf)
',1,1.79852346551407647e+09,1.79852346551407647e+09,'{"title": "맞바꾸어 읽기: 회로의 쌍대성과 푸리에 변환", "summary": "전류와 전압, 시간과 주파수, 곱셈과 합성곱. 짝을 맞바꾸어도 식의 모양은 그대로다. 세 장으로 정리했습니다.", "tags": ["회로", "푸리에"], "lang": "ko", "body": "전류와 전압, 시간과 주파수, 곱셈과 합성곱은 서로 짝입니다. 한쪽의 식에서 짝을 맞바꾸면 다른 쪽의 식이 됩니다.\n\n## 전류와 전압을 맞바꾸면\n\n![직렬의 저항과 병렬의 컨덕턴스, 코일과 커패시터가 같은 모양의 식을 가집니다.](page-1.svg)\n\n미분을 $j\\omega$를 곱하는 것으로 바꾸면 코일은 $V = (j\\omega L)I$, 커패시터는 $I = (j\\omega C)V$가 됩니다. 두 식의 $j$가 만드는 $\\pm 90^\\circ$는 [공액 복소평면](/conjugate-planes)의 **코일과 커패시터** 장에서 돌려 볼 수 있습니다.\n\n## 파형을 주파수로 읽는 법\n\n![코사인은 실수 계수의 짝, 사인은 부호가 반대인 허수 계수의 짝이 됩니다.](page-2.svg)\n\n짧은 펄스는 넓은 스펙트럼이 되고, 긴 펄스는 좁은 스펙트럼이 됩니다. 폭 $T$와 첫 영점 $2\\pi/T$의 곱은 언제나 $2\\pi$입니다.\n\n## 샘플링하면 왜 겹칠까?\n\n![일정한 간격으로 재면 스펙트럼이 $f_s$마다 되풀이됩니다. 간격이 좁으면 되풀이된 것끼리 겹칩니다.](page-3.svg)\n\n가장 높은 주파수를 $f_{\\max}$라고 하면, $f_s > 2f_{\\max}$일 때 원래 대역만 잘라 되돌릴 수 있습니다. $f_s < 2f_{\\max}$이면 겹친 부분이 어느 주파수에서 왔는지 구분할 수 없습니다.\n\n세 장을 한 문서로 내려받기: [duality-fourier.pdf](duality-fourier.pdf)\n", "files": {"duality-fourier.pdf": "aa264e478d7252399b9a97227dcf01ae2ddcc084e15638ba7e47661e4e83bb2e", "page-1.svg": "b495c4ce50943ebc8096cbc3762a87591ee4c5e65750c774371d7902d22f93dd", "page-2.svg": "8f114de0821687a7f3e3642f128dfe6e2552bde2426855a15b5d8823bfbc2de2", "page-3.svg": "da2174d6df1723b35d692081408d2271c23a6f8ed6108d872ed399a08416d565"}, "at": 1798426800.0, "edited": 1798426800.0}','','');
INSERT INTO "posts" VALUES('eb45f54aaacd','field-equations','','전기장과 자기장, 그리고 필터','맥스웰 방정식의 발산과 회전을 그림으로 읽고, 장에 저장된 에너지가 필터가 되는 데까지 갑니다. 두 장입니다.','["전자기학", "회로"]','ko','발산은 작은 닫힌 면을 통해 얼마나 빠져나가는가, 회전은 작은 고리를 따라 장이 어느 방향으로 도는가를 묻습니다. 맥스웰 방정식 네 개는 전기장과 자기장에 이 두 가지를 물은 답입니다.

## 전기장과 자기장

![발산은 두 장에서 다르고, 회전은 서로의 변화에서 옵니다.](em-1.webp)

도는 방향은 부호가 정합니다. $\nabla\times E = -\,\partial B/\partial t$의 음의 부호 때문에, 종이 밖을 향해 커지는 $B$ 둘레의 전기장은 시계 방향으로 돕니다. 종이 밖으로 흐르는 전류 둘레의 자기장은 반시계 방향입니다.

## 장에 저장한 에너지와 필터

![커패시터는 전기장에, 인덕터는 자기장에 에너지를 저장합니다. 어디에서 출력을 읽는지가 통과 대역을 정합니다.](em-2.webp)

주파수가 높아지면 커패시터의 $\lvert Z_C\rvert = 1/(2\pi fC)$는 작아지고 인덕터의 $\lvert Z_L\rvert = 2\pi fL$은 커집니다. 차단 주파수에서는 저항과 리액턴스의 크기가 같아서 출력이 $1/\sqrt2 \approx 0.707$배가 됩니다.

두 전압이 왜 반대 방향인지는 [공액 복소평면](/conjugate-planes)의 **코일과 커패시터** 장에서 직접 돌려 볼 수 있습니다.
',1,1.79852346558770728e+09,1.79852346558770728e+09,'{"title": "전기장과 자기장, 그리고 필터", "summary": "맥스웰 방정식의 발산과 회전을 그림으로 읽고, 장에 저장된 에너지가 필터가 되는 데까지 갑니다. 두 장입니다.", "tags": ["전자기학", "회로"], "lang": "ko", "body": "발산은 작은 닫힌 면을 통해 얼마나 빠져나가는가, 회전은 작은 고리를 따라 장이 어느 방향으로 도는가를 묻습니다. 맥스웰 방정식 네 개는 전기장과 자기장에 이 두 가지를 물은 답입니다.\n\n## 전기장과 자기장\n\n![발산은 두 장에서 다르고, 회전은 서로의 변화에서 옵니다.](em-1.webp)\n\n도는 방향은 부호가 정합니다. $\\nabla\\times E = -\\,\\partial B/\\partial t$의 음의 부호 때문에, 종이 밖을 향해 커지는 $B$ 둘레의 전기장은 시계 방향으로 돕니다. 종이 밖으로 흐르는 전류 둘레의 자기장은 반시계 방향입니다.\n\n## 장에 저장한 에너지와 필터\n\n![커패시터는 전기장에, 인덕터는 자기장에 에너지를 저장합니다. 어디에서 출력을 읽는지가 통과 대역을 정합니다.](em-2.webp)\n\n주파수가 높아지면 커패시터의 $\\lvert Z_C\\rvert = 1/(2\\pi fC)$는 작아지고 인덕터의 $\\lvert Z_L\\rvert = 2\\pi fL$은 커집니다. 차단 주파수에서는 저항과 리액턴스의 크기가 같아서 출력이 $1/\\sqrt2 \\approx 0.707$배가 됩니다.\n\n두 전압이 왜 반대 방향인지는 [공액 복소평면](/conjugate-planes)의 **코일과 커패시터** 장에서 직접 돌려 볼 수 있습니다.\n", "files": {"em-1.webp": "50e561c719d249c750721c6aff14ad4b693ea773214e090806b56fb730f95a34", "em-2.webp": "ffe2462e5e0cecc533eec20910481497bf800862e81e77a15c6076174ca79d45"}, "at": 1798426800.0, "edited": 1798426800.0}','','');
INSERT INTO "posts" VALUES('08cb41fd746f','첫-글-하나와-둘','mina','첫 글: 하나와 둘','','["수학"]','ko','다시, 넓게

![판|wide](plane.html)

![판|600x400](plane.html)
',4,1.79852348430352354e+09,1.79852352681318664e+09,'{"title": "첫 글: 하나와 둘", "summary": "", "tags": ["수학"], "lang": "ko", "body": "다시, 넓게\n\n![판|wide](plane.html)\n\n![판|600x400](plane.html)\n", "files": {"plane.html": "3be572913749979f1e600d5b9d54a197ce99372aec243efcef06cd37ae1a60b1"}, "at": 1798523484.3330367, "edited": 1798523526.8221955}','첫-글-하나와-둘','');
INSERT INTO "posts" VALUES('05c5ac00f00d','아직-쓰는-글','sora','아직 쓰는 글','','[]','ko','',1,1.79852348435331606e+09,1.79852348435331606e+09,NULL,'아직-쓰는-글','');
INSERT INTO "posts" VALUES('e1b010432230','안-쓰는-물건-나눕니다','sora','안 쓰는 물건 나눕니다','','[]','ko','쪽지로 연락 주세요
',3,1.79853109041505336e+09,1.7985310905300374e+09,'{"title": "안 쓰는 물건 나눕니다", "summary": "", "tags": [], "lang": "ko", "body": "쪽지로 연락 주세요\n", "files": {}, "at": 1798531090.449161, "edited": 1798531090.5424876}','안-쓰는-물건-나눕니다','{"kind": "rights", "why": "3번째 줄에 다른 사람의 전화번호가 있습니다", "by": "mina", "at": 1798531090.5085921, "until": 1799740690.5085921, "answer": "번호를 지웠습니다", "answered": 1798531090.5555243}');
INSERT INTO "posts" VALUES('a82c9a46b1b8','책장-정리한-날','sora','책장 정리한 날','','[]','ko','연락은 전화로
',2,1.79853109046215605e+09,1.79853109048232579e+09,'{"title": "책장 정리한 날", "summary": "", "tags": [], "lang": "ko", "body": "연락은 전화로\n", "files": {}, "at": 1798531090.4952703, "edited": 1798531090.4952703}','책장-정리한-날','');
CREATE TABLE went (
  owner TEXT NOT NULL, path TEXT NOT NULL, post TEXT NOT NULL REFERENCES posts(id) ON DELETE CASCADE, PRIMARY KEY (owner, path));
CREATE INDEX posts_author ON posts(author);
COMMIT;
PRAGMA user_version = 3;
