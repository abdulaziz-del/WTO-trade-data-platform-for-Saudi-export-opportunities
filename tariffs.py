"""Annual HS6 MFN simple averages. These observations have no origin preference."""
import math
from urllib.parse import urlencode

from markets import MARKETS, URL
import storage

PRODUCTS = {"080410":"تمور", "390110":"بولي إيثيلين بكثافة نوعية أقل من 0.94",
            "310210":"يوريا", "760110":"ألمنيوم غير مخلوط", "290110":"هيدروكربونات أليفاتية مشبعة",
            "270900":"زيوت نفط خام", "300490":"أدوية أخرى ضمن البند 3004"}
INDICATOR = "HS_A_0010"


def validate(rows, years):
    records = {}
    for r in rows:
        hs, market, year = r["ProductOrSectorCode"], r["ReportingEconomyCode"], r["Year"]
        value = r["Value"]
        if not (r["IndicatorCode"] == INDICATOR and market in MARKETS and hs in PRODUCTS
                and r["ProductOrSectorClassificationCode"] == "HS"
                and r["PartnerEconomyCode"] is None and r["UnitCode"] == "PCT"
                and r["PeriodCode"] == "A" and type(year) is int and year in years
                and (value is None or (type(value) in (float, int) and math.isfinite(value) and value >= 0))):
            raise ValueError("unexpected tariff dimensions")
        key = f"{market}:{hs}:{year}"
        if key in records:
            raise ValueError("duplicate tariff row")
        records[key] = r
    return records


def sync(get, year):
    years = list(range(year-2, year+1))
    params = dict(i=INDICATOR, r=",".join(MARKETS), pc=",".join(PRODUCTS),
                  ps=",".join(map(str, years)))
    run = storage.begin("mfn", "query", params)
    try:
        count = int(get(URL+"_count", params))
        if not 0 < count <= len(MARKETS)*len(PRODUCTS)*len(years):
            raise ValueError("invalid count")
        rows = get(URL, dict(params, fmt="json", max=200))["Dataset"]
        records = validate(rows, years)
        if len(records) != count:
            raise ValueError("incomplete tariff response")
        storage.publish(run, records, "limited")
        return run, count
    except Exception:
        storage.fail(run)
        raise


def latest():
    if not storage.configured():
        return None
    with storage.connect() as db:
        result = db.execute("""SELECT id,parameters,finished,count FROM trade.runs
             WHERE source='mfn' AND state='limited' ORDER BY id DESC LIMIT 1""").fetchone()
        if not result:
            return None
        run, params, finished, count = result
        rows = db.execute("""SELECT payload FROM trade.members JOIN trade.versions
             USING(source,identity_key,checksum) WHERE run_id=%s ORDER BY ordinal""", (run,)).fetchall()
        failed = db.execute("""SELECT 1 FROM trade.runs WHERE source='mfn'
             AND id>%s AND state='failed' LIMIT 1""", (run,)).fetchone()
    if len(rows) != count:
        raise ValueError("stored row count mismatch")
    return dict(tariffs=[r[0] for r in rows], source=URL+"?"+urlencode(dict(params,fmt="json",max=200)),
                indicator=INDICATOR, run=run, retrieved=finished.isoformat(), products=PRODUCTS,
                markets=MARKETS, years=params["ps"].split(","), last_update_failed=bool(failed),
                coverage="limited", verified=False)
