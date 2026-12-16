import os
import unittest
from unittest.mock import patch

import app
import wto_catalog as wto


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, DATABASE_URL="", ENABLE_WTO_SERIES="1"))
        self.enterContext(patch.multiple(app, WTO_KEY="fixture", OPERATOR_TOKEN="fixture", _last_call={}))
        self.http = self.enterContext(patch.object(app.requests, "get"))
        self.http.return_value.status_code = 200
        self.http.return_value.json.return_value = [{"title": "example"}]
        self.client = app.app.test_client()

    def lookup(self, path, **params):
        app._last_call.clear()
        return self.client.post("/api/wto/lookup", json=dict(path=path, params=params),
                                headers={"Authorization": "Bearer fixture"})

    def test_catalog(self):
        operations = self.client.get("/api/wto/catalog").json["operations"]
        self.assertEqual(len(operations), 26)
        for op in operations:
            with self.subTest(path=op["path"]):
                params = {k:v for k,v in {"qrId":42, "i":"TEST"}.items() if k in op["fields"]}
                response = self.lookup(op["path"], **params)
                self.assertEqual(response.status_code, 200)
                self.assertFalse(response.json["verified"])
                self.assertEqual(self.http.call_args.args[0], wto.BASE + op["path"].replace("{qrId}", "42"))
                self.assertFalse(self.http.call_args.kwargs["allow_redirects"])
        self.assertEqual(self.http.call_count, 26)

    def test_query_parameters(self):
        self.lookup(wto.TFAD, **{"countries[]":"SAU, JPN"})
        self.assertEqual(self.http.call_args.kwargs["params"]["countries[]"], ["SAU", "JPN"])
        self.lookup(wto.EPING, ics="01.02", hs="080410", page=2)
        self.assertEqual(self.http.call_args.kwargs["params"]["hs"], "080410")
        self.lookup("qrs/qrs", in_force_only="false", product_codes="080410")
        self.assertEqual(self.http.call_args.kwargs["params"]["in_force_only"], "false")

    def test_validation(self):
        for path, args in [("unknown", {}), ("qrs/qrs/{qrId}", {"qrId":"bad"}),
                           (wto.EPING, {"distributionDateFrom":"2026-02-30"}),
                           ("qrs/qrs", {"page":0}), (wto.SERIES+"data", {"i":"TEST","max":101}),
                           (wto.SERIES+"data", {"i":"TEST","fmt":"csv"}),
                           (wto.TFAD, {"extra": "x"})]:
            self.assertEqual(self.lookup(path, **args).status_code, 400)
        self.http.assert_not_called()

    def test_access_and_errors(self):
        self.assertEqual(self.client.post("/api/wto/lookup", json={}).status_code, 401)
        self.http.return_value.json.return_value = {"error":"provider error"}
        self.assertEqual(self.lookup("qrs/members").status_code, 502)
        self.http.return_value.status_code = 403
        self.assertEqual(self.lookup("qrs/members").status_code, 502)
        app.WTO_KEY = ""
        self.assertEqual(self.lookup("qrs/members").status_code, 503)
