# research-ui v2

네 페이지가 모두 쓰는 디자인 시스템. 미국·한국 리포는 이 폴더를 `vendor/research-ui/v2/`에 그대로 복사해 쓰고 `check_ui_sync.py`로 같은지 확인한다. 아파트 리포는 `apt/vendor/research-ui/v2/`에 복사한다. 파일을 고치면 `python3 scripts/build_manifest.py v2`로 해시를 다시 만든다.

v1에서 바뀐 점: 라이트 기본(시스템 설정 따름), 테마 순서 자동→라이트→다크, 반투명 고정 헤더와 브랜드 마크, 메뉴는 홈·포트폴리오(`{{CUR_PF}}`)·투자 분석(`{{CUR_INV}}`)·부동산(`{{CUR_APT}}`), 히어로·통계 띠(`.ru-hero`, `.ru-stats`), 허브 카드(`.ru-hub-card`), 페이지 안 목차 띠(`.ru-subnav`), 페이지 탭과 목차를 한 줄에 둔 이동 바(`.ru-bar`: `.ru-tabs` + `details.ru-jump`, 미국·한국 페이지가 쓴다), 긴 표 접기(`ResearchUI.moreRows`), 둥근 카드·표·버튼.

휴대폰에서 짧게 읽기(2026-12): 새 컴포넌트를 만들기 전에 아래를 먼저 쓴다.

- `.ru-table.ru-compact`: 640px 이하에서 한 행을 2~3줄로 줄인다. `td[data-label]`이 이름표, `td.ru-opt`는 휴대폰에서 먼저 빼는 열(펼치기 단추를 누르면 나온다. 단추는 `data-phone-rows`가 만든다), `td.ru-act`는 단추 칸.
- `<table data-phone-rows="5" data-more-label="전체 보기">`: 휴대폰에서 위 5행만 보이고 단추로 펼친다. 행에 `class="ru-mid"`가 있으면 그 행들을 접는다(위·아래만 먼저 보일 때). 스크립트에서는 `ResearchUI.phoneRows(table, 5, label)`.
- `<details data-open-wide>`: 900px 이상에서는 펼쳐 둔다. 인쇄할 때는 모든 `details`와 숨긴 행이 펼쳐진다. 접힌 곳을 가리키는 `#앵커`로 들어오면 자동으로 연다.
- `.ru-answer`(결론 한 문장), `.ru-facts`(핵심 숫자), `.ru-fn-btn[data-count]`(문단 끝 "근거 N개").
- 목차 띠는 6개 이하. 오른쪽에 더 있으면 흐려진다. 누르는 영역은 44px 이상.

| 파일 | 내용 |
|---|---|
| `tokens.css` | 색·서체·간격 토큰. `data-theme="system"`(prefers-color-scheme, 기본)·`light`·`dark` |
| `base.css` | 리셋, 타입 스케일(12/14/16/18/22/28/36), 레이아웃(산문 720px, 대시보드 1160px) |
| `components.css` | 사이트 헤더, 리포트 헤더, KPI 띠, 핵심 요약, 섹션·목차, 표, 칩·태그, 각주 팝오버, 접이식 상세, 정정·데이터 한계 알림, 점수 띠, 최신 회차 카드, 푸터 |
| `charts.css` | 정적 SVG 차트 규칙 |
| `ui.js` | 테마 전환(자동→라이트→다크, localStorage try/catch), 목차·목차 띠, 헤더 스크롤 표시, 긴 표 접기, 각주 팝오버, 요약 복사, 링크 공유, 최신 회차 카드 |
| `explorer.js` | 경제지표 비교 차트(v2.3). `#xp-data` JSON을 읽어 `#xp` 비교 화면과 `[data-xp]` 작은 차트를 그린다. 단위가 다르면 축을 겹치지 않고 위아래 칸으로 나눈다 |
| `partials/` | 공통 `<head>` 자산, 사이트 헤더, 푸터 마크업(자리표시자 `{{...}}`) |
| `fonts/` | Pretendard 1.3.9(npm `pretendard`) woff2 subset 400·600·700, OFL 라이선스 |
| `manifest.json` | 파일별 sha256 |

색 규칙: 가격 변화는 상승 빨강·하락 파랑(한국 관례)이고 항상 ▲▼와 부호를 함께 쓴다. 스탠스는 확대 청록·중립 회색·축소 주황이며 칩에 글자 라벨과 화살표를 넣는다. 호박색은 정정 고지와 데이터 한계에만 쓴다.

각주 마크업(문단 안에서 쓰므로 팝오버 안에는 블록 요소를 넣지 않는다):

```html
<p>문장이다.<span class="ru-fn"><button type="button" class="ru-fn-btn" aria-expanded="false" aria-controls="fn-1" aria-label="근거 2개">[1]</button><span class="ru-fn-pop" id="fn-1" role="tooltip" hidden><span class="ru-fn-item"><span class="ru-fn-id">M01</span>기준금리 3.25% · 기준 … · 출처</span>…</span></span></p>
<ol class="ru-fn-list"><li><span class="ru-fn-id">M01</span>…</li></ol>   <!-- JS 없음·인쇄 때 보이는 문단 끝 목록 -->
```
