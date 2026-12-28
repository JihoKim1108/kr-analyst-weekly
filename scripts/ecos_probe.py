"""ECOS 통계표·항목 목록 조회(개발용). 키 값은 출력하지 않는다."""
import os, sys, json, urllib.request
K=os.environ["ECOS_API_KEY"]
def get(p):
    try: return json.load(urllib.request.urlopen(f"https://ecos.bok.or.kr/api/{p.replace('KEY',K)}",timeout=60))
    except Exception as e: return {"err":str(e).replace(K,"***")}
t=get("StatisticTableList/KEY/json/kr/1/2000/").get("StatisticTableList",{}).get("row",[])
for r in t:
    if any(w in r["STAT_NAME"] for w in ("주식","주가","수출물가","수출금액지수","수출물량","배당","통관","수익률","금")) and r.get("SRCH_YN")=="Y": print("T",r["STAT_CODE"],r["CYCLE"],r["STAT_NAME"])
for s in sys.argv[1:]:
    rows=get(f"StatisticItemList/KEY/json/kr/1/2000/{s}").get("StatisticItemList",{}).get("row",[])
    print("##",s,len(rows))
    for r in rows:
        if len(rows)<60 or any(w in r["ITEM_NAME"] for w in ("반도체","D램","DRAM","메모리","총지수","주가","KOSPI")): print("I",s,r["ITEM_CODE"],r["CYCLE"],r["START_TIME"],r["END_TIME"],r["DATA_CNT"],r["ITEM_NAME"],r.get("GRP_NAME"),r.get("UNIT_NAME"))
