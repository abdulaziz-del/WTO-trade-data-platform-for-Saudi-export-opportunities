import os
import time
import logging
import threading
import re
import requests
from datetime import date, datetime, timezone
from flask import Flask, jsonify, request
from flask import abort, send_from_directory
from werkzeug.exceptions import HTTPException
import secrets
import math
import storage
import markets
import tariffs
import comtrade
import wto_catalog as wto
import click
import json
from hashlib import sha256

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("wto-platform")

app = Flask(__name__, static_folder="static")
app.config["MAX_CONTENT_LENGTH"] = 32768
OPERATOR_TOKEN = os.getenv("OPERATOR_TOKEN", "")
_last_call = {}


@app.errorhandler(HTTPException)
def http_error(error):
    return jsonify(error=error.name), error.code


@app.after_request
def secure(response):
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; "
        "base-uri 'none'; frame-ancestors 'none'; object-src 'none'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.before_request
def guard():
    ai = request.endpoint in {"translate", "analyze", "analyze_opportunity"}
    if ai or request.endpoint in {"force_refresh", "test", "lookup", "lookup_archive", "series_import"}:
        supplied = request.headers.get("Authorization", "")
        if storage.configured():
            if not supplied.startswith("Bearer "):
                abort(401)
            try:
                allowed = storage.authorize(supplied[7:], request.endpoint,
                                            "analyst" if ai else "operator")
            except storage.psycopg.Error:
                abort(503)
            if not allowed:
                abort(403)
        else:
            if not OPERATOR_TOKEN:
                abort(503)
            if not secrets.compare_digest(supplied.encode(), ("Bearer " + OPERATOR_TOKEN).encode()):
                abort(401)
    if ai:
        if not CLAUDE_KEY:
            abort(503)
        body = request.get_json()
        if not isinstance(body, dict) or not body:
            abort(400)
        for key in ("title", "symbol", "member", "type", "commentDeadline", "country",
                    "hs", "agreement", "text"):
            if not isinstance(body.get(key, ""), str):
                abort(400)
        products = body.get("products", [])
        if not isinstance(products, list) or not all(isinstance(x, str) for x in products):
            abort(400)
        required = "text" if request.endpoint == "translate" else "title"
        if not body.get(required, "").strip():
            abort(400)
    if ai or request.endpoint in {"force_refresh", "test", "lookup", "lookup_archive", "series_import", "tariffs_live", "wto_live_search"}:
        bucket = "ai" if ai else request.endpoint
        now = time.monotonic()
        if now - _last_call.get(bucket, -100) < (30 if bucket == "force_refresh" else 2):
            abort(429)
        _last_call[bucket] = now


def number(name, default, maximum=1000000):
    try:
        value = int(request.args.get(name, default))
    except ValueError:
        abort(400)
    if not 1 <= value <= maximum:
        abort(400)
    return value


WTO_KEY    = os.getenv("WTO_API_KEY", "")
CLAUDE_KEY = os.getenv("CLAUDE_API_KEY", "")
CACHE_TTL  = 3600
_cache     = {"notifications": [], "opportunities": [], "at": 0, "state": "starting"}
_lock      = threading.Lock()

# ── Saudi key HS codes ──────────────────────────────────────────────────
SAUDI_HS = {
    "270900": "نفط خام",
    "290110": "290110",
    "290120": "بروبيلين",
    "310210": "310210",
    "390110": "بولي إيثيلين",
    "760110": "ألمنيوم",
    "080410": "تمور",
    "300490": "أدوية",
}

SAUDI_REPORTER = "682"   # WTO reporter code for Saudi Arabia

# ── WTO agreement mapping ────────────────────────────────────────────────
WTO_AGREEMENTS = {
    "TBT": {"name": "اتفاقية العوائق التقنية أمام التجارة", "articles": {"2": "اللوائح التقنية", "5": "تقييم المطابقة"}},
    "SPS": {"name": "اتفاقية الصحة والصحة النباتية",        "articles": {"3": "التنسيق", "5": "تقييم المخاطر"}},
    "GATT": {"name": "الاتفاقية العامة للتعريفات والتجارة", "articles": {"I": "الدولة الأولى بالرعاية", "II": "جداول التنازلات", "XI": "القيود الكمية"}},
}


# ════════════════════════════════════════════════════════════════
#  DATA FETCHING
# ════════════════════════════════════════════════════════════════

def source_state(snapshot):
    if snapshot["state"] in {"current", "limited"} and time.time() - snapshot["at"] >= CACHE_TTL:
        return "stale"
    return snapshot["state"]


