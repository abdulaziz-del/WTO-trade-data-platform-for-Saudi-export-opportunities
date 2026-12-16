"""Candidate WTO contracts transcribed from the supplied catalog, pending live validation."""
from datetime import date
import re

BASE = "https://api.wto.org/"
EPING = "eping/notifications/search"
SERIES = "timeseries/v1/"
TFAD = "tfad/transparency/procedures_contacts_single_window"

# Keys are relative paths controlled by this server, never arbitrary URLs.
OPERATIONS = {
    EPING: ("إشعارات العوائق الفنية والصحة والصحة النباتية",
            "language domainIds documentSymbol distributionDateFrom distributionDateTo countryIds hs ics freeText page pageSize"),
    "eping/members": ("أعضاء ePing", "language"),
    "qrs/hs-versions": ("إصدارات النظام المنسق", ""),
    "qrs/members": ("أعضاء القيود الكمية", "member_code name page"),
    "qrs/notifications": ("إشعارات القيود الكمية", "reporter_member_code notification_year page"),
    "qrs/products": ("منتجات القيود الكمية", "hs_version code page description"),
    "qrs/qrs": ("القيود الكمية", "page reporter_member_code in_force_only year_of_entry_into_force product_codes product_ids"),
    "qrs/qrs/{qrId}": ("تفاصيل قيد كمي", "qrId"),
    SERIES+"data": ("بيانات التجارة", "i r p ps pc spc fmt mode dec off max head lang meta"),
    SERIES+"data_count": ("عدد المشاهدات", "i r p ps pc spc"),
    SERIES+"metadata": ("البيانات الوصفية للمؤشرات", "i r p pc spc lang"),
    SERIES+"topics": ("الموضوعات", "lang"),
    SERIES+"frequencies": ("دورية البيانات", "lang"),
    SERIES+"periods": ("الفترات", "lang"),
    SERIES+"units": ("وحدات القياس", "lang"),
    SERIES+"indicator_categories": ("فئات المؤشرات", "lang"),
    SERIES+"indicators": ("دليل المؤشرات", "i name t pc tp frq lang"),
    SERIES+"territory/regions": ("المناطق", "lang"),
    SERIES+"territory/groups": ("المجموعات", "lang"),
    SERIES+"reporters": ("الاقتصادات المبلّغة", "name ig reg gp lang"),
    SERIES+"partners": ("الشركاء التجاريون", "name ig reg gp lang"),
    SERIES+"product_classifications": ("تصنيفات المنتجات", "lang"),
    SERIES+"products": ("منتجات السلاسل الزمنية", "name pc lang"),
    SERIES+"years": ("السنوات", ""),
    SERIES+"value_flags": ("رموز جودة القيم", "lang"),
    TFAD: ("تيسير التجارة وإجراءات النافذة الواحدة", "countries[]"),
}

BOUNDS = {"page": (1, 100000), "pageSize": (1, 100), "max": (1, 100),
          "off": (0, 1000000), "dec": (0, 10), "meta": (0, 1),
          "qrId": (1, 2147483647), "notification_year": (1900, 2100),
          "year_of_entry_into_force": (1900, 2100)}


def catalog():
    return [dict(path=path, title=title, fields=fields.split())
            for path, (title, fields) in OPERATIONS.items()]


def prepare(path, values):
    if not isinstance(path, str) or path not in OPERATIONS or not isinstance(values, dict):
        raise ValueError("unknown operation")
    fields = OPERATIONS[path][1].split()
    if values.keys() - set(fields):
        raise ValueError("unknown parameter")
    params = {}
    for key, value in values.items():
        if type(value) not in (str, int) or len(str(value)) > 250:
            raise ValueError("invalid parameter")
        v = str(value).strip()
        if not v:
            continue
        if key in BOUNDS:
            low, high = BOUNDS[key]
            if not re.fullmatch("[0-9]+", v) or not low <= int(v) <= high:
                raise ValueError("out of range")
        if key in ("distributionDateFrom", "distributionDateTo"):
            v = date.fromisoformat(v).isoformat()
        if key == "in_force_only" and v not in ("true", "false"):
            raise ValueError("invalid boolean")
        if key == "countries[]":
            v = [part.strip() for part in v.split(",")]
            if not all(re.fullmatch("[A-Za-z0-9_-]{1,12}", part) for part in v):
                raise ValueError("invalid countries")
        params[key] = v
    if params.get("distributionDateFrom", "") > params.get("distributionDateTo", "9999-12-31"):
        raise ValueError("invalid range")
    if "qrId" in fields:
        if "qrId" not in params:
            raise ValueError("missing QR identifier")
        path = path.replace("{qrId}", params.pop("qrId"))
    if "language" in fields:
        params.setdefault("language", "E")
    if "lang" in fields:
        params.setdefault("lang", "E")
    if "pageSize" in fields:
        params.setdefault("pageSize", "50")
    if path in (SERIES+"data", SERIES+"data_count") and not params.get("i"):
        raise ValueError("missing indicator")
    if path == SERIES+"data":
        if params.get("fmt", "json") != "json":
            raise ValueError("only JSON is supported")
        params["fmt"] = "json"
        params.setdefault("max", "100")
    return BASE + path, params
