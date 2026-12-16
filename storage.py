"""PostgreSQL repository for public WTO observations. No implicit migrations."""
from hashlib import sha256
import json
import os
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb


def configured():
    return bool(os.getenv("DATABASE_URL"))


def connect():
    return psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=4,
                           options="-c statement_timeout=15000")


def migrate():
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(786210)")
        db.execute("CREATE TABLE IF NOT EXISTS public.trade_migrations (name text PRIMARY KEY, digest text NOT NULL)")
        for path in sorted(Path(__file__).with_name("migrations").glob("*.sql")):
            sql = path.read_text()
            digest = sha256(sql.encode()).hexdigest()
            prior = db.execute("SELECT digest FROM public.trade_migrations WHERE name=%s", (path.name,)).fetchone()
            if prior:
                if prior[0] != digest:
                    raise ValueError("applied migration changed")
                continue
            db.execute(sql)
            db.execute("INSERT INTO public.trade_migrations VALUES (%s,%s)", (path.name, digest))


def begin(source, scope, params):
    with connect() as db:
        return db.execute("""INSERT INTO trade.runs(source,scope,parameters,state)
                            VALUES (%s,%s,%s,'running') RETURNING id""",
                          (source, scope, Jsonb(params))).fetchone()[0]


def fail(run):
    with connect() as db:
        db.execute("""UPDATE trade.runs SET state='failed', finished=clock_timestamp()
                      WHERE id=%s AND state='running'""", (run,))


def publish(run, rows, state):
    """Insert only changed content and commit membership and status atomically."""
    if state not in ("current", "limited"):
        raise ValueError("invalid publication state")
    with connect() as db:
        source, = db.execute("""SELECT source FROM trade.runs
                               WHERE id=%s AND state='running' FOR UPDATE""", (run,)).fetchone()
        versions = []
        for key, payload in rows.items():
            encoded = json.dumps(payload, sort_keys=True, allow_nan=False, separators=(",", ":"))
            digest = sha256(encoded.encode()).hexdigest()
            versions.append((source, key, digest, Jsonb(payload)))
        added = 0
        if versions:
            with db.cursor() as cur:
                cur.executemany("""INSERT INTO trade.versions(source,identity_key,checksum,payload)
                                    VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING""", versions)
                added = cur.rowcount
                cur.executemany("INSERT INTO trade.members VALUES (%s,%s,%s,%s,%s)",
                                [(run, *v[:3], i) for i, v in enumerate(versions)])
        finished, = db.execute("""UPDATE trade.runs SET state=%s,count=%s,new_versions=%s,
                                 finished=clock_timestamp() WHERE id=%s RETURNING finished""",
                               (state, len(rows), added, run)).fetchone()
        return finished.timestamp()


def latest():
    with connect() as db:
        result = db.execute("""SELECT id,state,finished,count FROM trade.runs
            WHERE source='eping' AND scope='live' AND state IN ('current','limited')
            ORDER BY id DESC LIMIT 1""").fetchone()
        if not result:
            return None
        run, state, at, size = result
        rows = db.execute("""SELECT payload FROM trade.members JOIN trade.versions
                           USING(source,identity_key,checksum) WHERE run_id=%s ORDER BY ordinal,identity_key""", (run,)).fetchall()
        if size != len(rows):
            raise ValueError("invalid stored snapshot")
        return run, state, at.timestamp(), [row[0] for row in rows]


def runs():
    with connect() as db:
        with db.cursor(row_factory=psycopg.rows.dict_row) as cur:
            cur.execute("""SELECT id,source,scope,state,started,finished,count,new_versions
                           FROM trade.runs ORDER BY id DESC LIMIT 30""")
            return cur.fetchall()


def history(identity):
    with connect() as db:
        with db.cursor(row_factory=psycopg.rows.dict_row) as cur:
            cur.execute("""SELECT m.run_id,r.finished,r.scope,s.endpoint,m.checksum,v.payload
                FROM trade.members m JOIN trade.versions v USING(source,identity_key,checksum)
                JOIN trade.runs r ON r.id=m.run_id JOIN trade.sources s ON s.name=m.source
                WHERE m.source='eping' AND m.identity_key=%s ORDER BY m.run_id DESC LIMIT 100""",
                        (identity,))
            return cur.fetchall()


def authorize(token, action, required):
    with connect() as db:
        actor = db.execute("""SELECT name,role FROM trade.operators
                            WHERE active AND digest=%s""", (sha256(token.encode()).hexdigest(),)).fetchone()
        allowed = bool(actor and actor[1] in (required, "admin"))
        db.execute("INSERT INTO trade.audit(actor,action,allowed) VALUES (%s,%s,%s)",
                   (actor[0] if actor else None, action, allowed))
        return allowed


def set_operator(name, role, token):
    if len(token) < 32:
        raise ValueError("use a unique random token of at least 32 characters")
    with connect() as db:
        db.execute("""INSERT INTO trade.operators(name,role,digest) VALUES (%s,%s,%s)
            ON CONFLICT(name) DO UPDATE SET role=excluded.role,digest=excluded.digest,active=true""",
                   (name, role, sha256(token.encode()).hexdigest()))


def last_series():
    with connect() as db:
        with db.cursor(row_factory=psycopg.rows.dict_row) as cur:
            cur.execute("""SELECT r.id,r.finished,v.payload FROM trade.runs r
                JOIN trade.members m ON m.run_id=r.id
                JOIN trade.versions v ON (v.source,v.identity_key,v.checksum) =
                                         (m.source,m.identity_key,m.checksum)
                WHERE r.id=(SELECT max(id) FROM trade.runs
                            WHERE source='timeseries' AND state='limited')
                ORDER BY m.ordinal""")
            return cur.fetchall()


def lookup_result(run):
    with connect() as db:
        with db.cursor(row_factory=psycopg.rows.dict_row) as cur:
            cur.execute("""SELECT r.id, r.parameters, r.finished, v.payload, v.checksum
                           FROM trade.runs r JOIN trade.members m ON m.run_id=r.id
                           JOIN trade.versions v ON (v.source,v.identity_key,v.checksum) =
                                                    (m.source,m.identity_key,m.checksum)
                           WHERE r.id=%s AND r.source='wto_lookup' AND r.state='limited'""",
                        (run,))
            return cur.fetchone()


def saudi_totals():
    """Use the published world total only. SITC subgroups can overlap."""
    with connect() as db:
        with db.cursor(row_factory=psycopg.rows.dict_row) as cur:
            cur.execute("""SELECT DISTINCT ON (v.payload->>'Year')
                        v.payload->>'Year' AS year, v.payload->'Value' AS amount,
                        r.id AS run, r.finished, v.payload->>'ValueFlag' AS flag
                FROM trade.runs r JOIN trade.members m ON m.run_id=r.id
                JOIN trade.versions v ON (v.source,v.identity_key,v.checksum) =
                                         (m.source,m.identity_key,m.checksum)
                WHERE r.source='timeseries' AND r.state IN ('limited','current')
                  AND v.payload->>'IndicatorCode'='ITS_MTV_AX'
                  AND v.payload->>'ReportingEconomyCode'='682'
                  AND v.payload->>'PartnerEconomyCode'='000'
                  AND v.payload->>'ProductOrSectorCode'='TO'
                  AND v.payload->>'UnitCode'='USM'
                  AND v.payload->>'PeriodCode'='A'
                ORDER BY v.payload->>'Year' DESC, r.id DESC LIMIT 2""")
            return cur.fetchall()