def timestamp(at):
    return datetime.fromtimestamp(at, timezone.utc).isoformat() if at else None


def extract_rows(d):
    if isinstance(d, list):
        return d
    if not isinstance(d, dict):
        raise ValueError("invalid response")
    for key in ["items", "notifications", "rows", "data", "results", "content"]:
        val = d.get(key)
        if isinstance(val, list):
            return val
    raise ValueError("missing rows")


def parse_notification(it):
    sym    = (it.get("documentSymbol") or it.get("symbol") or "").strip()
    area   = it.get("area", "")
    ntype  = "SPS" if (area == "SPS" or "/SPS/" in sym) else ("TBT" if area == "TBT" or "/TBT/" in sym else "unknown")

    title_en = (it.get("titlePlain") or it.get("title") or it.get("titleEnglish") or sym or "").strip()
    if "<" in title_en:
        title_en = re.sub(r"<[^>]+>", " ", title_en).strip()

    prods = it.get("productsFreeTextPlain") or it.get("productsFreeText") or ""
    if isinstance(prods, str):
        prods = [p.strip() for p in re.split(r"[,;،]", prods) if p.strip()]
    elif not isinstance(prods, list):
        prods = []

    member = it.get("notifyingMember") or it.get("member") or ""
    if not isinstance(member, str) or not all(isinstance(x, str) for x in prods):
        raise ValueError("unsupported notification fields")
    date_raw = it.get("distributionDate") or ""
    dead_raw = it.get("commentDeadlineDate") or ""
    if not isinstance(date_raw, str) or not isinstance(dead_raw, str):
        raise ValueError("unsupported date fields")
    status = "غير معروف"
    flag = it.get("isOpenForComments")
    try:
        expired = date.fromisoformat(dead_raw[:10]) < datetime.now(timezone.utc).date()
        status = "منتهي" if expired or flag is False else "مفتوح للتعليق"
    except ValueError:
        if not dead_raw and isinstance(flag, bool):
            status = "مفتوح للتعليق" if flag else "منتهي"

    doc_link = it.get("notifiedDocumentLink") or ""
    dol_link = it.get("dolLink") or ""
    link_to_notif = it.get("linkToNotification") or ""

    docs = []
    if doc_link:
        raw = doc_link.replace("\r\n", "\n").replace("\r", "\n")
        for line in raw.split("\n"):
            for part in line.split(","):
                part = part.strip()
                if part.startswith("https://"):
                    docs.append({"name": "مستند مرتبط", "url": part, "type": "pdf"})
    if not docs and dol_link:
        dol_url = "https://docs.wto.org/dol2fe/Pages/SS/directdoc.aspx?filename=q:/" + dol_link.replace("\\", "/")
        docs.append({"name": "وثيقة WTO", "url": dol_url, "type": "doc"})

    eping_link = link_to_notif or (
        "https://eping.wto.org/en/Search/Index?documentSymbol=" + requests.utils.quote(sym) if sym else ""
    )

    # Match Saudi products
    saudi_match = []
    codes = set(re.findall(r"(?<![0-9])[0-9]{6}(?![0-9])", " ".join([title_en, *prods])))
    for hs, name in SAUDI_HS.items():
        if hs in codes or (name != hs and name in title_en):
            saudi_match.append({"hs": hs, "name": name})

    return {
        "id":              sym or str(it.get("id", "")),
        "symbol":          sym,
        "member":          member,
        "memberCode":      it.get("notifyingMemberCode") or it.get("memberCode") or "",
        "date":            date_raw[:10] if len(date_raw) >= 10 else date_raw,
        "type":            ntype,
        "title":           title_en,
        "titleAr":         "",
        "status":          status,
        "products":        prods,
        "commentDeadline": dead_raw[:10] if len(dead_raw) >= 10 else "",
        "docs":            docs,
        "epingLink":       eping_link,
        "saudiMatch":      saudi_match,
    }


EPING_URL = wto.BASE + wto.EPING
EPING_LANGUAGE = os.getenv("WTO_EPING_LANGUAGE", "E")


def wto_get(url, params):
    if not WTO_KEY:
        raise ValueError("missing configuration")
    response = requests.get(url, headers={"Ocp-Apim-Subscription-Key": WTO_KEY,
                                         "Accept": "application/json"},
                            params=params, timeout=15, allow_redirects=False)
    if response.status_code != 200:
        raise ValueError("source unavailable")
    data = response.json()
    if isinstance(data, dict) and ("error" in data or data.get("errors")):
        raise ValueError("source returned an error")
    return data


