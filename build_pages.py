"""Produce a read-only GitHub Pages edition from reviewed trade summaries."""
import json
from pathlib import Path

from app import app


def section(template, ident):
    start = template.index('<section class="card" id="' + ident + '"')
    return template[start:template.index('</section>', start)+len('</section>')]


def read_public():
    client = app.test_client()
    data = {}
    for key in ('markets', 'bilateral', 'tariffs', 'saudi-exports'):
        response = client.get('/api/' + key)
        if not response.is_json or response.status_code != 200:
            raise ValueError(key)
        data[key] = response.json
    for key in ('markets', 'bilateral', 'saudi-exports'):
        if not data[key].get('rows'):
            raise ValueError('Missing data for ' + key)
    if data['markets']['stale'] or data['bilateral']['latest_failed']:
        raise ValueError('Refresh market and bilateral inputs before release')
    fees = data['tariffs']
    if not fees.get('tariffs') or fees['last_update_failed'] or fees.get('example'):
        raise ValueError('Missing current tariff import')
    fees['tariffs'] = [{key: r[key] for key in ('ReportingEconomyCode','ProductOrSectorCode',
                        'Year','Value','ValueFlag','ValueFlagCode')} for r in fees['tariffs']]
    for row in data['bilateral']['rows']:
        if row['prior']:
            row['prior'] = {'share': row['prior']['share']}
    return data


def build():
    data = read_public()
    template = Path("platform.html").read_text()
    head = template[:template.index('</style>')]
    head += """
    body{--t3:#a6b3c4;font-size:15px;line-height:1.8}
    main{max-width:1200px;margin:auto;padding:clamp(12px,3vw,32px)}
    header{padding:20px 0}header p{color:var(--t2)}
    h1{font-size:clamp(23px,4vw,34px)}
    nav{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0}
    nav a{background:var(--bg3);padding:8px 14px;border-radius:8px;color:var(--t1)}
    nav a:hover{background:#155943}
    .metric{background:var(--bg3)}.metrics{grid-template-columns:repeat(auto-fit,minmax(180px,1fr))}
    .metric-value{color:#62d6af}.metric-label{font-size:14px}
    .tbl td,.tbl th{font-size:13px}section{scroll-margin-top:12px}
    [hidden]{display:none!important}
    </style></head><body><main>
    <header><span class="badge badge-green">بيانات سنوية · نسخة للقراءة</span>
    <h1>منصة فرص التصدير السعودية</h1>
    <p>بيانات منظمة التجارة العالمية والأمم المتحدة حتى عام 2025. تُحدّث هذه النسخة عند إصدار بيانات جديدة.</p>
    <nav><a href="#exports">الصادرات</a><a href="#bilateral">الحصص والمنافسون</a>
    <a href="#market-screen">استكشاف الأسواق</a><a href="#duties">التعريفات</a></nav></header>
    <noscript>يرجى تفعيل JavaScript لعرض الجداول التفاعلية.</noscript>
    <p id="loading" role="status">جارٍ تحميل البيانات…</p>
    <section class="card" id="exports"><h2>الصادرات السلعية السعودية إلى العالم</h2>
    <p>مليار دولار أمريكي · WTO · ITS_MTV_AX</p><div class="metrics" id="annual"></div></section>
    """
    end = """
    <section class="card" id="duties">
    <h2>تعريفات الدولة الأولى بالرعاية · HS6</h2>
    <label>السنة <select id="year"></select></label>
    <p>المتوسط البسيط للرسم القيمي حسب السوق · WTO · HS_A_0010</p>
    <p>الشرطة تعني غياب السجل، و«غير متاح» تعني أن المصدر لم يورد نسبة. تحقّق من البند الوطني والمنشأ والمعاملة التفضيلية قبل التسعير.</p>
    <div style="overflow:auto"><table class="tbl"><thead id="columns"></thead><tbody id="rates"></tbody></table></div>
    </section>
    <footer><a href="https://apiportal.wto.org/apis">WTO</a> ·
    <a href="https://comtradeplus.un.org/">UN Comtrade</a>
    <p>لا تشمل هذه النسخة المزامنة المباشرة أو التحليل الآلي أو إدارة الحسابات.</p></footer>
    </main>
    <script src="./static/bilateral.js"></script>
    <script src="./static/markets.js"></script>
    <script src="./static/public.js"></script>
    </body></html>
    """
    payload = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
    Path("static/public.json").write_text(payload+'\n')
    Path("index.html").write_text(head+section(template,"bilateral")+section(template,"market-screen")+end.rstrip()+"\n")


if __name__ == "__main__":
    build()
