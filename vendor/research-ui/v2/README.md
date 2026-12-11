# research-ui v2

허브 홈과 `/apt/`가 쓰는 디자인 시스템. v1과 클래스·토큰 이름이 같아 그대로 바꿔 끼울 수 있다. 미국·한국 리포는 아직 v1을 복사해 쓰므로 `v1/`은 그대로 둔다. 두 리포를 옮길 때는 이 폴더를 `vendor/research-ui/v2/`로 복사하고 각 리포의 `check_ui_sync.py` 경로를 v2로 바꾼다. 파일을 고치면 `python3 scripts/build_manifest.py v2`로 해시를 다시 만든다.

v1에서 바뀐 점: 라이트 기본(시스템 설정 따름), 테마 순서 자동→라이트→다크, 반투명 고정 헤더와 브랜드 마크, 부동산 메뉴(`{{CUR_APT}}`), 히어로·통계 띠(`.ru-hero`, `.ru-stats`), 허브 카드(`.ru-hub-card`), 페이지 안 목차 띠(`.ru-subnav`), 긴 표 접기(`ResearchUI.moreRows`), 둥근 카드·표·버튼.

| 파일 | 내용 |
|---|---|
| `tokens.css` | 색·서체·간격 토큰. `data-theme="system"`(prefers-color-scheme, 기본)·`light`·`dark` |
| `base.css` | 리셋, 타입 스케일(12/14/16/18/22/28/36), 레이아웃(산문 720px, 대시보드 1160px) |
| `components.css` | 사이트 헤더, 리포트 헤더, KPI 띠, 핵심 요약, 섹션·목차, 표, 칩·태그, 각주 팝오버, 접이식 상세, 정정·데이터 한계 알림, 점수 띠, 최신 회차 카드, 푸터 |
| `charts.css` | 정적 SVG 차트 규칙 |
| `ui.js` | 테마 전환(자동→라이트→다크, localStorage try/catch), 목차·목차 띠, 헤더 스크롤 표시, 긴 표 접기, 각주 팝오버, 요약 복사, 링크 공유, 최신 회차 카드 |
| `partials/` | 공통 `<head>` 자산, 사이트 헤더, 푸터 마크업(자리표시자 `{{...}}`) |
| `fonts/` | Pretendard 1.3.9(npm `pretendard`) woff2 subset 400·600·700, OFL 라이선스 |
| `manifest.json` | 파일별 sha256 |

색 규칙: 가격 변화는 상승 빨강·하락 파랑(한국 관례)이고 항상 ▲▼와 부호를 함께 쓴다. 스탠스는 확대 청록·중립 회색·축소 주황이며 칩에 글자 라벨과 화살표를 넣는다. 호박색은 정정 고지와 데이터 한계에만 쓴다.

각주 마크업(문단 안에서 쓰므로 팝오버 안에는 블록 요소를 넣지 않는다):

```html
<p>문장이다.<span class="ru-fn"><button type="button" class="ru-fn-btn" aria-expanded="false" aria-controls="fn-1" aria-label="근거 2개">[1]</button><span class="ru-fn-pop" id="fn-1" role="tooltip" hidden><span class="ru-fn-item"><span class="ru-fn-id">M01</span>기준금리 3.25% · 기준 … · 출처</span>…</span></span></p>
<ol class="ru-fn-list"><li><span class="ru-fn-id">M01</span>…</li></ol>   <!-- JS 없음·인쇄 때 보이는 문단 끝 목록 -->
```
