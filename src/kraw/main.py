"""CLI: run / dry-run / doctor / sectors / render.

파이프라인: fetch → compute → write → verify → render (단일 선형).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import yaml

from . import calendar as kcal
from . import compute, hold, reach, render, thesis
from .factsheet import FactSheet
from .sources import Http, customs, dart, ecos, krx
from .verify import summarize

ROOT = Path(__file__).resolve().parents[2]
REPORTS, SITE = ROOT / "reports", ROOT / "site"
KST = timezone(timedelta(hours=9))
KEYS = ["ECOS_API_KEY", "KRX_API_KEY", "DART_API_KEY", "DATA_GO_KR_KEY", "ANTHROPIC_API_KEY"]


HELD, SKIPPED = 4, 5   # run의 종료 코드: 발행 보류 / 이미 발행된 주라 건너뜀
EXPLORER = ROOT / "data" / "explorer.json"      # 탐색기 지난 값(새로 받지 못한 지표를 메운다)


def load_cfg() -> tuple[dict, dict, dict]:
    rd = lambda n: yaml.safe_load((ROOT / "config" / n).read_text(encoding="utf-8"))  # noqa: E731
    return rd("series.yaml"), rd("sectors.yaml"), rd("report.yaml")


def data_date_for(run_day: date) -> date:
    d = run_day - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def week_of(d: date) -> str:
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def previous(week: str, reports_dir: Path = REPORTS) -> tuple[FactSheet | None, list]:
    dirs = sorted(p for p in reports_dir.glob("*-W*") if p.name < week and (p / "factsheet.json").exists())
    if not dirs:
        return None, []
    p = dirs[-1]
    return FactSheet.load(p / "factsheet.json"), thesis.load(p / "thesis.json")


def condition_history(week: str, reports_dir: Path = REPORTS, n: int = 6) -> list[list]:
    """직전 회차부터 거꾸로 n회의 조건 키. 같은 조건이 몇 회 이어졌는지 셀 때 쓴다."""
    dirs = sorted((p for p in reports_dir.glob("*-W*") if p.name < week and (p / "thesis.json").exists()), reverse=True)
    return [[reach.key(t["falsify"]) for t in thesis.flat(thesis.load(p / "thesis.json"))] for p in dirs[:n]]


# ───────────────────────── fetch ─────────────────────────
def _public_jobs(inp: compute.Inputs):
    """(묶음, 저장 dict, 키, 로그 이름, 호출) — ECOS·관세청·수급. 재시도 때 실패한 것만 다시 부른다."""
    env = os.environ.get
    series_cfg, sectors_cfg, dd = inp.series_cfg, inp.sectors_cfg, inp.data_date
    start = date(int(series_cfg["start"][:4]) - 1, 1, 1)
    for c in series_cfg["series"]:
        if c["source"] == "ecos":
            yield ("ECOS", inp.ecos, c["id"], f"ECOS {c['id']}",
                   lambda c=c: ecos.fetch(env("ECOS_API_KEY", ""), c["stat"], c["cycle"], c["items"], start, dd))
    hs = {c["hs"] for c in series_cfg["series"] if c["source"] == "customs"}
    hs |= {d["export_hs"][k] for d in sectors_cfg["deep"] for k in ("total", "detail")}
    for h in sorted(hs):
        yield ("관세청", inp.customs, h, f"관세청 {h}", lambda h=h: customs.fetch(env("DATA_GO_KR_KEY", ""), h, start, dd))
    fl = series_cfg.get("flows")
    if fl:
        for it in fl["investors"]:
            yield ("ECOS 수급", inp.flows, it["fact"], f"ECOS 수급 {it['fact']}",
                   lambda it=it: ecos.fetch(env("ECOS_API_KEY", ""), fl["stat"], fl["cycle"], [it["code"], fl["value_code"]],
                                            date(dd.year - 2, 1, 1), dd))


def fetch_public(inp: compute.Inputs, log=print, only: set[str] | None = None) -> list[tuple]:
    """ECOS·관세청(탐색기와 매크로 Fact의 원천). KRX·DART는 받지 않는다. 실패한 작업 목록을 돌려준다.

    only: 로그 이름 집합 — 주어지면 그 작업만 다시 부른다(재시도용).
    """
    failed = []
    for job in _public_jobs(inp):
        group, store, key, name, call = job
        if only is not None and name not in only:
            continue
        store[key] = r = call()
        if not r.ok:
            failed.append(job)
            log(f"  {name}: {r.error}")
    return failed


def retry_public(inp: compute.Inputs, failed: list[tuple], log=print) -> list[tuple]:
    """연결 단계 실패는 일시 장애일 때가 많다 → KRAW_RETRY_WAIT초(기본 300) 뒤 실패분만 한 번 더."""
    if not (failed and Http.down):
        return failed
    wait = int(os.environ.get("KRAW_RETRY_WAIT", "300"))
    log(f"  연결 불가 {sorted(Http.down)} → {wait}초 뒤 실패한 {len(failed)}건 재시도")
    Http.sleep(wait)
    Http.reset()
    failed = fetch_public(inp, log, only={job[3] for job in failed})
    log(f"  재시도 결과: {'모두 성공' if not failed else f'{len(failed)}건 여전히 실패'}")
    return failed


def fetch_failure_warning(failed: list[tuple]) -> str | None:
    """실패 묶음별 건수를 한 줄로(meta.warnings·실행 요약·Issue용)."""
    if not failed:
        return None
    counts: dict[str, int] = {}
    for group, *_ in failed:
        counts[group] = counts.get(group, 0) + 1
    parts = " · ".join(f"{g} {n}건" for g, n in counts.items())
    hosts = ", ".join(sorted(Http.down)) or "없음"
    return f"데이터 수집 실패: {parts} — 해당 지표는 결측으로 발행됨(연결 불가 호스트: {hosts})"


def fetch_all(series_cfg, sectors_cfg, report_cfg, dd: date, reports_dir: Path = REPORTS, log=print) -> compute.Inputs:
    env = os.environ.get
    week = week_of(dd)
    prev_fs, prev_th = previous(week, reports_dir)
    if not report_cfg.get("opinion", True):
        prev_th = []      # 의견을 내지 않으므로 지난주 판단 점검도 없다
    inp = compute.Inputs(series_cfg, sectors_cfg, dd, week, prev=prev_fs, prev_thesis=prev_th,
                         calendar=kcal.load()["events"], thesis_history=condition_history(week, reports_dir))
    Http.reset()
    failed = fetch_public(inp, log)
    weeks = [dd - timedelta(weeks=i) for i in range(report_cfg["history_weeks"] + 1)]
    ytd = [date(dd.year - 1, 12, 31)]
    inp.krx_idx = krx.fetch_panel(env("KRX_API_KEY", ""), weeks + ytd, "index")
    years = report_cfg["valuation_history_years"]
    qends = [date(y, m, 1) - timedelta(days=1) for y in range(dd.year - years, dd.year + 1) for m in (1, 4, 7, 10)
             if date(y, m, 1) - timedelta(days=1) < dd - timedelta(days=7 * report_cfg["history_weeks"])]
    inp.krx_stk = krx.fetch_panel(env("KRX_API_KEY", ""), weeks + qends, "stock")
    codes = [s["code"] for d in sectors_cfg["deep"] for s in d["stocks"]]
    inp.dart = dart.fetch(env("DART_API_KEY", ""), codes, list(range(max(2015, dd.year - years - 1), dd.year + 1)))
    for n, r in (("KRX 업종", inp.krx_idx), ("KRX 종목", inp.krx_stk), ("DART", inp.dart)):
        log(f"  {n}: {'ok' if r.ok else r.error}")
    failed = retry_public(inp, failed, log)
    inp.fetch_warning = fetch_failure_warning(failed)  # type: ignore[attr-defined]
    return inp


# ───────────────────────── run ─────────────────────────
def run(args) -> int:
    series_cfg, sectors_cfg, report_cfg = load_cfg()
    now = datetime.now(KST)
    dd = date.fromisoformat(args.date) if args.date else data_date_for(now.date())
    week = args.week if args.week and args.week != "auto" else week_of(dd)
    out = REPORTS / week if not args.out else Path(args.out) / week
    print(f"[kraw] {week} · 데이터 기준 {dd} · {'모의 API' if args.fake_api else '실제 API'}")
    if getattr(args, "if_missing", False) and (out / "report.md").exists():
        print(f"[kraw] {week}는 이미 발행됨 → 건너뜀")
        return SKIPPED
    print("[1/5] fetch")
    inp = fetch_all(series_cfg, sectors_cfg, report_cfg, dd, out.parent)
    inp.week = week
    inp.publish_date = dd if args.fake_api else now.date()   # 늦게 내거나 다시 낼 때도 앞으로의 일정이 나오게
    print("[2/5] compute")
    fs, explorer = compute.build(inp)
    if not args.fake_api:
        explorer = compute.keep_last(explorer, EXPLORER)
    print(f"  Fact {len(fs.facts)}개 (결측 {sum(f.kind == 'missing' for f in fs.facts)})")
    site = Path(args.site) if args.site else SITE
    why = hold.reasons(inp, fs, report_cfg)
    if why:   # LLM을 부르기 전에 멈춘다. 직전 회차는 그대로 두고 사이트에 지연 사유만 띄운다.
        hold.write(out.parent, week, dd, now, why)
        render.build_site(out.parent, site, explorer if any(r.ok for r in inp.ecos.values()) else None, report_cfg)
        print(f"[kraw] 발행 보류 {week} · {why['reason']}")
        return HELD
    print("[3/5] write")
    from .writer import llm_available, make_llm, models, write_report

    wm, cm = models()
    if not args.mock_llm and not llm_available():
        print("[kraw] LLM 없음 — ANTHROPIC_API_KEY 또는 claude CLI(+CLAUDE_CODE_OAUTH_TOKEN)가 필요하다. --mock-llm 으로도 실행 가능(모의 본문이 공개되지 않게 중단)")
        return 3
    if args.mock_llm:
        from .mockllm import MockLLM

        writer = critic = MockLLM(fs)
        wm = cm = "mock-llm"
    else:
        writer, critic = make_llm(wm), make_llm(cm, max_tokens=4000)
        print(f"  LLM 백엔드: {llm_available()}")
    wr = write_report(fs, report_cfg, sectors_cfg, writer, critic)
    for line in wr.log:
        print("  " + line)
    print("[4/5] verify")
    vs = summarize(wr.checks)
    vs["critic_applied"] = wr.critic_applied
    vs["replaced"] = wr.replaced
    print(f"  {'통과' if vs['ok'] else '경고'} · 숫자 대조 {vs['numbers_ok']}/{vs['numbers_checked']}")
    out.mkdir(parents=True, exist_ok=True)
    fs.save(out / "factsheet.json")
    (out / "report.md").write_text(render.sections_to_md(wr.sections), encoding="utf-8")
    (out / "thesis.json").write_text(thesis.dump(wr.thesis), encoding="utf-8")
    (out / "verify.json").write_text(json.dumps(vs, ensure_ascii=False, indent=1), encoding="utf-8")
    meta = {"week": week, "data_date": dd.isoformat(), "generated": now.strftime("%Y-%m-%d %H:%M KST"),
            "writer": wm, "critic": cm, "mock_data": bool(args.fake_api), "mock_llm": wm == "mock-llm"}
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    for w in fs.extras.get("calendar", {}).get("warnings", []):
        print(f"  ⚠ {w}")
    meta["warnings"] = list(fs.extras.get("calendar", {}).get("warnings", []))
    fw = getattr(inp, "fetch_warning", None)
    if fw:
        print(f"  ⚠ {fw}")
        meta["warnings"].append(fw)
        meta["fetch_failed"] = True
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    hold.clear(out.parent)
    print("[5/5] render")
    render.build_site(out.parent, site, explorer, report_cfg)
    print(f"[kraw] 완료 → {out} · {site / 'index.html'}")
    return 0


def dry_run(args) -> int:
    """모의 API(합성 데이터) + 모의 LLM으로 전체 파이프라인. 결과는 임시 경로(.dryrun/)에만 쓴다."""
    sys.path.insert(0, str(ROOT / "tests" / "fixtures"))
    from fake_api import TODAY, FakeSession  # type: ignore

    Http.session = FakeSession(date.fromisoformat(args.date) if args.date else TODAY)
    Http.sleep = staticmethod(lambda s: None)
    for k in KEYS[:4]:
        os.environ.setdefault(k, "dry-run-fake-key")
    args.fake_api = True
    args.mock_llm = args.mock_llm or not os.environ.get("ANTHROPIC_API_KEY")
    args.date = args.date or TODAY.isoformat()
    args.out = args.out or str(ROOT / ".dryrun" / "reports")
    args.site = args.site or str(ROOT / ".dryrun" / "site")
    return run(args)


# ───────────────────────── doctor ─────────────────────────
def doctor(args) -> int:
    """모든 키·엔드포인트·코드·업종명을 실제 호출로 점검. API 변경을 보고서 실패 전에 발견한다."""
    series_cfg, sectors_cfg, report_cfg = load_cfg()
    env = os.environ.get
    lines, bad = ["# kraw doctor", "", f"점검 시각: {datetime.now(KST):%Y-%m-%d %H:%M KST}", "", "## 키"], 0
    for k in KEYS[:4]:
        ok = bool(env(k))
        bad += not ok
        lines.append(f"- {'✅' if ok else '❌'} `{k}` {'등록됨' if ok else '없음 — SETUP.md 참고'}")
    llm_keys = [k for k in ("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN") if env(k)]
    lines.append(f"- {'✅' if llm_keys else '⚠️'} LLM 인증: {', '.join(f'`{k}`' for k in llm_keys) or '없음(로컬 claude 로그인에 의존)'}")
    dd = data_date_for(datetime.now(KST).date())
    lines += ["", "## ECOS 통계코드"]
    ek = env("ECOS_API_KEY") or "sample"  # 키가 없어도 ECOS 공개 sample 키(10건)로 코드는 점검한다
    if ek == "sample":
        lines.append("- ℹ ECOS_API_KEY 없음 → 공개 sample 키로 코드만 점검(최근 10건)")
    for c in series_cfg["series"]:
        if c["source"] != "ecos":
            continue
        back = {"D": 20, "M": 400, "Q": 800}[c["cycle"]]
        r = ecos.fetch(ek, c["stat"], c["cycle"], c["items"], dd - timedelta(days=back), dd, rows=10 if ek == "sample" else 1000)
        bad += not r.ok
        lines.append(f"- {'✅' if r.ok else '❌'} {c['id']} {c['stat']}/{'/'.join(c['items'])}: " + ((f"최신 {r.as_of}" if ek != "sample" else "응답·코드 확인") if r.ok else r.error))
    lines += ["", "## KRX 업종명 매핑"]
    if env("KRX_API_KEY"):
        try:
            names = krx.index_names(env("KRX_API_KEY"), dd)
            want = [sectors_cfg["benchmark"]["krx_name"]] + [s["krx_name"] for s in sectors_cfg["sectors"]]
            miss = [w for w in want if w not in names]
            bad += bool(miss) or not names
            lines.append(f"- 응답 지수 {len(names)}개, 매핑 불일치 {len(miss)}개 {miss if miss else ''}")
            stk = krx.fetch_panel(env("KRX_API_KEY"), [dd], "stock")
            codes = [s["code"] for d in sectors_cfg["deep"] for s in d["stocks"]]
            have = set(stk.data["code"]) if stk.ok else set()
            miss_s = [c for c in codes if c not in have]
            bad += bool(miss_s)
            lines.append(f"- 유가증권 일별매매: {'ok' if stk.ok else stk.error}; 심층 종목 중 미확인 {miss_s}")
        except Exception as e:  # noqa: BLE001
            bad += 1
            lines.append(f"- ❌ {str(e).replace(env('KRX_API_KEY'), '***')}")
    else:
        lines.append("- ⏭ 키 없음")
    lines += ["", "## DART"]
    if env("DART_API_KEY"):
        codes = [s["code"] for d in sectors_cfg["deep"] for s in d["stocks"]]
        r = dart.fetch(env("DART_API_KEY"), codes, [dd.year - 1])
        bad += not r.ok or bool(r.error)
        lines.append(f"- {'✅' if r.ok else '❌'} fnlttMultiAcnt {dd.year - 1}: {r.error or 'ok'}")
    else:
        lines.append("- ⏭ 키 없음")
    lines += ["", "## 관세청 HS"]
    if env("DATA_GO_KR_KEY"):
        for h in sorted({d["export_hs"][k] for d in sectors_cfg["deep"] for k in ("total", "detail")}):
            r = customs.fetch(env("DATA_GO_KR_KEY"), h, dd - timedelta(days=120), dd)
            bad += not r.ok
            lines.append(f"- {'✅' if r.ok else '❌'} HS {h}: " + (f"최신 {r.as_of}" if r.ok else r.error))
    else:
        lines.append("- ⏭ 키 없음")
    lines += ["", "## LLM"]
    from .writer import llm_available, make_llm, models

    backend = llm_available()
    if backend is None:
        bad += 1
        lines.append("- ❌ ANTHROPIC_API_KEY도 claude CLI도 없음")
    else:
        for mdl in models():
            try:
                out = make_llm(mdl, max_tokens=50).complete(["한 단어로만 답한다."], "ok 라고만 답하라")
                lines.append(f"- ✅ [{backend}] 모델 `{mdl}` 응답: {out[:20]!r}")
            except Exception as e:  # noqa: BLE001
                bad += 1
                lines.append(f"- ❌ [{backend}] 모델 `{mdl}`: {str(e)[:200]}")
    lines += ["", f"**결과: {'정상' if not bad else f'문제 {bad}건'}**"]
    text = "\n".join(lines)
    print(text)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    return 1 if bad else 0


def sectors(args) -> int:
    """KRX 응답의 지수명 전체를 저장하고 sectors.yaml과 대조한다(업종명은 하드코딩하지 않는다)."""
    _, sectors_cfg, _ = load_cfg()
    dd = data_date_for(datetime.now(KST).date())
    names = krx.index_names(os.environ.get("KRX_API_KEY", ""), dd)
    if not names:
        print("KRX 응답 없음 (KRX_API_KEY 확인)")
        return 1
    p = ROOT / "config" / "krx_index_names.yaml"
    p.write_text(f"# KRX kospi_dd_trd 응답의 IDX_NM 전체 ({dd} 기준, `python -m kraw sectors`로 생성)\n"
                 + yaml.safe_dump(names, allow_unicode=True), encoding="utf-8")
    want = [sectors_cfg["benchmark"]["krx_name"]] + [s["krx_name"] for s in sectors_cfg["sectors"]]
    print(f"저장: {p} ({len(names)}개)\n일치하지 않는 sectors.yaml 업종명: {[w for w in want if w not in names]}")
    return 0


def decide_cmd(args) -> int:
    """이번 달 비중을 다시 계산해 reports/decision.json에 쓴다. 자료를 못 받으면 지난 결정을 그대로 둔다."""
    from . import decide, longrun
    from .writer import llm_available, make_llm, models

    now = datetime.now(KST)
    dd = date.fromisoformat(args.date) if args.date else data_date_for(now.date())
    Http.reset()
    kr, err = longrun.fetch(dd)
    need = {"kospi", "div", "ktb3", "ktb10", "cd91", "usd"}
    if need & set(err):
        print(f"[kraw] 비중 계산 보류: {', '.join(sorted(need & set(err)))} 자료 없음. 지난 결정을 유지한다")
        return HELD
    longrun.save(kr)
    if w := decide.refresh_us():
        print(f"  ⚠ {w}")
    stk = krx.fetch_panel(os.environ.get("KRX_API_KEY", ""), [dd], "stock")
    if not stk.ok:
        print(f"  ⚠ KRX 종목: {stk.error}")
    prev = decide.read(REPORTS)
    dec = decide.build(longrun.load(), decide.load_us(), dd, stk.data if stk.ok else None, prev)
    weeks = sorted(p for p in REPORTS.glob("*-W*") if (p / "factsheet.json").exists())
    if args.no_llm or not llm_available():
        dec["contra"] = None
    else:
        try:
            dec["contra"] = decide.contra(dec, FactSheet.load(weeks[-1] / "factsheet.json"), make_llm(models()[0], max_tokens=4000))
        except Exception as e:  # noqa: BLE001 — 반대 의견이 없어도 비중은 발행한다
            print(f"  ⚠ 반대 의견: {type(e).__name__}: {str(e)[:200]}")
            dec["contra"] = None
    decide.save(REPORTS, dec, now)
    print(f"[kraw] 비중 {dec['target']} · 근거 월 {dec['month']} · 반대 의견 {len((dec['contra'] or {}).get('objections', []))}개")
    return 0


def load_dotenv(path: Path = ROOT / ".env") -> None:
    """로컬 실행용: .env(커밋 안 됨)의 키를 환경변수로. 이미 설정된 값은 덮지 않는다."""
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            k, sep, v = line.partition("=")
            if sep and k.strip() and not k.startswith("#") and v.strip():
                os.environ.setdefault(k.strip(), v.strip())


def main(argv=None) -> int:
    load_dotenv()
    ap = argparse.ArgumentParser(prog="kraw", description="한국 주간 전략 보고서")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("run", "dry-run"):
        p = sub.add_parser(name)
        p.add_argument("--week", default="auto")
        p.add_argument("--date", help="데이터 기준일 YYYY-MM-DD (기본: 실행일 직전 평일)")
        p.add_argument("--mock-llm", action="store_true")
        p.add_argument("--if-missing", action="store_true", help="이 주 보고서가 이미 있으면 아무것도 하지 않는다(재시도 예약용)")
        p.add_argument("--out")
        p.add_argument("--site")
    d = sub.add_parser("doctor")
    d.add_argument("--out")
    sub.add_parser("sectors")
    dc = sub.add_parser("decide", help="이번 달 비중을 다시 계산한다(ECOS·KRX·미국 월자료, AI 반대 의견)")
    dc.add_argument("--date")
    dc.add_argument("--no-llm", action="store_true")
    c = sub.add_parser("check-site", help="생성된 사이트의 필수 섹션·순서·각주·미검증 표시 검사")
    c.add_argument("--site")
    r = sub.add_parser("render", help="reports/에서 사이트만 다시 생성")
    r.add_argument("--site")
    r.add_argument("--explorer", action="store_true", help="ECOS·관세청을 다시 받아 지표 탐색기도 생성(LLM·KRX 호출 없음)")
    a = ap.parse_args(argv)
    if a.cmd == "run":
        a.fake_api = False
        return run(a)
    if a.cmd == "dry-run":
        return dry_run(a)
    if a.cmd == "doctor":
        return doctor(a)
    if a.cmd == "sectors":
        return sectors(a)
    if a.cmd == "decide":
        return decide_cmd(a)
    if a.cmd == "check-site":
        site = Path(a.site) if a.site else SITE
        bad = 0
        from . import decision_page

        for p in [site / "index.html", *sorted(site.glob("report.html")), *sorted(site.glob("performance.html")), *sorted((site / "w").glob("*.html"))]:
            text = p.read_text(encoding="utf-8")
            probs = decision_page.check(text) if 'id="sec-mix"' in text else decision_page.check(text, "performance") if p.name == "performance.html" else render.check_page(text)
            bad += bool(probs)
            print(f"{'FAIL' if probs else 'OK  '} {p.relative_to(site)} {'; '.join(probs)}")
        if (site / "explore.html").exists():
            probs = render.check_explorer((site / "explore.html").read_text(encoding="utf-8"))
            bad += bool(probs)
            print(f"{'FAIL' if probs else 'OK  '} explore.html {'; '.join(probs)}")
        return 1 if bad else 0
    series_cfg, sectors_cfg, report_cfg = load_cfg()
    explorer = None
    if a.explorer:  # 최신 보고서의 데이터 기준일로 탐색기만 다시 만든다
        weeks = sorted(p for p in REPORTS.glob("*-W*") if (p / "meta.json").exists())
        if weeks:
            dd = date.fromisoformat(json.loads((weeks[-1] / "meta.json").read_text(encoding="utf-8"))["data_date"])
            inp = compute.Inputs(series_cfg, sectors_cfg, dd, weeks[-1].name)
            failed = retry_public(inp, fetch_public(inp))
            if failed:          # 한국은행이 가끔 빈 응답을 준다 → 잠시 뒤 그 지표만 한 번 더
                Http.sleep(20)
                fetch_public(inp, only={job[3] for job in failed})
            monthly, _, err = compute.build_series(inp)
            explorer = compute.keep_last(compute.explorer_json(inp, monthly, err), EXPLORER)
    render.build_site(REPORTS, Path(a.site) if a.site else SITE, explorer, report_cfg)
    print(f"[kraw] 사이트 생성 → {Path(a.site) if a.site else SITE}{' (탐색기 포함)' if explorer else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
