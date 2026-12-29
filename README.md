# kr-analyst-weekly

매주 토요일 아침, 한국 경제지표와 한국 주식시장 섹터를 분석한 **주간 전략 보고서**를 자동으로 만들어 GitHub Pages에 게시한다.

원칙은 하나다. **숫자는 코드가 만들고, 해석은 LLM이 쓴다.** LLM은 코드가 만든 Fact Sheet(번호 붙은 사실 목록)만 근거로 쓰고, 모든 주장에 사실 ID를 단다. 코드는 본문의 숫자를 Fact Sheet와 대조해 검증하고, 별도 비평 패스가 논리를 검토한다.

첫 화면(`index.html`)은 **주간 보고서**다. 이동 바(`render.bar`, 공통 디자인 `.ru-bar`)의 투자 분석 쪽에는 `index.html` 주간 보고서, `explore.html` 경제지표, `history.html` 지난 보고서가 있다. 비중은 코드가 규칙으로 정하고 AI는 반대 의견만 쓴다. 이유와 조건까지 담아 `decision.json`으로 내보내면 홈페이지 레포의 `/portfolio/`가 보여 주고, `performance.html` 성과와 검증, `decisions.html` 지난 비중은 이 레포가 포트폴리오 메뉴로 만든다. 옛 주소 `report.html`은 첫 화면으로 넘어간다.

**2027-W01부터 주간 보고서는 의견 없이 사실만 전한다**(`config/report.yaml`의 `opinion: false`, `prompts/facts_only.md`). 섹터 시각, 반증 조건, 지난주 판단 점검은 그 전 회차에만 있다. 아래 "보고서 구성" 표의 섹터 시각과 반증 조건도 그 전 회차 설명이다.

- 규칙과 합격 기준: [docs/decision/PREREGISTRATION.md](docs/decision/PREREGISTRATION.md)(결과를 보기 전에 작성), 결과: [docs/decision/BACKTEST.md](docs/decision/BACKTEST.md)
- 계산: `src/kraw/decide.py`(비중), `decide_backtest.py`(검증), `longrun.py`(장기 자료), `decision_page.py`(화면)
- 자료: `data/decision/`(월 등락률과 금리, 매주 갱신), 결정 기록: `reports/decision.json`, `reports/decisions/`
- `site/decision.json`을 홈페이지 레포의 `/portfolio/`가 읽는다. 항목 이름을 바꾸면 `assets/portfolio.js`도 고친다.
- 되돌리기: 원격 브랜치 `backup/before-decision`이 이 구조로 바꾸기 전 상태다.

처음 설정은 [SETUP.md](SETUP.md)를 따른다.

## 보고서 구성

| 층 | 내용 | 형식 |
|---|---|---|
| Layer 1 매크로 | 기준금리, 국고채 3·10년, 장단기 스프레드, 원/달러·엔·위안, 물가, 경기종합지수, 수출, 반도체·메모리 수출, 경상수지 | 글 + 표. "이번 주 새로 발표된 것"과 "누적 추세"를 나눈다 |
| Layer 1.5 지표 탐색기 | ECOS·관세청 지표 35개, 2016년 1월부터 | `explore.html`의 비교 차트. 코스피 등락률, 외국인 매매, 미국 금리(FRED, `data/us_rates.csv`)를 더해 `kraw.indicators`가 자료를 만들고 공통 디자인 `explorer.js`가 그린다 |
| Layer 2 섹터 스캔 | KOSPI 업종지수 전체의 1주·1개월·3개월·연초 이후 수익률, 상대강도 z-score, 52주 위치 | 히트맵 + 최대 5문장 |
| Layer 1 수급 | 투자자별(외국인·기관·개인·기타법인) **월간** 순매수, 3·12개월 누적(한국거래소 작성, ECOS 재수록) | 표 + 막대 차트. 주간·업종 수급은 공식 API가 없어 없음 |
| Layer 3 심층 | 반도체 하나만. 판단 중심은 섹터 PBR 밴드(분기말 분포 위치)와 영업이익률 사이클 위치. 4개 분기 PER은 보조. 수출 단가·물량 분해, 섹터 시각과 반증 조건 | 글 + 정적 차트 3개 |

이 밖에 "지난주 판단 점검"(지난주 반증 조건을 이번 주 데이터로 기계적으로 평가), "다음 주 일정"(공식 일정표, `config/calendar.yaml`), "다음 주 체크리스트", "데이터 한계"가 붙는다. 근거 Fact ID는 문장 끝 각주 버튼 하나로 묶어 누르면 근거(지표·값·기준·출처)가 보인다. 화면은 허브의 공통 디자인 시스템(research-ui v2, `vendor/`)을 쓴다. 예시 화면은 [docs/sample-report.html](docs/sample-report.html)(가상 수치)이다.