def fetch_notifications(params, raw, max_pages=6):
    records = {}
    for page in range(1, max_pages + 1):
        data = wto_get(EPING_URL, dict(params, page=page))
        rows = extract_rows(data)
        total = data.get("totalCount", data.get("total")) if isinstance(data, dict) else None
        before = len(records)
        for item in rows:
            record = parse_notification(item)
            if not record["id"] or not record["title"]:
                raise ValueError("missing identity")
            if record["id"] in raw and raw[record["id"]] != item:
                raise ValueError("conflicting document versions in a single batch")
            if "distributionDateFrom" in params:
                day = date.fromisoformat(record["date"]).isoformat()
                if not params["distributionDateFrom"] <= day <= params["distributionDateTo"]:
                    raise ValueError("source ignored requested date range")
            raw[record["id"]] = item
            records[record["id"]] = record
        if rows and len(records) == before:
            raise ValueError("repeated page")
        if total is not None and len(records) > int(total):
            raise ValueError("inconsistent total")
        if total is not None and len(records) == int(total):
            return list(records.values()), "current"
        if not rows or (total is None and len(rows) < 50):
            if total is not None:
                raise ValueError("incomplete response")
            return list(records.values()), "current"
    return list(records.values()), "limited"


def fetch_tariffs(hs_codes, reporter="156"):
    return wto_get("https://api.wto.org/timeseries/v1/data", {
        "i": "HS_A_0010", "r": reporter,
        "ps": "2023", "pc": ",".join(hs_codes), "fmt": "json", "max": 100,
    })


def legacy_examples():

    # Retained only for the explicit unverified example view.
    static_opps = [
        {"id": "opp-1", "title": "بتروكيماويات → الصين",     "titleEn": "Petrochemicals → China",  "hs": "290110", "country": "الصين",           "score": 92, "priority": "حرج",    "agreement": "TBT م.2",    "type": "وصول للسوق"},
        {"id": "opp-2", "title": "أسمدة → الهند",            "titleEn": "Fertilizers → India",     "hs": "310210", "country": "الهند",           "score": 87, "priority": "عالي",   "agreement": "GATT م.II",  "type": "خفض تعريفة"},
        {"id": "opp-3", "title": "ألمنيوم → أوروبا",         "titleEn": "Aluminum → Europe",       "hs": "760110", "country": "الاتحاد الأوروبي","score": 71, "priority": "متوسط",  "agreement": "GATS م.XVI", "type": "سوق جديد"},
        {"id": "opp-4", "title": "تمور → أوروبا",            "titleEn": "Dates → Europe",          "hs": "080410", "country": "الاتحاد الأوروبي","score": 65, "priority": "متوسط",  "agreement": "SPS م.3",    "type": "تغيير تنظيمي"},
        {"id": "opp-5", "title": "بولي إيثيلين → كوريا",     "titleEn": "Polyethylene → Korea",    "hs": "390110", "country": "كوريا",           "score": 80, "priority": "عالي",   "agreement": "TBT م.2.7",  "type": "وصول للسوق"},
        {"id": "opp-6", "title": "أدوية → الولايات المتحدة","titleEn": "Pharma → USA",            "hs": "300490", "country": "الولايات المتحدة","score": 78, "priority": "عالي",   "agreement": "TRIPS م.27", "type": "سوق جديد"},
        {"id": "opp-7", "title": "نفط خام → اليابان",        "titleEn": "Crude Oil → Japan",       "hs": "270900", "country": "اليابان",         "score": 88, "priority": "عالي",   "agreement": "GATT م.I",   "type": "وصول للسوق"},
    ]
    return [dict(row, verified=False, example=True) for row in static_opps]


def build_opportunities(notifications):
    # A product match is only a lead. No score or legal conclusion without evidence.
    return [
        dict(id=f"{n['id']}-{match['hs']}", title=n["title"], hs=match["hs"],
             country=n["member"], source=n["symbol"], runId=n.get("runId"), retrievedAt=n.get("retrievedAt"), score=None, priority=None,
             agreement="", type="تغيير تنظيمي", verified=False)
        for n in notifications if n["status"] == "مفتوح للتعليق"
        for match in n["saudiMatch"]
    ]


def refresh():
    if not _lock.acquire(blocking=False):
        return False
    return _update_locked()


def snapshot(records, state, run, at):
    records.sort(key=lambda row: row["date"], reverse=True)
    for row in records:
        row["runId"] = run
        row["retrievedAt"] = timestamp(at)
    return dict(notifications=records, opportunities=build_opportunities(records),
                at=at, state=state, run=run)


