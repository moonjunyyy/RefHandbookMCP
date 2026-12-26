# Design a screen: the look at it
WHEN: a screen was built or changed, and how the browser draws it has not been seen yet
KEYS: screen-check; playwright; screenshot; rendering; broken on a phone; 화면 확인; 스크린샷; 렌더링 확인; 좁은 폭에서 깨진다
GOAL: what was made is seen in the sandbox's Chromium and fixed by the picture and the measured values

* Reading the code is not seeing the screen. Say it looks right only after seeing the picture.
1. Put the page and the fonts, scripts and pictures it uses in one folder (/work/screen/index.html). The check loads nothing from outside it.
2. run(name='screen-check', inputs={'site': '/work/screen', 'paths': 'index.html'}); paths takes several pages, by spaces. It gives eight values, a report and a sheet.
3. IF it is not there, or stops for want of a browser: the units browser and fonts are the user's to add to dev: push(lane='wait'). A browser of the conversation's own takes shots at 390, 768 and 1280px meanwhile.
4. See the sheet as a picture: files(action='read', ref=<the sheet's ref>). Is the first thing seen the one that was chosen? What goes wrong when narrow? If it cannot be seen, say it was judged by the values alone.
5. Bring errors, overflow, contrast, focus, targets and motion to 0. For lines and defaults, fix each or write why it stays.
6. Fix and measure again. The reply gives the values before and after, with the sheet.
