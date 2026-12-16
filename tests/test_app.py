import unittest
from unittest.mock import patch
import time

import app


class PlatformTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict("os.environ", DATABASE_URL=""))
        self.client = app.app.test_client()
        self.auth = {"Authorization": "Bearer test-only"}
        self.enterContext(patch.multiple(
            app, WTO_KEY="", CLAUDE_KEY="", OPERATOR_TOKEN="", _last_call={},
            _cache=dict(notifications=[], opportunities=[], state="starting", at=0)
        ))
        self.get = self.enterContext(patch.object(app.requests, "get"))
        self.post = self.enterContext(patch.object(app.requests, "post"))

    def test_no_keys(self):
        self.assertFalse(app.refresh())
        health = self.client.get("/api/health").json
        self.assertEqual(health["source"], "unconfigured")
        self.assertIsNone(health["cached_at"])
        self.assertEqual(self.client.get("/api/ready").status_code, 503)
        for path in ("wto/live-search", "wto/tariffs-live", "test"):
            self.assertEqual(self.client.get("/api/"+path).status_code, 503)
        for path in ("analyze", "analyze-opportunity", "translate", "refresh"):
            self.assertEqual(self.client.post("/api/"+path).status_code, 503)
        self.get.assert_not_called()
        self.post.assert_not_called()

    def test_routes(self):
        with self.client.get("/") as response:
            self.assertEqual(response.status_code, 200)
            self.assertIn("script", response.text)
            self.assertIn("Content-Security-Policy", response.headers)
            self.assertNotIn("Access-Control-Allow-Origin", response.headers)
        self.assertEqual(self.client.get("/app.py").status_code, 404)
        self.assertEqual(self.client.get("/api/refresh").status_code, 405)
        self.assertEqual(self.client.get("/api/notifications?refresh=1").status_code, 400)

    def test_example_opt_in(self):
        for endpoint, count in (("opportunities", 7), ("tariffs", 7)):
            url = "/api/"+endpoint
            self.assertEqual(self.client.get(url).json[endpoint], [])
            self.assertEqual(len(self.client.get(url+"?examples=1").json[endpoint]), count)
        self.assertEqual(self.client.get("/api/stats").json["total_opportunities"], 0)
        self.assertEqual(self.client.get("/api/opportunities?examples=1&min_score=90").json["total"], 1)

    def test_invalid_filters(self):
        for path in ("notifications?rows=0", "notifications?page=a", "notifications?rows=-1",
                     "opportunities?min_score=x", "opportunities?min_score=nan",
                     "opportunities?min_score=101", "notifications?type=other"):
            response = self.client.get("/api/"+path)
            self.assertEqual(response.status_code, 400)
            self.assertTrue(response.is_json)

    def test_status(self):
        expired = app.parse_notification(dict(commentDeadlineDate="2000-01-01", isOpenForComments=True))
        self.assertEqual(expired["status"], "منتهي")
        self.assertEqual(expired["type"], "unknown")
        self.assertEqual(app.parse_notification({})["status"], "غير معروف")
        self.assertEqual(app.parse_notification(dict(isOpenForComments=False,
                                                    commentDeadlineDate="2099-12-31"))["status"], "منتهي")

    def test_snapshot_and_failure(self):
        app.WTO_KEY = "test-only"
        rows = [dict(documentSymbol="G/SPS/"+str(i), notifyingMember="Member",
                     productsFreeText="080410", isOpenForComments=True) for i in range(101)]
        self.get.return_value.status_code = 200
        self.get.return_value.json.side_effect = [
            dict(items=rows[:50], totalCount=101), dict(items=rows[50:100], totalCount=101),
            dict(items=rows[100:], totalCount=101), dict(items=rows[:50], totalCount=101),
            dict(items=[], totalCount=101)]
        self.assertTrue(app.refresh())
        self.assertEqual(self.client.get("/api/ready").status_code, 200)
        self.assertEqual(self.client.get("/api/notifications?rows=100&page=2").json["notifications"][0]["id"], "G/SPS/100")
        self.assertEqual(self.client.get("/api/notifications?type=SPS&member=mem&status=open").json["total"], 101)
        leads = self.client.get("/api/opportunities").json
        self.assertEqual(leads["total"], 101)
        self.assertIsNone(leads["opportunities"][0]["score"])
        self.assertFalse(leads["opportunities"][0]["verified"])
        previous = app._cache["at"]
        self.assertFalse(app.refresh())
        self.assertEqual(app._cache["at"], previous)
        self.assertEqual(self.client.get("/api/health").json["source"], "stale")
        self.assertEqual(self.client.get("/api/stats").json["total_notifications"], 101)

    def test_source_states(self):
        self.assertEqual(app.source_state(dict(at=time.time()-4000, state="current")), "stale")
        app.WTO_KEY = "test-only"
        self.get.return_value.status_code = 200
        self.get.return_value.json.return_value = {"items": [], "total": 0}
        self.assertTrue(app.refresh())
        self.assertEqual(self.client.get("/api/ready").status_code, 200)
        self.get.return_value.json.return_value = {"unexpected": []}
        self.assertFalse(app.refresh())

    def test_transport(self):
        app.WTO_KEY = "test-only"
        self.get.return_value.status_code = 302
        with patch.dict("os.environ", ENABLE_WTO_TARIFFS="1"):
            self.assertEqual(self.client.get("/api/wto/tariffs-live").status_code, 502)
        self.assertTrue(self.get.call_args.args[0].startswith("https://api.wto.org/"))
        self.assertFalse(self.get.call_args.kwargs["allow_redirects"])

    def test_operator_actions(self):
        app.OPERATOR_TOKEN = app.CLAUDE_KEY = "test-only"
        for path in ("analyze", "analyze-opportunity", "translate", "refresh"):
            self.assertEqual(self.client.post("/api/"+path).status_code, 401)
        self.assertEqual(self.client.get("/api/test").status_code, 401)
        self.assertEqual(self.client.post("/api/analyze", headers=self.auth, json=[]).status_code, 400)
        self.post.return_value.status_code = 200
        self.post.return_value.json.return_value = {"content":[{"text":"test response"}]}
        for path in ("analyze", "analyze-opportunity", "translate"):
            app._last_call.clear()
            result = self.client.post("/api/"+path, headers=self.auth, json=dict(title="test",text="test"))
            self.assertEqual(result.status_code, 200)
            self.assertIn("test response", result.json.values())
            self.assertFalse(self.post.call_args.kwargs["allow_redirects"])
        self.assertEqual(self.client.post("/api/analyze", headers=self.auth, json=dict(title="test")).status_code, 429)

    def test_refresh_and_diagnostics(self):
        app.OPERATOR_TOKEN = app.WTO_KEY = "test-only"
        self.get.return_value.status_code = 200
        self.get.return_value.json.return_value = {"items":[]}
        with patch.object(app.threading, "Thread") as thread:
            thread.return_value.start.side_effect = app._update_locked
            self.assertEqual(self.client.post("/api/refresh", headers=self.auth).status_code, 202)
        self.assertEqual(self.client.get("/api/test", headers=self.auth).json["ok"], True)
        self.assertEqual(self.client.get("/api/wto/live-search?freeText=dates").json["notifications"], [])

    def test_duplicate_pages_do_not_publish(self):
        app.WTO_KEY = "test-only"
        self.get.return_value.status_code = 200
        self.get.return_value.json.return_value = {"items":[{"symbol":"N1"}],"total":50}
        self.assertFalse(app.refresh())
        self.assertEqual(app._cache["state"], "failed")
        self.assertEqual(app._cache["at"], 0)

    def test_match_boundaries(self):
        self.assertFalse(app.parse_notification(dict(productsFreeText="10804100"))["saudiMatch"])
        self.assertTrue(app.parse_notification(dict(productsFreeText="a,b,c,d,e,080410"))["saudiMatch"])

    def test_provider_error_redaction(self):
        app.OPERATOR_TOKEN = app.CLAUDE_KEY = "test-only"
        self.post.return_value.status_code = 500
        self.post.return_value.text = "private provider detail"
        response = self.client.post("/api/analyze", headers=self.auth, json={"title":"test"})
        self.assertEqual(response.status_code, 502)
        self.assertNotIn("private", response.text)