def restore():
    global _cache
    saved = storage.latest()
    if saved:
        run, _, at, rows = saved
        _cache = snapshot([parse_notification(row) for row in rows], "stale", run, at)


def collect(start=None, end=None):
    params = {"pageSize": 50, "language": EPING_LANGUAGE}
    scope = "history" if start else "live"
    if start:
        params.update(distributionDateFrom=start, distributionDateTo=end)
    run = storage.begin("eping", scope, params) if storage.configured() else None
    raw = {}
    try:
        records, state = fetch_notifications(params, raw, 100 if start else 6)
        if start and state == "limited":
            raise ValueError("narrow the historical range")
        at = storage.publish(run, raw, state) if run else time.time()
        return snapshot(records, state, run, at)
    except Exception:
        if run:
            storage.fail(run)
        raise


def _update_locked():
    global _cache
    try:
        if storage.configured() and not _cache["at"]:
            restore()
        if not WTO_KEY:
            _cache = dict(_cache, state="stale" if _cache["at"] else "unconfigured")
            return False
        _cache = collect()
        return True
    except Exception:
        log.warning("WTO update failed; retained last successful snapshot")
        _cache = dict(_cache, state="stale" if _cache["at"] else "failed")
        return False
    finally:
        _lock.release()


def startup():
    def run():
        while True:
            ok = refresh()
            time.sleep(CACHE_TTL if ok else 300)
    threading.Thread(target=run, daemon=True, name="wto-bg").start()


@app.route("/")
def index():
    return send_from_directory(app.root_path, "platform.html")


@app.route("/api/health")
def health():
    snapshot = _cache
    return jsonify(status="ok", run=snapshot.get("run"), storage="postgresql" if storage.configured() else "memory", source=source_state(snapshot), refreshing=_lock.locked(),
                   notifications=len(snapshot["notifications"]),
                   opportunities=len(snapshot["opportunities"]),
                   cached_at=timestamp(snapshot["at"]))


@app.route("/api/ready")
def ready():
    if storage.configured():
        try:
            with storage.connect() as db:
                db.execute("SELECT 1 FROM trade.sources LIMIT 1")
        except storage.psycopg.Error:
            return jsonify(source="storage_unavailable"), 503
    state = source_state(_cache)
    return jsonify(source=state), 200 if state == "current" else 503


@app.route("/api/stats")
def stats():
    snapshot = _cache
    n = snapshot["notifications"]
    o = snapshot["opportunities"]
    return jsonify({
        "source": source_state(snapshot),
        "cached_at": timestamp(snapshot["at"]),
        "total_notifications": len(n),
        "sps":  sum(1 for x in n if x["type"] == "SPS"),
        "tbt":  sum(1 for x in n if x["type"] == "TBT"),
        "open": sum(1 for x in n if x["status"] == "مفتوح للتعليق"),
        "total_opportunities": len(o),
        "critical": sum(1 for x in o if x.get("priority") == "حرج"),
        "high":     sum(1 for x in o if x.get("priority") == "عالي"),
    })


