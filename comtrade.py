"""UN Comtrade public annual HS import preview, independent of WTO credentials."""
from time import sleep
import requests
import math
from urllib.parse import urlencode
import storage

from tariffs import PRODUCTS
from markets import MARKETS

URL = "https://comtradeapi.un.org/public/v1/preview/C/A/HS"
# UN Comtrade uses different reporting areas for India and the United States.
REPORTERS = {{"356":699, "840":842}.get(code, int(code)): name for code,name in MARKETS.items()}


def params(year, hs, reporters):
    return dict(period=year, reporterCode=",".join(map(str,reporters)), cmdCode=hs,
                flowCode="M", partner2Code=0, customsCode="C00", motCode=0,
                maxRecords=500, includeDesc="true")


def fetch(query):
    for attempt in range(3):
        response = requests.get(URL, params=query, timeout=40, allow_redirects=False)
        if response.status_code == 429 and attempt < 2:
            delay = response.headers.get("Retry-After", "15")
            if not delay.isdigit() or int(delay) > 120:
                raise ValueError("defer until next quota window")
            sleep(max(10, int(delay)))
            continue
        if response.status_code != 200:
            raise ValueError(f"UN Comtrade HTTP {response.status_code}")
        result = response.json()
        rows = result["data"]
        if result.get("error") or not isinstance(rows,list) or len(rows) != result["count"]:
            raise ValueError("inconsistent preview")
        return rows


def validate(query, rows):
    records = {}
    for row in rows:
        reporter, partner = row["reporterCode"], row["partnerCode"]
        amount = row["primaryValue"]
        if not (str(reporter) in query["reporterCode"].split(",") and type(partner) is int
                and partner >= 0 and row["cmdCode"] == query["cmdCode"]
                and row["refYear"] == query["period"] and row["flowCode"] == "M"
                and row["freqCode"] == "A" and row["typeCode"] == "C"
                and row["customsCode"] == "C00" and row["motCode"] == 0
                and row["partner2Code"] == 0 and row["classificationCode"] == "H6"
                and type(amount) in (float,int) and math.isfinite(amount) and amount >= 0):
            raise ValueError("invalid annual HS import record")
        key = f"{reporter}:{row['refYear']}:{row['cmdCode']}:{partner}"
        if key in records:
            raise ValueError("duplicate partner")
        records[key] = row
    return records


def sync(year, get=fetch):
    queries = [params(y, hs, REPORTERS) for hs in PRODUCTS for y in (year-1,year)]
    run = storage.begin("comtrade","query",{"year":year,"queries":queries})
    records = {}
    first = True

    def load(query):
        nonlocal first
        if not first and get is fetch:
            sleep(5)
        first = False
        rows = get(query)
        if len(rows) >= 500:
            codes = query["reporterCode"].split(",")
            if len(codes) < 2:
                raise ValueError("truncated preview")
            middle = len(codes)//2
            for part in (codes[:middle], codes[middle:]):
                load(dict(query,reporterCode=",".join(part)))
            return
        records.update(validate(query, rows))

    try:
        for query in queries:
            load(query)
        if not any(r["partnerCode"] == 0 and r["refYear"] == year for r in records.values()):
            raise ValueError("no current annual totals")
        storage.publish(run,records,"limited")
        return run,len(records)
    except Exception:
        storage.fail(run)
        raise


def summarize(rows, year):
    groups = {}
    for row in rows:
        key = (row["reporterCode"],row["cmdCode"],row["refYear"])
        groups.setdefault(key,{})[row["partnerCode"]] = row

    def measure(group):
        if not group or 0 not in group:
            return None
        total = group[0]["primaryValue"]
        parts = [r for k,r in group.items() if k]
        balanced = bool(parts) and math.isclose(math.fsum(r["primaryValue"] for r in parts),
                                              total, rel_tol=1e-6, abs_tol=1.0)
        sa = group.get(682,{}).get("primaryValue")
        share = 100 * sa / total if total and sa is not None and balanced else None
        competitors = sorted((r for r in parts if r["partnerCode"] != 682),
                             key=lambda r: -r["primaryValue"])
        top = [dict(name=r.get("partnerDesc") or str(r["partnerCode"]),
                    value=r["primaryValue"], share=100*r["primaryValue"]/total)
               for r in competitors[:3]] if balanced and total else []
        return dict(total=total, saudi=sa, share=share, balanced=balanced, competitors=top)

    result = []
    for market, name in REPORTERS.items():
        for hs, product in PRODUCTS.items():
            current = measure(groups.get((market,hs,year)))
            prior = measure(groups.get((market,hs,year-1)))
            if not current:
                continue
            growth = delta = None
            if prior and prior["total"]:
                growth = 100*(current["total"]/prior["total"]-1)
                if current["share"] is not None and prior["share"] is not None:
                    delta = current["share"]-prior["share"]
            result.append(dict(market=market,country=name,hs=hs,product=product,**current,
                               prior=prior,growth=growth,change=delta,
                               source=URL+"?"+urlencode(params(year,hs,[market]))))
    return sorted(result,key=lambda r:-r["total"])


def latest():
    if not storage.configured():
        return None
    with storage.connect() as db:
        result = db.execute("""SELECT id,parameters,finished,count FROM trade.runs
                  WHERE source='comtrade' AND state='limited' ORDER BY id DESC LIMIT 1""").fetchone()
        if not result:
            return None
        run, query, at, count = result
        rows = db.execute("""SELECT payload FROM trade.members JOIN trade.versions
                             USING(source,identity_key,checksum) WHERE run_id=%s""", (run,)).fetchall()
        failed = db.execute("""SELECT 1 FROM trade.runs WHERE source='comtrade'
                              AND id>%s AND state='failed' LIMIT 1""", (run,)).fetchone()
    if len(rows) != count:
        raise ValueError("archive count mismatch")
    year = query["year"]
    return dict(year=year,run=run,count=count,retrieved=at.isoformat(),latest_failed=bool(failed),
                rows=summarize([row[0] for row in rows],year), markets=REPORTERS, products=PRODUCTS)
