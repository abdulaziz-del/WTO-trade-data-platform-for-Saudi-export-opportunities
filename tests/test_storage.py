"""Integration tests require a fresh disposable PostgreSQL database from postgres.sh."""
import os
import secrets
import unittest
from unittest.mock import patch

import app
import storage


@unittest.skipUnless(os.getenv("WTO_TEST_DB", "").startswith("wto_test_"), "use tests/postgres.sh")
class DataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with storage.connect() as db:
            assert db.execute("SELECT current_database()").fetchone()[0] == os.environ["WTO_TEST_DB"]
        storage.migrate()
        storage.migrate()

    def setUp(self):
        self.client = app.app.test_client()
        self.enterContext(patch.multiple(app, WTO_KEY="fixture", _last_call={},
            _cache=dict(notifications=[], opportunities=[], at=0, state="starting")))
        self.get = self.enterContext(patch.object(app.requests, "get"))
        self.get.return_value.status_code = 200
        self.notice = dict(symbol="TEST/SPS/1", title="fixture", distributionDate="2024-01-01",
                           notifyingMember="Example", productsFreeText="080410", isOpenForComments=True)
        self.get.return_value.json.return_value = dict(items=[self.notice], total=1)

    def test_replay_revision_and_restore(self):
        self.assertTrue(app.refresh())
        self.assertTrue(app.refresh())
        self.assertEqual(storage.runs()[0]["new_versions"], 0)
        self.notice["title"] = "revision"
        self.assertTrue(app.refresh())
        self.assertEqual(storage.runs()[0]["new_versions"], 1)
        run = app._cache["run"]
        self.get.return_value.status_code = 503
        self.assertFalse(app.refresh())
        self.assertEqual(storage.runs()[0]["state"], "failed")
        app._cache = dict(at=0)
        app.restore()
        self.assertEqual(app._cache["state"], "stale")
        self.assertEqual(app._cache["run"], run)
        self.assertEqual(app._cache["notifications"][0]["title"], "revision")
        data = self.client.get("/api/notifications/history?id=TEST/SPS/1").json["versions"]
        self.assertEqual(len(data[0]["checksum"]), 64)
        self.assertNotEqual(data[0]["checksum"], data[1]["checksum"])

    def test_history_isolation(self):
        self.notice["symbol"] = "TEST/HISTORY/1"
        prior = storage.latest()
        runner = app.app.test_cli_runner()
        result = runner.invoke(args=["backfill", "2024-01-01", "2024-01-10"])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(storage.latest(), prior)
        self.assertEqual(storage.history(self.notice["symbol"])[0]["scope"], "history")
        self.assertNotEqual(runner.invoke(args=["backfill", "2025-01-01", "2025-01-02"]).exit_code, 0)
        self.assertEqual(storage.runs()[0]["state"], "failed")

    def test_rollback(self):
        run = storage.begin("eping", "history", {})
        with self.assertRaises(storage.psycopg.IntegrityError):
            storage.publish(run, {"good": {}, "": {}}, "current")
        storage.fail(run)
        with storage.connect() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM trade.versions WHERE identity_key='good'").fetchone())

    def test_scopes(self):
        token = secrets.token_hex(32)
        headers = {"Authorization":"Bearer "+token}
        storage.set_operator("person", "analyst", token)
        self.assertEqual(self.client.get("/api/test", headers=headers).status_code, 403)
        storage.set_operator("person", "operator", token)
        self.assertEqual(self.client.get("/api/test", headers=headers).status_code, 200)
        result = app.app.test_cli_runner().invoke(args=["revoke", "person"])
        self.assertEqual(result.exit_code, 0)
        self.assertEqual(self.client.get("/api/test", headers=headers).status_code, 403)
        with storage.connect() as db:
            self.assertGreaterEqual(db.execute("SELECT count(*) FROM trade.audit").fetchone()[0], 3)

    def test_series(self):
        token = secrets.token_hex(32)
        storage.set_operator("loader", "operator", token)
        self.enterContext(patch.dict(os.environ, ENABLE_WTO_SERIES="1"))
        row = dict(IndicatorCode="TEST", ReportingEconomyCode="682", Year=2020, Unit="test", Value=0)
        self.get.return_value.json.return_value = dict(Dataset=[row])
        def send():
            app._last_call.clear()
            return self.client.post("/api/wto/series", json=dict(indicator="TEST", year=2020),
                                    headers={"Authorization":"Bearer "+token})
        self.assertEqual(send().status_code, 200)
        self.assertEqual(self.client.get("/api/sources").json["series"][0]["payload"], row)
        row["ReportingEconomyCode"] = "000"
        self.assertEqual(send().status_code, 502)
        self.assertEqual(storage.runs()[0]["state"], "failed")

    def test_db_outage(self):
        with patch.object(storage, "connect", side_effect=storage.psycopg.OperationalError()):
            self.assertEqual(self.client.get("/api/ready").status_code, 503)
            self.assertEqual(self.client.get("/api/sources").status_code, 503)
            self.assertEqual(self.client.get("/api/test", headers={"Authorization":"Bearer failed"}).status_code, 503)

    def test_catalog_archive(self):
        token = secrets.token_hex(32)
        storage.set_operator("catalog", "operator", token)
        headers = {"Authorization":"Bearer "+token}
        self.get.return_value.json.return_value = {"results":[{"id":42}]}
        response = self.client.post("/api/wto/lookup", headers=headers, json={
            "path":"qrs/qrs","params":{"product_codes":"080410"},"archive":True})
        self.assertEqual(response.status_code, 200)
        url = "/api/wto/archive/" + str(response.json["id"])
        self.assertEqual(self.client.post(url).status_code, 401)
        archived = self.client.post(url, headers=headers).json
        self.assertEqual(archived["payload"], response.json["payload"])
        self.assertEqual(archived["parameters"], response.json["parameters"])
        self.assertEqual(len(archived["checksum"]), 64)
        self.assertIsNone(storage.latest())

    def test_saudi_world_exports(self):
        for year, amount in [(2023,1000), (2024,1100)]:
            run = storage.begin("timeseries", "query", {})
            total = dict(IndicatorCode="ITS_MTV_AX", ReportingEconomyCode="682",
                         PartnerEconomyCode="000", PeriodCode="A", Year=year,
                         ProductOrSectorCode="TO", UnitCode="USM", Value=amount)
            storage.publish(run, {"total":total, "subgroup":dict(total,ProductOrSectorCode="AG"),
                                  "other":dict(total,PartnerEconomyCode="156")}, "limited")
        data = self.client.get("/api/saudi-exports").json
        self.assertEqual(data["growth"], 10)
        self.assertEqual([row["amount"] for row in data["rows"]], [1100,1000])
