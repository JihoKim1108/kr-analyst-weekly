# RUNBOOK (kr-analyst-weekly)

## 매주 자동 실행
- `weekly.yml`: 토요일 09:00 KST(실패·보류 때 13:00·18:00, 일요일 09:00 재시도). fetch(ECOS·관세청·KRX·DART) → compute(Fact Sheet) → write(LLM 작성·비평·검증·재작성·대체) → render → `check-site` → Pages 배포. `reports/<주>/`만 커밋한다(KRX 원천값 없음).
- 실행 요약(Actions Summary)에 종료 코드, 숫자 대조, 대체 문장, **일정 파일 만료 경고(⚠)**가 나온다. 실패하거나 경고가 남으면 Issue가 열린다.

## 로컬 검증
```bash
make verify          # pytest · 디자인 시스템 해시 · 합성 데이터 전체 실행 · 사이트 검사
python -m kraw run --date 2026-12-04   # 실제 키(.env)로 한 회차
python -m kraw check-site              # site/ 검사
```

## 유지보수 항목
1. **공식 일정 갱신(`config/calendar.yaml`)** — 실행 요약에 "일정 파일 … 남음" 경고가 뜨면:
   - 한국은행 금융통화위원회 일정: https://www.bok.or.kr/portal/singl/crncyPolicyDrcMtg/listYear.do?mtgSe=A&menuNo=200755 (연도 선택)
   - 국가데이터처 보도계획: https://mods.go.kr/newsPln.es?mid=a10305000000 (소비자물가동향·고용동향·산업활동동향, 시각 KST)
   - 미국 FOMC·CPI·고용: us-market-council `config/calendar.yaml`과 같은 공식 출처. ET로 적고 KST는 코드가 변환한다.
   - 항목: `id`, `date_kst`/`time_kst`(국내) 또는 `date_et`/`time_et`(미국), `event_ko`, `category`, `scope`(국내|미국), `related_anchor_ids`(Fact ID), `period`(월간 지표의 기준 월), `source_url`. 확인일을 `checked_on`에 적는다.
   - 2026-12-24 확인: 한국은행 2027년 일정은 반영했다. 국가데이터처 2027년 보도계획은 미공개라 2026-12-31까지만 있다. 공개되면 추가한다.
2. **디자인 시스템 갱신** — 허브 `assets/research-ui/v2`를 고친 뒤 `scripts/build_manifest.py`를 돌리고, 이 리포의 `vendor/research-ui/v2`로 복사해 `python scripts/check_ui_sync.py`가 OK인지 본다.
3. **ECOS 수급 계열(901Y055)** — 월간이며 보통 다음다음 달 초에 갱신된다. doctor가 ECOS 코드 응답을 매월 점검한다.

## 정정 재발행 절차(RV-03)
1. 기존 회차 폴더를 `reports/_superseded/<주>-v<n>/`로 옮긴다(원본 보존, 사이트에 "정정 전 버전" 배너와 함께 계속 게시).
2. 같은 데이터 기준일로 다시 실행한다: `python -m kraw run --date <기준일>`.
3. 새 `reports/<주>/meta.json`에 `correction: {at, text, previous}`를 넣는다(무엇이 왜 바뀌었는지 1~2문장, 정정 일시, 정정 전 버전 슬러그). 페이지 상단에 정정 고지가 뜨고 latest.json에 `corrected: true`가 들어간다.
4. `python -m kraw render --explorer && python -m kraw check-site` 후 커밋·푸시하고 `weekly.yml`을 `mode=site_only`로 실행하거나 push 후 배포를 확인한다.

5. 본문 문장만 고칠 때는 LLM을 다시 부르지 않는다. 1번처럼 원본을 옮긴 뒤 `report.md`의 문장을 고치고 `correction`에 무엇을 고쳤는지 적는다(예: 2026-W51 3판).

## 장애 대응
- **발행 보류**: 핵심 지표(`config/report.yaml` `publish_gate.core`)가 2개 이상 비거나 ECOS·관세청·KRX·DART 중 하나가 통째로 실패하면 LLM을 부르기 전에 멈춘다(종료 코드 4). 직전 회차를 그대로 두고 사이트와 `latest.json`에 "발행 지연 · 사유"를 띄우며, `reports/_hold.json`에 사유를 남기고 "발행 보류: <주>" Issue를 연다. 토요일 13:00·18:00, 일요일 09:00에 자동으로 다시 시도한다(`run --if-missing`: 이미 발행된 주는 종료 코드 5로 바로 끝나고 배포하지 않는다). 발행되면 안내가 저절로 사라진다.
- ECOS·관세청 서버에 연결이 안 되면(연결 시간 초과·거부) 그 호스트는 첫 시리즈 3회 시도 뒤 나머지를 바로 건너뛴다. KRX·DART를 받은 뒤 `KRAW_RETRY_WAIT`초(기본 300) 기다렸다가 실패분만 한 번 더 받는다. 그래도 실패하면 보류 기준에 걸리는지 보고, 걸리지 않으면(핵심 지표 1개 이하 결측) 결측으로 발행하며 meta.json에 `fetch_failed: true`와 경고를 남기며 "데이터 수집 실패" Issue를 연다. 서버가 돌아온 뒤 weekly report를 같은 `date`로 다시 실행하면 그 회차를 채울 수 있다.
- 2026-W51(12-19 실행): 키는 정상이었으나 GitHub 실행 서버에서 ecos.bok.or.kr·apis.data.go.kr 연결이 모두 시간 초과 → 거시·수출·수급 결측 21건으로 발행. fetch만 55분(작업 한도 60분)이 걸렸다.
- LLM 인증 실패: `ANTHROPIC_API_KEY` 또는 `CLAUDE_CODE_OAUTH_TOKEN`(구독 플랜) 시크릿을 확인한다. 모의 LLM 결과는 공개하지 않는다(`run`은 LLM이 없으면 중단).