@app.route("/api/notifications")
def get_notifications():
    if request.args.get("refresh"):
        abort(400)
    snapshot = _cache
    data = snapshot["notifications"]

    t    = request.args.get("type", "").upper()
    st   = request.args.get("status", "")
    kw   = request.args.get("keyword", "").lower()
    mc   = request.args.get("member", "").lower()
    pg = number("page", 1)
    rw = min(100, number("rows", 50))

    if t and t not in ("SPS", "TBT") or st and st != "open":
        abort(400)
    if t:
        data = [n for n in data if n["type"] == t]
    if st == "open":
        data = [n for n in data if n["status"] == "مفتوح للتعليق"]
    if kw:
        data = [n for n in data if kw in n.get("title", "").lower() or kw in n.get("symbol", "").lower()]
    if mc:
        data = [n for n in data if mc in n.get("member", "").lower()]
    total     = len(data)
    page_data = data[(pg - 1) * rw: pg * rw]
    return jsonify({
        "notifications": page_data,
        "total": total,
        "page":  pg,
        "pages": max(1, (total + rw - 1) // rw),
        "cached_at": timestamp(snapshot["at"]),
    })


@app.route("/api/opportunities")
def get_opportunities():
    snapshot = _cache
    examples = request.args.get("examples") == "1"
    data = legacy_examples() if examples else list(snapshot["opportunities"])
    country = request.args.get("country", "").lower()
    ptype   = request.args.get("type", "").lower()
    try:
        min_sc = float(request.args.get("min_score", 0))
    except ValueError:
        abort(400)
    if not math.isfinite(min_sc) or not 0 <= min_sc <= 100:
        abort(400)

    if country:
        data = [o for o in data if country in o.get("country", "").lower()]
    if ptype:
        data = [o for o in data if ptype in o.get("type", "").lower()]
    if min_sc:
        data = [o for o in data if o.get("score") is not None and o["score"] >= min_sc]
    data.sort(key=lambda x: x.get("score") or 0, reverse=True)
    return jsonify(opportunities=data, total=len(data), verified=False,
                   source="examples" if examples else source_state(snapshot),
                   cached_at=None if examples else timestamp(snapshot["at"]))


@app.route("/api/tariffs")
def get_tariffs():
    if request.args.get("examples") != "1":
        try:
            return jsonify(tariffs.latest() or dict(tariffs=[], verified=False, source="unavailable"))
        except (storage.psycopg.Error, ValueError):
            return jsonify(tariffs=[], verified=False, source="storage_error")
    return jsonify({
        "verified": False, "example": True, "year": 2023,
        "tariffs": [
            {"hs": "270900", "product": "نفط خام",      "china": 0.0,  "india": 0.0,  "eu": 0.0,  "usa": 0.0,  "japan": 0.0},
            {"hs": "290110", "product": "إيثيلين",       "china": 2.0,  "india": 7.5,  "eu": 3.2,  "usa": 0.0,  "japan": 1.0},
            {"hs": "310210", "product": "أسمدة",         "china": 6.0,  "india": 12.0, "eu": 6.5,  "usa": 0.0,  "japan": 3.0},
            {"hs": "390110", "product": "بولي إيثيلين",  "china": 6.5,  "india": 10.0, "eu": 6.5,  "usa": 3.7,  "japan": 4.0},
            {"hs": "760110", "product": "ألمنيوم",        "china": 8.0,  "india": 7.5,  "eu": 3.0,  "usa": 0.0,  "japan": 1.3},
            {"hs": "080410", "product": "تمور",           "china": 5.0,  "india": 30.0, "eu": 9.6,  "usa": 1.8,  "japan": 8.5},
            {"hs": "300490", "product": "أدوية",          "china": 0.0,  "india": 10.0, "eu": 0.0,  "usa": 0.0,  "japan": 0.0},
        ]
    })


@app.post("/api/refresh")
def force_refresh():
    if not WTO_KEY:
        abort(503)
    if not _lock.acquire(blocking=False):
        abort(409)
    try:
        threading.Thread(target=_update_locked, daemon=True).start()
    except RuntimeError:
        _lock.release()
        abort(503)
    return jsonify(queued=True), 202


@app.route("/api/analyze", methods=["POST"])
def analyze():
    try:
        n     = request.get_json() or {}
        ntype = n.get("type", "TBT")
        prompt_lines = [
            "أنت محلل قانوني متخصص في اتفاقيات منظمة التجارة العالمية.",
            "حلّل هذا الإشعار:",
            "الرمز: " + n.get("symbol", "") + " | الدولة: " + n.get("member", "") + " | النوع: " + ntype,
            "العنوان: " + n.get("title", ""),
            "المنتجات: " + ", ".join(n.get("products", [])),
            "موعد التعليق: " + n.get("commentDeadline", ""),
            "",
            "=== الملخص التنفيذي ===",
            "4-5 جمل عن جوهر الإشعار وأهميته",
            "",
            "=== التحليل القانوني ===",
            "لا تفترض انطباق مادة محددة دون نص موثق. اذكر حدود المعلومات المتاحة.",
            "ما المعايير التي يلزم التحقق منها؟",
            "الأثر على صادرات المملكة العربية السعودية",
            "",
            "=== التوصيات ===",
            "3-4 توصيات عملية للمصدرين السعوديين",
            "اكتب بالعربية الفصحى.",
        ]
        r = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": CLAUDE_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json={"model": "claude-sonnet-4-20250514", "max_tokens": 1200,
                  "messages": [{"role": "user", "content": "\n".join(prompt_lines)}]},
            allow_redirects=False, timeout=45
        )
        if r.status_code == 200:
            return jsonify({"analysis": r.json()["content"][0]["text"].strip()})
        abort(502)
    except (requests.RequestException, ValueError, KeyError, IndexError, AttributeError, TypeError):
        abort(502)


