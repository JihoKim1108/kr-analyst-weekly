"""--mock-llm: ANTHROPIC_API_KEY 없이 파이프라인을 끝까지 돌리기 위한 결정적 모의 응답.

Fact Sheet에서 문장을 기계적으로 만든다. 분석의 질이 아니라 형식·검증·렌더링을 시험하는 용도다.
"""
from __future__ import annotations

import json
import re

from .factsheet import Fact, FactSheet


def _v(f: Fact, key: str | None = None, sign: bool = False) -> str:
    x = f.value if key is None else f.context.get(key)
    if x is None:
        return "결측"
    if isinstance(x, str):
        return x
    s = f"{x:,.{f.digits}f}" if f.digits else f"{x:,.0f}"
    return ("+" + s if sign and x > 0 else s)


class MockLLM:
    model = "mock-llm"

    def __init__(self, fs: FactSheet):
        self.fs = fs
        self.calls = 0

    def complete(self, system: list[str], user: str) -> str:
        self.calls += 1
        if system and system[0].startswith("너는 증권사 리서치센터의 컴플라이언스"):
            return '{"issues": []}'
        m = re.search(r"# 섹션: ([^\n]+)", user)
        sec = m.group(1) if m else ""
        if "지난주" in sec:
            return self.review()
        if "매크로" in sec:
            return self.macro()
        if "섹터 로테이션" in sec:
            return self.sector()
        if "심층" in sec:
            return self.deep(user)
        if "체크리스트" in sec:
            return self.risk()
        return self.summary()

    def _f(self, prefix):
        return [f for f in self.fs.facts if f.id.startswith(prefix)]

    def review(self):
        ts = self._f("T")
        if not ts:
            return "## 지난주 판단 점검\n\n[관찰] 지난주 판단 없음 — 이번 주부터 점검을 시작한다."
        out = ["## 지난주 판단 점검"]
        for t in ts:
            if t.value is None:
                out.append(f"[관찰] {t.label}은 점검할 수 없다. 근거 지표가 결측이다[{t.id}].")
                continue
            verdict = "폐기" if t.context.get("triggered", "").startswith("충족") else "유지"
            stale = " 다만 새 데이터가 없어 재확인이 아니라 이월이다." if t.context.get("data") == "새 데이터 없음" else ""
            out.append(f"[관찰] {t.context['condition']} 조건은 현재 값 {_v(t)}로 {t.context['triggered']}이다[{t.id}]. "
                       f"판단은 {verdict}한다.{stale}")
        return "\n\n".join(out)

    def macro(self):
        ms = self._f("M")
        new = [f for f in ms if f.released_this_week and f.kind != "missing" and len(f.as_of or "") == 7]
        out = ["## 매크로: 모의 응답 — 지표를 기계적으로 나열", "### 이번 주 새로 발표된 지표"]
        out.append(" ".join(f"{f.label}는 {_v(f)}{f.unit}로 직전 {_v(f, 'prev')}{f.unit}였다[{f.id}]." for f in new)
                   or "이번 주 새로 발표된 월간 지표는 없다.")
        out[-1] = "[관찰] " + out[-1]
        out.append("### 누적 추세")
        lines = []
        for f in ms:
            if f.kind == "missing":
                lines.append(f"{f.label}는 결측이다.")
            elif "prev_week" in f.context:
                lines.append(f"{f.label}는 {_v(f)}{f.unit}로 전주 {_v(f, 'prev_week')}{f.unit}에서 움직였다[{f.id}].")
            elif f not in new:
                lines.append(f"{f.label}는 {_v(f)}{f.unit}로 3개월 평균 {_v(f, '3m_avg')}{f.unit}와 비교된다[{f.id}].")
        out.append("[관찰] " + " ".join(lines))
        out.append("### 수급")
        fl = [f for f in self._f("F") if f.kind != "missing"]
        out.append("[관찰] " + (" ".join(f"{f.as_of} {f.label}는 {_v(f)}조원, 12개월 누적 {_v(f, 'sum_12m')}조원이다[{f.id}]." for f in fl)
                                or "투자자별 수급은 결측이다."))
        out.append("[주식 함의] 모의 응답이므로 함의는 서술하지 않는다. 지표 사이의 인과는 확인하지 않았다.")
        return "\n\n".join(out)

    def sector(self):
        g = {f.id: f for f in self._f("S")}
        out = ["## 섹터 로테이션: 모의 응답"]
        sents = []
        from .verify import leaders_line
        if leaders_line(self.fs):
            sents.append(leaders_line(self.fs))
        if "S01" in g and g["S01"].kind != "missing":
            sents.append(f"코스피는 주간 {_v(g['S01'])}% 움직였다[S01].")
        if "S02" in g:
            sents.append(f"코스피보다 주간 수익률이 높았던 업종은 {g['S02'].context.get('total')}개 중 {_v(g['S02'])}개다[S02].")
        for k in ("S03", "S04"):
            if k in g:
                sents.append(f"{g[k].label}이며 값은 {_v(g[k])}다[{k}].")
        out.append("[관찰] " + " ".join(sents[:5]) if sents else "[관찰] 업종 데이터는 결측이다.")
        return "\n\n".join(out)

    def deep(self, user):
        name = re.search(r"## 심층: ([^\n`]+)", user).group(1).strip() if "## 심층:" in user else "반도체"
        d = {f.id: f for f in self._f("D")}
        rel = d.get("D02")
        stance = "중립" if rel is None or rel.value is None else ("우호" if rel.value > 0 else "비우호")
        facts_only = "사실과 그 뜻만 쓴다" in user
        out = [f"## 심층: {name}"] + ([] if facts_only else [f"시각: {stance}"]) + ["### 현황"]
        s = []
        if d.get("D01") and d["D01"].kind != "missing":
            s.append(f"바스켓은 주간 {_v(d['D01'])}%, 3개월 {_v(d['D01'], '3m')}% 움직였다[D01].")
        if rel and rel.value is not None:
            s.append(f"코스피 대비 3개월 상대수익률은 {_v(rel)}%p다[D02].")
        out.append("[관찰] " + (" ".join(s) or "섹터 수익률은 결측이다."))
        out.append("### 수출: 가격인가 물량인가")
        d5 = d.get("D05")
        if d5 and d5.kind != "missing":
            out.append(f"[관찰] 단가 대용치는 전년 대비 {_v(d5)}%, 중량은 {_v(d5, 'weight_yoy')}% 변했다[D05]. "
                       "단가 대용치는 금액을 중량으로 나눈 값이라 제품 구성 변화에도 움직이며 실제 판가가 아니다.")
            if d.get("D06") and d["D06"].value == "없음":
                out.append("[해석] 이번 주 신규 수출 데이터가 없으므로 판단 유지(새 정보 없음)다[D06].")
        else:
            out.append("[관찰] 수출 분해 데이터는 결측이다.")
        out.append("### 밸류에이션: PBR 밴드와 이익률 사이클")
        if d.get("D03") and d["D03"].kind != "missing":
            out.append(f"[관찰] 섹터 PBR은 {_v(d['D03'])}배로 {d['D03'].context.get('band_pos') or '밴드 위치 산출 불가'}다[D03].")
        else:
            out.append("[관찰] 밸류에이션은 결측이다.")
        if d.get("D07") and d["D07"].kind != "missing":
            out.append(f"[관찰] 섹터 영업이익률은 {d['D07'].as_of} {_v(d['D07'])}%이고 2016년 이후 백분위는 {_v(d['D07'], 'pct_rank')}다[D07]. "
                       "[해석] 수출 증가는 실적 개선의 필요조건이지만 충분조건은 아니다.")
        if facts_only:
            return "\n\n".join(out + ["### 다른 지표와의 관계\n\n[해석] 수출과 섹터 주가가 함께 움직이는지는 이 데이터로 인과를 확인할 수 없다."])
        out.append("### 매크로 연결\n\n[해석] 수출과 섹터 상대강도가 함께 움직이는지는 이 데이터로 인과를 확인할 수 없다.")
        out.append("### 반증 조건\n\n[전망] 기본 반증 조건을 다음 주에 기계적으로 점검한다.")
        th = {}
        for ko in ("상향", "하향"):
            fd = re.search(rf"기본 반증 조건 후보\({ko}\): ([^\n]+)", user)
            th[ko] = []
            for part in (fd.group(1).split("; ") if fd else []):
                mm = re.match(r"(.+) (<=|>=|<|>) (-?[\d.]+)$", part.strip())
                if mm:
                    th[ko].append({"claim": f"{name} 시각 {stance}", "fact_label": mm.group(1), "op": mm.group(2),
                                   "threshold": float(mm.group(3)), "keep_reason": "모의 응답"})
        g = {"sector": "semis", "stance": stance, "claim": f"{name} 시각 {stance}",
             "upgrade": {"logic": "any", "conditions": th["상향"]}, "downgrade": {"logic": "any", "conditions": th["하향"]}}
        return "\n\n".join(out) + "\n\n```json\n" + json.dumps(g, ensure_ascii=False) + "\n```"

    def risk(self):
        g = {f.id: f for f in self.fs.facts}
        items = []
        for e in self._f("E")[:2]:
            items.append(f"**{e.label.replace('다음 주 일정: ', '')}**: {e.value}에 나온다[{e.id}]. 결과가 금리·환율로 이어지는지 확인한다.")
        for fid, why in (("M14", "관세청 확정치 갱신 여부를 확인한다"), ("M02", "단기금리 방향을 확인한다"), ("D03", "밸류에이션 부담을 확인한다")):
            f = g.get(fid)
            if f and f.kind != "missing":
                items.append(f"**{f.label}**: 현재 {_v(f)}{f.unit}이다[{fid}]. {why}.")
            elif f:
                items.append(f"**{f.label}**: 결측. 소스 복구를 확인한다.")
        return "## 다음 주 체크리스트\n\n" + "\n".join(f"{i}. {t}" for i, t in enumerate(items, 1))

    def summary(self):
        g = {f.id: f for f in self.fs.facts}
        b = []
        if g.get("S01") and g["S01"].kind != "missing":
            from .verify import kospi_line
            b.append("- " + kospi_line(self.fs))
        else:
            b.append("- 업종 데이터는 결측이다.")
        b.append(f"- 국고채 3년은 {_v(g['M02'])}%다[M02]." if g.get("M02") and g["M02"].kind != "missing" else "- 금리 데이터는 결측이다.")
        b.append(f"- 메모리 수출 증가율은 {_v(g['M14'])}%다[M14]." if g.get("M14") and g["M14"].kind != "missing" else "- 수출 데이터는 결측이다.")
        rel = g.get("D02")
        stance = "중립" if rel is None or rel.value is None else ("우호" if rel.value > 0 else "비우호")
        return f"# 모의 보고서 — 파이프라인 점검용\n\n" + "\n".join(b) + f"\n\n결론: 이번 주 모의 응답이다."
