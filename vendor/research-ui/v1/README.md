# research-ui v1

세 페이지(허브·미국·한국)가 함께 쓰는 디자인 시스템의 **원본**. 미국·한국 리포는 이 폴더를 그대로 복사해(`vendor/research-ui/v1/`) 빌드 시 `site/vendor/research-ui/v1/`로 내보낸다. 파일을 고치면 `manifest.json`을 다시 만들고(`python3 scripts/build_manifest.py`), 두 리포에 복사한 뒤 각 리포의 `scripts/check_ui_sync.py`로 해시를 확인한다.

| 파일 | 내용 |
|---|---|
| `tokens.css` | 색·서체·간격 토큰. 다크 기본, `data-theme="light"`, `data-theme="system"`(prefers-color-scheme) |
| `base.css` | 리셋, 타입 스케일(12/14/16/18/22/28/36), 레이아웃(산문 720px, 대시보드 1120px) |
| `components.css` | 사이트 헤더, 리포트 헤더, KPI 띠, 핵심 요약, 섹션·목차, 표, 칩·태그, 각주 팝오버, 접이식 상세, 정정·데이터 한계 알림, 점수 띠, 최신 회차 카드, 푸터 |
| `charts.css` | 정적 SVG 차트 규칙 |
| `ui.js` | 테마 전환(다크→라이트→시스템, localStorage try/catch), 목차, 각주 팝오버, 요약 복사, 링크 공유, 최신 회차 카드 |
| `partials/` | 공통 `<head>` 자산, 사이트 헤더, 푸터 마크업(자리표시자 `{{...}}`) |
| `fonts/` | Pretendard 1.3.9(npm `pretendard`) woff2 subset 400·600·700, OFL 라이선스 |
| `manifest.json` | 파일별 sha256 |

색 규칙: 가격 변화는 상승 빨강·하락 파랑(한국 관례)이고 항상 ▲▼와 부호를 함께 쓴다. 스탠스는 확대 청록·중립 회색·축소 주황이며 칩에 글자 라벨과 화살표를 넣는다. 호박색은 정정 고지와 데이터 한계에만 쓴다.

각주 마크업(문단 안에서 쓰므로 팝오버 안에는 블록 요소를 넣지 않는다):

```html
<p>문장이다.<span class="ru-fn"><button type="button" class="ru-fn-btn" aria-expanded="false" aria-controls="fn-1" aria-label="근거 2개">[1]</button><span class="ru-fn-pop" id="fn-1" role="tooltip" hidden><span class="ru-fn-item"><span class="ru-fn-id">M01</span>기준금리 3.25% · 기준 … · 출처</span>…</span></span></p>
<ol class="ru-fn-list"><li><span class="ru-fn-id">M01</span>…</li></ol>   <!-- JS 없음·인쇄 때 보이는 문단 끝 목록 -->
```