## 구조

```
fetch ──► compute ──► write ──► verify ──► render
(어댑터)   (FactSheet)  (LLM 섹션별) (숫자 대조·   (정적 HTML)
                         + 비평 패스   금지어·길이)
```

```
config/      series.yaml(지표 정의·검증 기록) · sectors.yaml(업종 매핑·심층 섹터) · report.yaml(모델·한도)
src/kraw/    sources/{ecos,krx,dart,customs}.py · schemas.py · compute.py · factsheet.py
             writer.py · mockllm.py · verify.py · render.py · main.py
prompts/     analyst_system.md · section_*.md · critic.md   (코드와 분리)
templates/   report.html.j2 · site.css(한국 전용 구성요소, 디자인 토큰만 사용)
vendor/      research-ui/v2 (허브 원본 복사본, scripts/check_ui_sync.py로 해시 확인)
config/      calendar.yaml(공식 발표 일정, 출처 URL 포함)
docs/        DECISIONS.md(자율 결정·사실 확인) · RUNBOOK.md(운영·유지보수·정정 절차)
tests/       어댑터·계산·검증 테스트, fixtures/(녹화 응답 + 합성 데이터 가짜 API)
reports/     주차별 파생 산출물: YYYY-Www/{factsheet.json, report.md, thesis.json, verify.json, meta.json}
site/        빌드 결과 (gh-pages 배포 전용, 커밋하지 않음)
```

- 소스 하나가 실패해도 보고서는 "결측" 표시와 함께 발행된다. ECOS와 KRX가 **동시에** 실패할 때만 발행을 멈추고 Issue를 연다.
- 검증(숫자·시점·문체·밸류에이션 근거 구조) 실패 섹션은 1회 재작성한다. 그래도 남은 문장은 인용 Fact로 코드가 만든 문장으로 바꾸고, 내역은 `verify.json`·Actions 요약·Issue에만 남긴다(공개 페이지에 경고 배지 없음).
- `config/series.yaml`에 지표를 추가하면 탐색기와 Fact Sheet에 자동 반영된다. `sectors.yaml`의 `deep`에 섹터를 추가하면 같은 코드로 심층 분석이 돈다.
- DB·점수·티어·랭킹 없음. 실행마다 공식 API에서 새로 받는다.
- 전체 Python 코드(src) 약 1,850줄.

## 명령

```bash
pip install -e '.[dev]'
python -m kraw dry-run          # 합성 데이터 + 모의 LLM으로 전체 파이프라인 (.dryrun/ 에 출력)
python -m kraw run --week auto  # 실제 실행 (데이터 키 + Claude 구독 로그인/토큰 또는 API 키)
python -m kraw run --mock-llm   # 실제 데이터 + 모의 LLM
python -m kraw doctor           # 키·엔드포인트·코드·업종명 점검 (키 없어도 무엇이 없는지 출력)
python -m kraw sectors          # KRX 응답의 업종명 전체를 config/krx_index_names.yaml로 저장하고 대조
python -m kraw render [--explorer] # reports/ 로 사이트만 다시 생성(--explorer: ECOS·관세청만 다시 받아 탐색기 포함)
python -m kraw check-site       # 생성된 site/ 검사(필수 섹션·순서·각주·문단 구조)
make verify                     # 테스트 + 디자인 시스템 해시 + dry-run + 사이트 검사
pytest -q                       # 네트워크 없이 통과
```

GitHub Actions: `weekly.yml`(토 09:00 KST + 수동, 수동 실행 시 `mode=site_only`로 디자인 변경만 재배포), `doctor.yml`(매월 1일 + 수동, 결과를 Issue로), `ci.yml`(push마다 테스트 + dry-run).

## 데이터 소스와 검증 상태 (2026-12-03 기준)

