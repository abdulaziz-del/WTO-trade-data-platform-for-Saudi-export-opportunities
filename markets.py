"""First-pass market research using comparable annual WTO SITC aggregates."""
import math
from datetime import datetime, timezone
from urllib.parse import urlencode

import storage

URL = "https://api.wto.org/timeseries/v1/data"
IMPORT = "ITS_MTV_AM"
EXPORT = "ITS_MTV_AX"
MARKETS = {"156":"الصين", "356":"الهند", "392":"اليابان", "410":"كوريا الجنوبية",
           "784":"الإمارات", "818":"مصر", "840":"الولايات المتحدة"}
GROUPS = {"AG":"منتجات زراعية", "AGFO":"أغذية", "MA":"مصنوعات", "MACH":"كيماويات",
          "MACHPH":"أدوية", "MACL":"ملابس", "MAIS":"حديد وصلب", "MAMT":"آلات ومعدات نقل",
          "MAMTAU":"منتجات السيارات", "MAMTOF":"معدات مكتبية واتصالات",
          "MAMTOTEP":"معدات معالجة البيانات", "MAMTOTIC":"دوائر متكاملة ومكونات إلكترونية",
          "MAMTOTTL":"معدات اتصالات", "MAMTTE":"معدات نقل", "MATE":"منسوجات",
          "MI":"وقود ومنتجات تعدين", "MIFU":"وقود"}


def queries(year):
    for indicator, reporters in [(IMPORT, list(MARKETS)), (EXPORT, ["000", "682", *MARKETS])]:
        yield dict(i=indicator, r=",".join(reporters), p="000", ps=f"{year-1},{year}")


def validate(rows, query):
    result = {}
    for row in rows:
        code = row["ProductOrSectorCode"]
        reporter = row["ReportingEconomyCode"]
        year = row["Year"]
        value = row["Value"]
        if not (row["IndicatorCode"] == query["i"] and reporter in query["r"].split(",")
                and row["PartnerEconomyCode"] == "000" and row["PeriodCode"] == "A"
                and row["ProductOrSectorClassificationCode"] == "SITC3"
                and row["UnitCode"] == "USM" and type(year) is int
                and str(year) in query["ps"].split(",") and isinstance(code, str) and code
                and type(value) in (int, float) and math.isfinite(value) and value >= 0):
            raise ValueError("incompatible observation")
        key = f"{query['i']}:{reporter}:{year}:{code}"
        if key in result:
            raise ValueError("duplicate observation")
        result[key] = row
    for reporter in query["r"].split(","):
        for year in query["ps"].split(","):
            if not result.get(f"{query['i']}:{reporter}:{year}:TO", {}).get("Value"):
                raise ValueError("missing total")
    return result


def sync(get, year):
    requests = list(queries(year))
    run = storage.begin("market", "query", {"year":year, "queries":requests})
    try:
        records = {}
        for query in requests:
            count = int(get(URL+"_count", query))
            if not 0 < count <= 500:
                raise ValueError("unexpected source size")
            rows = get(URL, dict(query, fmt="json", max=500))["Dataset"]
            if len(rows) != count:
                raise ValueError("incomplete batch")
            records.update(validate(rows, query))
        storage.publish(run, records, "current")
        return run, len(records)
    except Exception:
        storage.fail(run)
        raise


def percent(current, previous):
    return round(100 * (current / previous - 1), 2) if previous else None


def compare(records, year, stale=False):
    def row(indicator, reporter, code, period=year):
        return records.get(f"{indicator}:{reporter}:{period}:{code}")
    results = []
    for code, label in GROUPS.items():
        base = [row(EXPORT, "682", code), row(EXPORT, "682", "TO"),
                row(EXPORT, "000", code), row(EXPORT, "000", "TO")]
        if not all(base):
            continue
        sa, sa_total, world, world_total = [x["Value"] for x in base]
        if not (sa_total and world and world_total):
            continue
        rca = (sa / sa_total) / (world / world_total)
        peers = [dict(name=name, exports=r["Value"], flag=r.get("ValueFlag"))
                 for market, name in MARKETS.items() if (r := row(EXPORT, market, code))]
        peers.sort(key=lambda x: -x["exports"])
        for market, name in MARKETS.items():
            now, before = row(IMPORT, market, code), row(IMPORT, market, code, year-1)
            if not now or not before:
                continue
            flags = sorted({x.get("ValueFlag") or str(x.get("ValueFlagCode"))
                            for x in [now, before, *base] if x.get("ValueFlag") or x.get("ValueFlagCode")})
            growth = percent(now["Value"], before["Value"])
            signal = bool(not stale and not flags and growth is not None and growth > 0 and rca >= 1)
            results.append(dict(market=market, country=name, product=code, label=label,
                                imports=now["Value"], previous=before["Value"], growth=growth,
                                saudi=sa, world=world, saudi_total=sa_total, world_total=world_total,
                                rca=round(rca, 4), flags=flags, signal=signal, peers=peers[:3],
                                score=None, actionable=False))
    return sorted(results, key=lambda x: (not x["signal"], -x["imports"]))


def screen():
    if not storage.configured():
        return None
    with storage.connect() as db:
        latest = db.execute("""SELECT id,finished,parameters FROM trade.runs
            WHERE source='market' AND state='current' ORDER BY id DESC LIMIT 1""").fetchone()
        if not latest:
            return None
        run, at, params = latest
        records = dict(db.execute("""SELECT identity_key,payload FROM trade.members
                       JOIN trade.versions USING(source,identity_key,checksum) WHERE run_id=%s""", (run,)).fetchall())
        failed = db.execute("SELECT 1 FROM trade.runs WHERE source='market' AND id>%s AND state='failed' LIMIT 1", (run,)).fetchone()
    now = datetime.now(timezone.utc)
    year = params["year"]
    stale = bool(failed or (now-at).days >= 90 or year < now.year-2)
    return dict(year=year, run=run, retrieved=at.isoformat(), stale=stale, count=len(records),
                source=[URL+"?"+urlencode(dict(q, fmt="json", max=500)) for q in params["queries"]],
                rows=compare(records, year, stale))