@app.route("/api/analyze-opportunity", methods=["POST"])
def analyze_opportunity():
    try:
        o = request.get_json() or {}
        prompt = "\n".join([
            "أنت محلل قانوني متخصص في تجارة المملكة العربية السعودية الدولية.",
            "حلّل فرصة التصدير التالية بالتفصيل:",
            "العنوان: " + o.get("title", ""),
            "الدولة المستهدفة: " + o.get("country", ""),
            "كود HS: " + o.get("hs", ""),
            "لا تفترض صحة أي تقييم أو أساس قانوني. وضح ما ينقص من الأدلة.",
            "",
            "اكتب تحليلاً يشمل:",
            "1. ملخص الفرصة وأهميتها الاقتصادية",
            "2. الإطار القانوني في WTO",
            "3. المتطلبات التنظيمية للوصول للسوق",
            "4. المخاطر المحتملة",
            "5. خطوات عملية للمصدر السعودي",
            "اكتب بالعربية الفصحى بأسلوب قانوني احترافي.",
        ])
        r = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": CLAUDE_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json={"model": "claude-sonnet-4-20250514", "max_tokens": 1500,
                  "messages": [{"role": "user", "content": prompt}]},
            allow_redirects=False, timeout=45
        )
        if r.status_code == 200:
            return jsonify({"analysis": r.json()["content"][0]["text"].strip()})
        abort(502)
    except (requests.RequestException, ValueError, KeyError, IndexError, AttributeError, TypeError):
        abort(502)


@app.route("/api/translate", methods=["POST"])
def translate():
    try:
        body = request.get_json() or {}
        text = body.get("text", "")
        if not text:
            return jsonify({"ar": ""})
        r = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": CLAUDE_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json={"model": "claude-sonnet-4-20250514", "max_tokens": 200,
                  "messages": [{"role": "user", "content": "ترجم إلى العربية الفصحى فقط بدون أي نص إضافي:\n" + text}]},
            allow_redirects=False, timeout=15
        )
        if r.status_code == 200:
            return jsonify({"ar": r.json()["content"][0]["text"].strip()})
    except (requests.RequestException, ValueError, KeyError, IndexError, AttributeError, TypeError):
        abort(502)
    abort(502)


@app.route("/api/wto/live-search")
def wto_live_search():
    params = {"page": number("page", 1), "pageSize": 50, "language": EPING_LANGUAGE}
    for key in ("domainIds", "documentSymbol", "distributionDateFrom", "distributionDateTo",
                "countryIds", "hs", "ics", "freeText"):
        value = request.args.get(key)
        if value:
            if len(value) > 250:
                abort(400)
            params[key] = value
    start = params.get("distributionDateFrom")
    end = params.get("distributionDateTo")
    try:
        for value in (start, end):
            if value:
                date.fromisoformat(value)
    except ValueError:
        abort(400)
    if start and end and start > end:
        abort(400)
    if not WTO_KEY:
        abort(503)
    try:
        data = wto_get(EPING_URL, params)
        rows = [parse_notification(row) for row in extract_rows(data)]
        total = data.get("totalCount", len(rows)) if isinstance(data, dict) else len(rows)
        return jsonify(notifications=rows, total=total, page=params["page"])
    except (requests.RequestException, ValueError, TypeError, AttributeError):
        abort(502)


@app.get("/api/wto/tariffs-live")
def tariffs_live():
    reporter = request.args.get("reporter", "156")
    codes = request.args.get("hs", "290110,310210").split(",")
    if not re.fullmatch("[0-9]{3}", reporter) or len(codes) > 20 or not all(
        re.fullmatch("[0-9]{2,10}", code) for code in codes
    ):
        abort(400)
    if not WTO_KEY or os.getenv("ENABLE_WTO_TARIFFS") != "1":
        abort(503)
    try:
        return jsonify(fetch_tariffs(codes, reporter))
    except (requests.RequestException, ValueError):
        abort(502)


@app.get("/api/test")
def test():
    if not WTO_KEY:
        abort(503)
    try:
        data = wto_get(EPING_URL, {"page": 1, "pageSize": 2, "language": EPING_LANGUAGE})
        return jsonify(ok=True, rows=len(extract_rows(data)))
    except (requests.RequestException, ValueError):
        abort(502)


@app.get("/api/wto/catalog")
def wto_operations():
    return jsonify(operations=wto.catalog(), contract="partially_validated",
                   language=EPING_LANGUAGE)