| 소스 | 용도 | 상태 |
|---|---|---|
| 한국은행 ECOS Open API | 금리·환율·물가·경기·고용·수출입 총괄·경상수지 | 통계코드·항목코드 전부 **실제 호출로 검증**(sample 키, `series.yaml`의 `how`에 기록) |
| KRX OPEN API | 업종지수 일별시세(`idx/kospi_dd_trd`), 유가증권 일별매매(`sto/stk_bydd_trd`) | 2026-12-03 실제 응답으로 경로·필드·업종명 검증(`config/krx_index_names.yaml`, 54개 지수명) |
| OpenDART | `corpCode.xml`, `fnlttMultiAcnt` | 엔드포인트·필드명은 개발가이드로 확인. 분기 `thstrm_amount`가 3개월 금액인지는 실제 응답으로 확인 필요(누적값으로도 계산하도록 구현) |
| 공공데이터포털 관세청 품목별 수출입실적 | 반도체(HS 8542)·메모리(HS 854232) 수출 금액·중량 | 2026-12-03 실제 응답 확인(최신 2026-10) |
| Claude (구독 플랜 또는 API) | 작성(`WRITER_MODEL`, 기본 claude-opus-5-5)·비평(`CRITIC_MODEL`, 기본 claude-sonnet-5-5) | 기본은 구독 플랜: Claude Code CLI `claude -p`(`CLAUDE_CODE_OAUTH_TOKEN`, 도구·MCP 끔). `ANTHROPIC_API_KEY`가 있으면 Messages API(거부 시 서버 측 fallback, 프롬프트 캐시) |

스크래핑 기반 라이브러리(pykrx, FinanceDataReader, 네이버 금융 등)는 쓰지 않는다.

계열 선택 메모:
- 고용률은 ECOS에 15~64세 항목이 없어 **15세 이상(계절조정)** 으로 대체했다.
- 제조업 업황 BSI는 `512Y013`(기업경기조사 실적)이 2026-11까지 갱신되고 있어 그대로 쓴다.
- 총수출·총수입은 관세청 통계의 ECOS 재수록본(`901Y118`)을 쓴다. 반도체·메모리 HS는 관세청 API를 직접 쓴다.
- 반도체 섹터 지수는 별도 지수 서비스 대신 대표 종목 시가총액 합계(시가총액 가중 바스켓)로 만든다.
- 밸류에이션 과거 분포는 분기 말 시가총액 ÷ 직전 분기까지의 재무로 계산한다(공시 시차를 단순화한 근사).

## 라이선스·약관 준수 설계

KRX OPEN API 이용약관(2025-12-26 시행)은 제3자 정보 제공 금지(제11조 ②), 비상업적 이용(제6조 ②), 결과 화면에 "한국거래소 통계정보" 이용 표시(제10조 ③)를 요구한다. 그래서:

1. **KRX 원천 데이터(지수 레벨, 주가, 거래대금, 시가총액 원값)는 저장소에 커밋하지도, 사이트에 게시하지도 않는다.** 매 실행마다 받아 메모리에서만 쓴다. `.gitignore`에 `data/raw/`가 있다.
2. 사이트와 `factsheet.json`에는 **가공된 결과만** 담는다: 수익률(%), 상대강도, z-score, 밸류에이션 배수, 해석 문장. 원시 시세표·다운로드 버튼은 없다.
3. 모든 보고서 하단에 출처를 표시한다: "자료: 한국거래소(KRX 통계정보), 한국은행 ECOS, 관세청, 금융감독원 DART. 가공·해석은 본 사이트의 책임."
4. 광고·유료화 없음. 투자 권유 아님을 고지한다.
5. ECOS·관세청 계열은 탐색기에 월별 시계열로 게시한다. 관세청 품목별 수출입실적은 공공데이터포털 페이지에 "이용허락범위 제한 없음"으로 표시되어 있다. **ECOS의 이용 조건(공공누리 유형·출처표시)은 이번 구축 중 확인하지 못했다.** 운영자가 ECOS 이용약관을 확인하고, 재배포를 제한하는 조건이 있으면 `series.yaml`에서 해당 지표를 빼거나 가공값만 남긴다.

> **이 설계는 약관 해석에 근거한 것이며 법률 자문이 아니다. 운영자는 각 약관을 직접 확인할 것.**

## 면책

이 보고서는 정보 제공용이며 투자 권유가 아니다. 특정 종목의 매수·매도 의견이나 목표주가를 제시하지 않는다. 자동 생성된 해석은 틀릴 수 있다.

## 다음 버전 후보 (지금은 만들지 않음)

- 투자자별(외국인·기관) 수급 — 공식 무료 API로 안정적으로 얻을 방법이 확인되면
- Anthropic API 웹 검색 도구로 주간 이벤트 맥락 추가 — 출처 링크 필수, Fact Sheet와 분리된 "시장 이벤트" 섹션
- 경제지표 발표 캘린더
- 산업통상부 매월 1일 수출입동향(잠정치) — 관세청 확정치보다 약 2주 빠르다. 안정적인 공식 소스가 확인되면
- 심층 분석 섹터 추가 — `sectors.yaml`의 `deep`에 항목만 추가하면 동작하도록 구현되어 있다(프롬프트의 반증 조건 기본값만 섹터별로 채우면 된다)