@app.post("/api/wto/lookup")
def lookup():
    body = request.get_json()
    if not isinstance(body, dict):
        abort(400)
    path = body.get("path")
    try:
        url, params = wto.prepare(path, body.get("params", {}))
    except ValueError:
        abort(400)
    if not WTO_KEY:
        abort(503)
    if path == wto.SERIES + "data" and os.getenv("ENABLE_WTO_SERIES") != "1":
        abort(503)
    archive = body.get("archive", False)
    if type(archive) is not bool:
        abort(400)
    if archive and not storage.configured():
        abort(503)
    query = dict(endpoint=url, params=params)
    run = None
    try:
        if archive:
            run = storage.begin("wto_lookup", "query", query)
        data = wto_get(url, params)
        if type(data) not in (list, dict, int, float) or (
            type(data) in (int, float) and path != wto.SERIES + "data_count"
        ):
            raise ValueError("unexpected response")
        encoded = json.dumps(data, allow_nan=False, ensure_ascii=False).encode()
        if len(encoded) > 4000000:
            raise ValueError("response exceeds preview limit")
        if run:
            identity = sha256(json.dumps(query, sort_keys=True).encode()).hexdigest()
            storage.publish(run, {identity: data}, "limited")
        return jsonify(payload=data, parameters=query, id=run, verified=False,
                       retrieved=timestamp(time.time()))
    except (requests.RequestException, ValueError, storage.psycopg.Error) as exc:
        if run:
            try:
                storage.fail(run)
            except storage.psycopg.Error:
                log.warning("Could not record lookup failure")
        abort(503 if isinstance(exc, storage.psycopg.Error) else 502)


@app.post("/api/wto/archive/<int:run>")
def lookup_archive(run):
    if not storage.configured():
        abort(503)
    try:
        result = storage.lookup_result(run)
    except storage.psycopg.Error:
        abort(503)
    if not result:
        abort(404)
    return jsonify(**result, verified=False)


@app.get("/api/saudi-exports")
def saudi_exports():
    try:
        rows = storage.saudi_totals() if storage.configured() else []
    except storage.psycopg.Error:
        abort(503)
    growth = None
    if len(rows) == 2 and int(rows[0]["year"]) - int(rows[1]["year"]) == 1:
        previous = float(rows[1]["amount"])
        if previous > 0:
            growth = round((float(rows[0]["amount"]) / previous - 1) * 100, 2)
    return jsonify(rows=rows, growth=growth, indicator="ITS_MTV_AX", unit="USM")


@app.get("/api/sources")
def source_catalog():
    payload = dict(portal="https://apiportal.wto.org/apis", eping=EPING_URL,
                   timeseries="https://api.wto.org/timeseries/v1/data",
                   runs=[], storage="memory", series_enabled=False)
    if storage.configured():
        try:
            payload.update(runs=storage.runs(), series=storage.last_series(), storage="postgresql",
                           series_enabled=bool(WTO_KEY and os.getenv("ENABLE_WTO_SERIES") == "1"))
        except storage.psycopg.Error:
            return jsonify(error="storage_unavailable"), 503
    return jsonify(payload)


@app.get("/api/notifications/history")
def notification_history():
    key = request.args.get("id", "").strip()
    if not 1 <= len(key) <= 256:
        abort(400)
    if not storage.configured():
        abort(503)
    try:
        items = storage.history(key)
        for item in items:
            item["record"] = parse_notification(item.pop("payload"))
        return jsonify(versions=items)
    except storage.psycopg.Error:
        abort(503)


def series_rows(data, params):
    # Only ingest a single requested Saudi reporter, year and indicator.
    if not isinstance(data, dict) or not isinstance(data.get("Dataset"), list):
        raise ValueError("unknown series contract")
    records = {}
    for row in data["Dataset"]:
        if not isinstance(row, dict) or str(row.get("ReportingEconomyCode")) != SAUDI_REPORTER:
            raise ValueError("unexpected reporter")
        if row.get("IndicatorCode") != params["i"] or str(row.get("Year")) != params["ps"]:
            raise ValueError("unexpected series")
        if not row.get("Unit") or isinstance(row.get("Value"), bool) or not math.isfinite(float(row["Value"])):
            raise ValueError("invalid unit or observation")
        dimensions = {k: v for k, v in row.items() if k.endswith("Code") or k == "Year"}
        key = sha256(json.dumps(dimensions, sort_keys=True).encode()).hexdigest()
        if key in records and records[key] != row:
            raise ValueError("ambiguous dimensions")
        records[key] = row
    if not records:
        raise ValueError("no observations")
    return records


@app.post("/api/wto/series")
def series_import():
    if not storage.configured() or not WTO_KEY or os.getenv("ENABLE_WTO_SERIES") != "1":
        abort(503)
    body = request.get_json()
    if not isinstance(body, dict):
        abort(400)
    code, year = str(body.get("indicator", "")), str(body.get("year", ""))
    if not re.fullmatch("[A-Z][A-Z0-9_]{1,63}", code) or not re.fullmatch("[0-9]{4}", year):
        abort(400)
    if not 1900 <= int(year) <= date.today().year:
        abort(400)
    params = dict(i=code, ps=year, r=SAUDI_REPORTER, fmt="json", max=100)
    try:
        run = storage.begin("timeseries", "query", params)
        try:
            data = wto_get("https://api.wto.org/timeseries/v1/data", params)
            records = series_rows(data, params)
            storage.publish(run, records, "limited")
        except (requests.RequestException, ValueError, TypeError, KeyError, OverflowError):
            storage.fail(run)
            abort(502)
        return jsonify(run=run, observations=list(records.values()), verified=False, coverage="limited")
    except storage.psycopg.Error:
        abort(503)


@app.cli.command("migrate")
def migrate():
    """Explicitly install versioned tables in the configured database."""
    storage.migrate()


@app.cli.command("operator")
@click.argument("name")
@click.argument("role", type=click.Choice(["admin", "operator", "analyst"]))
@click.password_option(prompt="New random access token")
def operator(name, role, password):
    storage.set_operator(name, role, password)


@app.cli.command("revoke")
@click.argument("name")
def revoke(name):
    with storage.connect() as db:
        db.execute("UPDATE trade.operators SET active=false WHERE name=%s", (name,))


@app.cli.command("backfill")
@click.argument("start", type=click.DateTime(formats=["%Y-%m-%d"]))
@click.argument("end", type=click.DateTime(formats=["%Y-%m-%d"]))
def backfill(start, end):
    if not storage.configured() or not WTO_KEY or end < start or (end-start).days > 30:
        raise click.ClickException("Requires PostgreSQL, WTO access and a 1–31 day window")
    try:
        saved = collect(start.date().isoformat(), end.date().isoformat())
    except Exception:
        raise click.ClickException("Import failed. Review source access and window size.") from None
    click.echo(f"Archived {len(saved['notifications'])} notifications in run {saved['run']}")


@app.get("/api/markets")
def market_screen():
    try:
        return jsonify(markets.screen() or {"rows": [], "count": 0})
    except storage.psycopg.Error:
        abort(503)


@app.cli.command("sync-markets")
@click.argument("year", type=click.IntRange(2000, date.today().year))
def sync_markets(year):
    """Import two years of public imports and exports as an atomic sample."""
    if not storage.configured() or not WTO_KEY or os.getenv("ENABLE_WTO_SERIES") != "1":
        raise click.ClickException("Enable WTO series and configure the database and key")
    try:
        run, size = markets.sync(wto_get, year)
    except Exception as exc:
        raise click.ClickException("Import failed: " + type(exc).__name__) from None
    click.echo(f"Published {size} observations in run {run}")


@app.cli.command("sync-tariffs")
@click.argument("year", type=click.IntRange(2002, date.today().year))
def sync_tariffs(year):
    """Archive three calendar years of HS6 MFN data through YEAR."""
    if not storage.configured() or not WTO_KEY or os.getenv("ENABLE_WTO_TARIFFS") != "1":
        raise click.ClickException("Enable WTO tariffs and configure database and key")
    try:
        run, count = tariffs.sync(wto_get, year)
    except Exception as exc:
        raise click.ClickException("Tariff sync failed: " + type(exc).__name__) from None
    click.echo(f"Archived {count} MFN observations in run {run}")


@app.get("/api/bilateral")
def bilateral():
    try:
        return jsonify(comtrade.latest() or {"rows": [], "count": 0})
    except (storage.psycopg.Error, ValueError):
        abort(503)


@app.cli.command("sync-comtrade")
@click.argument("year", type=click.IntRange(2023, date.today().year))
def sync_comtrade(year):
    """Fetch two years of public HS6 import records without WTO credentials."""
    if not storage.configured():
        raise click.ClickException("Configure the development database")
    try:
        run, count = comtrade.sync(year)
    except Exception as exc:
        raise click.ClickException("Comtrade sync failed: " + type(exc).__name__) from None
    click.echo(f"Archived {count} UN Comtrade records in run {run}")


if __name__ == "__main__":
    startup()
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 5000)), debug=False)
