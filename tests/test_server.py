import http.server
import json
import pathlib
import sys
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import generate_card  # noqa: E402
import server  # noqa: E402

FIXTURE_ROWS = [
    {
        "id": "1139509",
        "slug": "remote-program-manager-shop-builder-xsolla-1139509",
        "position": "Program Manager, Shop Builder",
        "company": "Xsolla",
        "company_logo": "",
        "location": "UK Only",
        "tags": ["product"],
        "description": "<div><p>Own delivery planning across Shop Builder.</p></div>",
        "salary_min": 40000,
        "salary_max": 70000,
        "date": "2026-12-24T10:40:20+00:00",
        "url": "https://remoteOK.com/remote-jobs/remote-program-manager-shop-builder-xsolla-1139509",
        "apply_url": "https://remoteOK.com/remote-jobs/remote-program-manager-shop-builder-xsolla-1139509",
    },
    {
        "id": "1139536",
        "slug": "remote-director-federal-pps-partner-delivery-remote-crowdstrike-1139536",
        "position": "Director, Federal PPS & Partner Delivery (Remote)",
        "company": "CrowdStrike",
        "company_logo": "",
        "location": "US Only",
        "tags": ["devops"],
        "description": "<p>Security delivery leadership.</p>",
        "salary_min": 0,
        "salary_max": 0,
        "date": "2026-12-26T01:40:21+00:00",
        "url": "https://remoteOK.com/remote-jobs/remote-director-federal-pps-partner-delivery-remote-crowdstrike-1139536",
        "apply_url": "https://remoteOK.com/remote-jobs/remote-director-federal-pps-partner-delivery-remote-crowdstrike-1139536",
    },
    {
        "id": "1139500",
        "slug": "remote-product-designer-example-1139500",
        "position": "Product Designer",
        "company": "CrowdStrike",
        "company_logo": "https://example.com/logo.png",
        "location": "",
        "tags": ["design", "product"],
        "description": None,
        "salary_min": 0,
        "salary_max": 0,
        "date": "2026-12-25T01:40:21+00:00",
        "url": "https://remoteOK.com/remote-jobs/remote-product-designer-example-1139500",
        "apply_url": "https://remoteOK.com/remote-jobs/remote-product-designer-example-1139500",
    },
]

DEFAULT_INPUT = {"maxResults": 100}


class MockApify(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address):
        super().__init__(address, MockApifyHandler)
        self.lock = threading.Lock()
        self.actor_inputs = []
        self.runs = {}
        self.aborts = []
        self.counter = 0
        self.token = "test-token"


class MockApifyHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        return

    def _send(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self):
        query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        return query.get("token", [""])[0] == self.server.token

    def do_POST(self):
        if not self._authorized():
            return self._send(401, {"error": {"type": "unauthorized"}})
        path = urllib.parse.urlparse(self.path).path
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
        max_results = body.get("maxResults")
        if path == "/v2/acts/benthepythondev~remote-jobs-intelligence/runs":
            with self.server.lock:
                self.server.counter += 1
                run_id = f"run-{self.server.counter}"
                dataset_id = f"ds-{self.server.counter}"
                status = "FAILED" if max_results == 499 else "RUNNING"
                run = {
                    "id": run_id,
                    "status": status,
                    "defaultDatasetId": dataset_id,
                    "statusMessage": "Simulated actor failure" if status == "FAILED" else "",
                    "slow": max_results == 498,
                }
                self.server.runs[run_id] = run
                self.server.actor_inputs.append(body)
            return self._send(200, {"data": run})
        if path.startswith("/v2/actor-runs/") and path.endswith("/abort"):
            run_id = path.split("/")[3]
            with self.server.lock:
                run = self.server.runs.get(run_id)
                if run:
                    run["status"] = "ABORTED"
                self.server.aborts.append(run_id)
            return self._send(200, {"data": run or {}})
        return self._send(404, {"error": {"type": "record-not-found"}})

    def do_GET(self):
        if not self._authorized():
            return self._send(401, {"error": {"type": "unauthorized"}})
        path = urllib.parse.urlparse(self.path).path
        if path.startswith("/v2/actor-runs/"):
            run_id = path.split("/")[3]
            with self.server.lock:
                run = self.server.runs.get(run_id)
                if not run:
                    return self._send(404, {"error": {"type": "record-not-found"}})
                if run["status"] == "RUNNING" and not run.get("slow"):
                    run["status"] = "SUCCEEDED"
                payload = dict(run)
            return self._send(200, {"data": payload})
        if path.startswith("/v2/datasets/") and path.endswith("/items"):
            return self._send(200, FIXTURE_ROWS)
        return self._send(404, {"error": {"type": "record-not-found"}})


def request(url, method="GET", payload=None, headers=None, raw=None):
    data = None
    request_headers = {"X-IE-Probe": "1"}
    if raw is not None:
        data = raw.encode("utf-8") if isinstance(raw, str) else raw
        request_headers["Content-Type"] = "application/json"
    elif payload is not None:
        data = json.dumps(payload).encode("utf-8")
        request_headers["Content-Type"] = "application/json"
    if headers:
        request_headers.update(headers)
    req = urllib.request.Request(url, data=data, method=method, headers=request_headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            return response.status, response.headers, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers, exc.read()


class A2AServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mock = MockApify(("127.0.0.1", 0))
        cls.mock_url = f"http://127.0.0.1:{cls.mock.server_address[1]}"
        cls.mock_thread = threading.Thread(target=cls.mock.serve_forever, daemon=True)
        cls.mock_thread.start()
        client = server.ApifyClient(
            token="test-token",
            base_url=cls.mock_url,
            actor="benthepythondev~remote-jobs-intelligence",
            timeout=5,
            poll_interval=0.01,
        )
        cls.httpd = server.create_server("127.0.0.1", 0, client=client, public_url="", bearer_token="")
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.mock.shutdown()
        cls.mock.server_close()

    def rpc(self, method, params=None, headers=None, request_id=1):
        payload = {"jsonrpc": "2.0", "id": request_id, "method": method}
        if params is not None:
            payload["params"] = params
        status, resp_headers, body = request(self.base + "/a2a", "POST", payload, headers)
        self.assertEqual(status, 200)
        return json.loads(body.decode("utf-8"))

    def message(self, data=None, text=None, context_id=None, task_id=None):
        parts = []
        if data is not None:
            parts.append({"data": data, "mediaType": "application/json"})
        if text is not None:
            parts.append({"text": text, "mediaType": "text/plain"})
        message = {"messageId": "msg-" + str(time.time_ns()), "role": "ROLE_USER", "parts": parts}
        if context_id:
            message["contextId"] = context_id
        if task_id:
            message["taskId"] = task_id
        return message

    def last_actor_input(self):
        with self.mock.lock:
            return self.mock.actor_inputs[-1]

    # ---- discovery files -------------------------------------------------------------------------------------------

    def test_card_is_valid_a2a_v1(self):
        status, headers, body = request(self.base + "/.well-known/agent-card.json")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Access-Control-Allow-Origin"), "*")
        self.assertIn("max-age=3600", headers.get("Cache-Control", ""))
        self.assertTrue(headers.get("ETag"))
        card = json.loads(body)
        committed = json.loads((ROOT / "agent-card.json").read_text(encoding="utf-8"))
        self.assertEqual(generate_card.validate_card(committed), [])
        self.assertEqual(card["supportedInterfaces"][0]["url"], self.base + "/a2a")
        self.assertEqual(card["skills"], committed["skills"])
        self.assertEqual(card["provider"], committed["provider"])
        self.assertEqual(card["capabilities"], committed["capabilities"])
        self.assertEqual(
            card["documentationUrl"], "https://apify.com/benthepythondev/remote-jobs-intelligence"
        )
        self.assertEqual(
            card["provider"], {"organization": "benthepythondev", "url": "https://apify.com/benthepythondev"}
        )
        self.assertEqual(len(card["skills"]), 2)
        self.assertEqual(
            {s["id"] for s in card["skills"]},
            {"remoteok.search_jobs", "remoteok.jobs_summary"},
        )
        etag = headers["ETag"]
        status2, headers2, body2 = request(
            self.base + "/.well-known/agent-card.json", headers={"If-None-Match": etag}
        )
        self.assertEqual(status2, 304)
        self.assertEqual(body2, b"")

    def test_card_uses_configured_public_url(self):
        card = self.httpd.a2a.card_for("https://agent.example.org")
        self.assertEqual(card["supportedInterfaces"][0]["url"], "https://agent.example.org/a2a")
        catalog = self.httpd.a2a.agents_for("https://agent.example.org")
        self.assertEqual(catalog[0]["url"], "https://agent.example.org/a2a")
        self.assertEqual(catalog[0]["agent_card_url"], "https://agent.example.org/.well-known/agent-card.json")

    def test_agents_catalog_is_valid_array(self):
        status, _, body = request(self.base + "/.well-known/agents.json")
        self.assertEqual(status, 200)
        catalog = json.loads(body)
        self.assertIsInstance(catalog, list)
        self.assertEqual(len(catalog), 1)
        agent = catalog[0]
        for key in ("name", "description", "url", "version", "capabilities", "authentication"):
            self.assertIn(key, agent)
        self.assertEqual(agent["url"], self.base + "/a2a")
        self.assertEqual([c["name"] for c in agent["capabilities"]], ["search_jobs", "jobs_summary"])
        for cap in agent["capabilities"]:
            self.assertEqual(cap["input_schema"]["type"], "object")
            props = cap["input_schema"]["properties"]
            self.assertEqual(props["tags"]["type"], "array")
            self.assertEqual(props["tags"]["maxItems"], generate_card.MAX_TAGS)
            self.assertEqual(props["tags"]["items"]["maxLength"], generate_card.MAX_TAG_LENGTH)
            self.assertEqual(props["company"]["type"], "string")
            self.assertEqual(props["company"]["maxLength"], generate_card.MAX_TEXT_LENGTH)
            self.assertEqual(props["location"]["type"], "string")
            self.assertEqual(props["maxResults"]["type"], "integer")
            self.assertEqual(props["maxResults"]["minimum"], generate_card.MIN_RESULTS)
            self.assertEqual(props["maxResults"]["maximum"], generate_card.MAX_RESULTS)
            self.assertEqual(props["maxResults"]["default"], generate_card.DEFAULT_MAX_RESULTS)
            self.assertEqual(cap["input_schema"]["required"], [])
            self.assertFalse(cap["input_schema"]["additionalProperties"])

    def test_health_index_aliases_and_404(self):
        status, _, body = request(self.base + "/health")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["status"], "healthy")
        status, _, body = request(self.base + "/")
        self.assertEqual(status, 200)
        self.assertEqual(
            json.loads(body)["product_url"],
            "https://apify.com/benthepythondev/remote-jobs-intelligence",
        )
        status, _, _ = request(self.base + "/agent-card.json")
        self.assertEqual(status, 200)
        status, _, _ = request(self.base + "/agents.json")
        self.assertEqual(status, 200)
        status, _, _ = request(self.base + "/does-not-exist")
        self.assertEqual(status, 404)
        status, _, _ = request(self.base + "/a2a")
        self.assertEqual(status, 405)
        status, _, _ = request(self.base + "/", "OPTIONS")
        self.assertEqual(status, 204)

    def test_committed_files_match_snapshot(self):
        snapshot = json.loads(
            (ROOT / "data" / "remote-jobs-intelligence-actor.json").read_text(encoding="utf-8")
        )
        card = json.loads((ROOT / "agent-card.json").read_text(encoding="utf-8"))
        agents = json.loads((ROOT / "agents.json").read_text(encoding="utf-8"))
        schema = json.loads((ROOT / "schema.jsonld").read_text(encoding="utf-8"))
        base = card["supportedInterfaces"][0]["url"][: -len("/a2a")]
        self.assertEqual(card, generate_card.build_card(snapshot, base))
        self.assertEqual(agents, generate_card.build_agents(snapshot, base))
        self.assertEqual(schema, generate_card.build_schema(snapshot, base))
        self.assertEqual(card["name"], snapshot["title"])
        self.assertEqual(card["description"], snapshot["description"])
        self.assertEqual(card["version"], snapshot["version"])
        self.assertEqual(card["iconUrl"], snapshot["picture_url"])
        self.assertEqual(snapshot["actor"], "benthepythondev/remote-jobs-intelligence")
        self.assertEqual(snapshot["actor_id"], "IKU56QRwgSn1UJuQn")
        self.assertEqual(snapshot["store_url"], "https://apify.com/benthepythondev/remote-jobs-intelligence")
        self.assertEqual(snapshot["example_input"], {"tags": [], "maxResults": 5})
        self.assertEqual(snapshot["pricing"]["model"], "PAY_PER_EVENT")
        self.assertEqual(
            [e["key"] for e in snapshot["pricing"]["events"]],
            ["apify-actor-start", "apify-default-dataset-item"],
        )
        self.assertEqual(snapshot["pricing"]["events"][0]["price_usd_free"], 0.00005)
        self.assertEqual(snapshot["pricing"]["events"][1]["price_usd_free"], 0.005)
        offers = schema["@graph"][0]["about"]["offers"]
        self.assertEqual([offer["price"] for offer in offers], ["0.00005", "0.005"])
        self.assertEqual(schema["@context"], "https://schema.org")

    def test_prose_and_catalog_policy(self):
        snapshot = json.loads(
            (ROOT / "data" / "remote-jobs-intelligence-actor.json").read_text(encoding="utf-8")
        )
        for name in ("README.md", "llms.txt"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertNotIn("\u2014", text, name)
            self.assertNotIn("\u2013", text, name)
            self.assertNotIn("github.io", text, name)
        for name in ("agent-card.json", "agents.json", "schema.jsonld"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertNotIn("github.io", text, name)
            self.assertNotIn("\u2013", text, name)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("https://apify.com/benthepythondev/remote-jobs-intelligence", readme)
        for name in ("agent-card.json", "agents.json", "schema.jsonld"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertIn("https://apify.com/benthepythondev/remote-jobs-intelligence", text, name)
        llms = (ROOT / "llms.txt").read_text(encoding="utf-8")
        self.assertIn("https://apify.com/benthepythondev/remote-jobs-intelligence", llms)
        sample_input = json.loads((ROOT / "examples" / "sample-input.json").read_text(encoding="utf-8"))
        self.assertEqual(sample_input, {"maxResults": 3})
        sample_rows = json.loads((ROOT / "examples" / "sample-output.json").read_text(encoding="utf-8"))
        self.assertEqual(len(sample_rows), 3)
        self.assertEqual(
            sorted(sample_rows[0].keys()),
            [
                "apply_url",
                "company",
                "company_logo",
                "date",
                "description",
                "id",
                "location",
                "position",
                "salary_max",
                "salary_min",
                "slug",
                "tags",
                "url",
            ],
        )
        self.assertEqual(sample_rows[0]["id"], "1139536")
        self.assertEqual(sample_rows[0]["company"], "CrowdStrike")
        self.assertEqual(sample_rows[0]["location"], "US Only")
        self.assertTrue(sample_rows[0]["position"].startswith("Director, Federal PPS"))
        policy_files = ("README.md", "llms.txt", "agent-card.json", "agents.json", "schema.jsonld")
        for name in policy_files:
            lowered = (ROOT / name).read_text(encoding="utf-8").lower()
            for forbidden in (
                "gumroad.com",
                "rapidapi.com",
                "api.market",
                "mcpize",
                "zyla",
                "apilayer",
                "apihub",
                "listingrail",
                "whop.com",
                "stripe.com",
                "paddle.com",
                "lemonsqueezy",
                "paypal",
            ):
                self.assertNotIn(forbidden, lowered, f"{forbidden} in {name}")

    # ---- JSON-RPC core ---------------------------------------------------------------------------------------------

    def test_send_message_search_completed(self):
        data = {"tags": ["devops"], "location": "US Only", "maxResults": 5}
        response = self.rpc("SendMessage", {"message": self.message(data=data)})
        self.assertNotIn("error", response)
        task = response["result"]["task"]
        self.assertEqual(task["status"]["state"], "TASK_STATE_COMPLETED")
        self.assertEqual(len(task["artifacts"]), 1)
        artifact = task["artifacts"][0]
        payload = artifact["parts"][0]["data"]
        self.assertEqual(payload["skill"], "remoteok.search_jobs")
        self.assertEqual(payload["count"], len(FIXTURE_ROWS))
        self.assertEqual(payload["items"], FIXTURE_ROWS)
        self.assertEqual(payload["source"], "https://apify.com/benthepythondev/remote-jobs-intelligence")
        self.assertEqual(
            payload["input"],
            {"tags": ["devops"], "location": "US Only", "maxResults": 5},
        )
        self.assertIn(
            "https://apify.com/benthepythondev/remote-jobs-intelligence", artifact["parts"][1]["text"]
        )
        self.assertEqual([m["role"] for m in task["history"]], ["ROLE_USER", "ROLE_AGENT"])
        self.assertEqual(task["status"]["message"]["role"], "ROLE_AGENT")
        self.assertEqual(
            self.last_actor_input(),
            {"tags": ["devops"], "location": "US Only", "maxResults": 5},
        )

    def test_send_message_text_intent(self):
        response = self.rpc("SendMessage", {"message": self.message(text="Search RemoteOK for devops jobs")})
        self.assertNotIn("error", response)
        task = response["result"]["task"]
        self.assertEqual(task["status"]["state"], "TASK_STATE_COMPLETED")
        payload = task["artifacts"][0]["parts"][0]["data"]
        self.assertEqual(payload["skill"], "remoteok.search_jobs")
        self.assertEqual(self.last_actor_input(), {"tags": ["devops"], "maxResults": 100})

        response = self.rpc(
            "SendMessage", {"message": self.message(text="Find remote programming jobs at CrowdStrike, limit 5")}
        )
        self.assertNotIn("error", response)
        self.assertEqual(
            self.last_actor_input(),
            {"tags": ["programming"], "company": "CrowdStrike", "maxResults": 5},
        )

        response = self.rpc(
            "SendMessage", {"message": self.message(text="Show worldwide remote jobs on RemoteOK")}
        )
        self.assertNotIn("error", response)
        self.assertEqual(self.last_actor_input(), {"location": "Worldwide", "maxResults": 100})

    def test_send_message_default_input(self):
        response = self.rpc("SendMessage", {"message": self.message(data={})})
        self.assertNotIn("error", response)
        task = response["result"]["task"]
        self.assertEqual(task["status"]["state"], "TASK_STATE_COMPLETED")
        payload = task["artifacts"][0]["parts"][0]["data"]
        self.assertEqual(payload["skill"], "remoteok.search_jobs")
        self.assertEqual(self.last_actor_input(), DEFAULT_INPUT)

        response = self.rpc("SendMessage", {"message": self.message(text="Search remote jobs")})
        self.assertNotIn("error", response)
        self.assertEqual(self.last_actor_input(), DEFAULT_INPUT)

    def test_send_message_summary_skill(self):
        response = self.rpc(
            "SendMessage",
            {
                "message": self.message(
                    data={"skill": "remoteok.jobs_summary", "tags": ["devops"], "maxResults": 10}
                )
            },
        )
        self.assertNotIn("error", response)
        task = response["result"]["task"]
        self.assertEqual(task["status"]["state"], "TASK_STATE_COMPLETED")
        payload = task["artifacts"][0]["parts"][0]["data"]
        summary = payload["summary"]
        self.assertEqual(summary["job_count"], 3)
        self.assertEqual(summary["company_count"], 2)
        self.assertEqual(summary["with_salary_count"], 1)
        self.assertEqual(summary["salary_usd_yearly"]["jobs_with_salary"], 1)
        self.assertEqual(summary["salary_usd_yearly"]["lowest_min"], 40000)
        self.assertEqual(summary["salary_usd_yearly"]["highest_max"], 70000)
        self.assertEqual(summary["salary_usd_yearly"]["mean_min"], 40000)
        self.assertEqual(summary["salary_usd_yearly"]["mean_max"], 70000)
        self.assertEqual(summary["salary_usd_yearly"]["median_min"], 40000)
        self.assertEqual(summary["salary_usd_yearly"]["median_max"], 70000)
        self.assertEqual(summary["by_tag"], {"product": 2, "design": 1, "devops": 1})
        self.assertEqual(summary["top_tags"], {"product": 2, "design": 1, "devops": 1})
        self.assertEqual(summary["top_companies"], {"CrowdStrike": 2, "Xsolla": 1})
        self.assertEqual(summary["by_location"], {"UK Only": 1, "US Only": 1})
        self.assertEqual(summary["description_present_count"], 2)
        self.assertEqual(summary["with_apply_url_count"], 3)
        self.assertEqual(summary["with_logo_count"], 1)
        self.assertEqual(summary["missing_location_count"], 1)
        self.assertEqual(summary["newest_date"], "2026-12-26T01:40:21+00:00")
        self.assertEqual(summary["oldest_date"], "2026-12-24T10:40:20+00:00")
        self.assertEqual(summary["first_job"]["id"], "1139509")
        self.assertEqual(summary["first_job"]["position"], "Program Manager, Shop Builder")
        text = task["artifacts"][0]["parts"][1]["text"]
        self.assertIn("Companies: 2 distinct", text)
        self.assertIn("Top tags", text)
        self.assertIn("https://apify.com/benthepythondev/remote-jobs-intelligence", text)

    def test_send_message_summary_from_text(self):
        response = self.rpc(
            "SendMessage",
            {"message": self.message(text="Summarize RemoteOK salary coverage for devops jobs")},
        )
        self.assertNotIn("error", response)
        task = response["result"]["task"]
        self.assertEqual(task["status"]["state"], "TASK_STATE_COMPLETED")
        payload = task["artifacts"][0]["parts"][0]["data"]
        self.assertEqual(payload["skill"], "remoteok.jobs_summary")
        self.assertEqual(self.last_actor_input(), {"tags": ["devops"], "maxResults": 100})

        response = self.rpc(
            "SendMessage",
            {"message": self.message(text="Breakdown of top tags, companies and locations for programming jobs")},
        )
        self.assertNotIn("error", response)
        payload = response["result"]["task"]["artifacts"][0]["parts"][0]["data"]
        self.assertEqual(payload["skill"], "remoteok.jobs_summary")
        self.assertEqual(self.last_actor_input(), {"tags": ["programming"], "maxResults": 100})

    def test_accepts_wrapped_input_and_arguments(self):
        response = self.rpc(
            "SendMessage",
            {
                "message": self.message(
                    data={"skill": "remoteok.search_jobs", "input": {"tags": ["design"], "maxResults": 7}}
                )
            },
        )
        self.assertNotIn("error", response)
        self.assertEqual(self.last_actor_input(), {"tags": ["design"], "maxResults": 7})
        response = self.rpc(
            "SendMessage",
            {"message": self.message(data={"arguments": {"location": "Europe", "maxResults": "25"}})},
        )
        self.assertNotIn("error", response)
        self.assertEqual(self.last_actor_input(), {"location": "Europe", "maxResults": 25})

    def test_invalid_params_errors(self):
        cases = [
            {"maxResults": 0},
            {"maxResults": -1},
            {"maxResults": 501},
            {"maxResults": True},
            {"maxResults": 3.5},
            {"maxResults": "abc"},
            {"tags": [123]},
            {"tags": ["x" * 101]},
            {"tags": ["a"] * 51},
            {"company": 1},
            {"company": "x" * 201},
            {"location": 5},
            {"location": "x" * 201},
            {"tags": ["devops"], "unknown": 1},
            {"tags": ["devops"], "skill": "remoteok.nope"},
        ]
        for data in cases:
            response = self.rpc("SendMessage", {"message": self.message(data=data)})
            self.assertEqual(response["error"]["code"], -32602, data)
            self.assertEqual(response["error"]["data"][0]["reason"], "INVALID_PARAMS")

    def test_invalid_message_shapes(self):
        response = self.rpc("SendMessage", {})
        self.assertEqual(response["error"]["code"], -32602)
        response = self.rpc(
            "SendMessage", {"message": {"messageId": "m1", "role": "ROLE_AGENT", "parts": [{"text": "hi"}]}}
        )
        self.assertEqual(response["error"]["code"], -32602)
        response = self.rpc("SendMessage", {"message": {"messageId": "m2", "role": "ROLE_USER", "parts": []}})
        self.assertEqual(response["error"]["code"], -32602)

    def test_task_lifecycle_and_listing(self):
        context_id = "ctx-lifecycle-1"
        sent = self.rpc(
            "SendMessage",
            {"message": self.message(data={"tags": ["devops"], "maxResults": 3}, context_id=context_id)},
        )
        task = sent["result"]["task"]
        task_id = task["id"]
        got = self.rpc("GetTask", {"id": task_id})
        self.assertEqual(got["result"]["id"], task_id)
        self.assertEqual(got["result"]["contextId"], context_id)
        self.assertEqual(got["result"]["status"]["state"], "TASK_STATE_COMPLETED")
        listed = self.rpc("ListTasks", {"contextId": context_id, "pageSize": 10, "includeArtifacts": False})
        result = listed["result"]
        self.assertEqual(result["totalSize"], 1)
        self.assertEqual(result["tasks"][0]["id"], task_id)
        self.assertNotIn("artifacts", result["tasks"][0])
        filtered = self.rpc("ListTasks", {"contextId": context_id, "status": "TASK_STATE_COMPLETED"})
        self.assertEqual(filtered["result"]["totalSize"], 1)
        filtered = self.rpc("ListTasks", {"contextId": context_id, "status": "TASK_STATE_FAILED"})
        self.assertEqual(filtered["result"]["totalSize"], 0)

    def test_get_and_cancel_unknown_and_terminal(self):
        missing = self.rpc("GetTask", {"id": "nope"})
        self.assertEqual(missing["error"]["code"], -32001)
        self.assertEqual(missing["error"]["data"][0]["reason"], "TASK_NOT_FOUND")
        cancel_missing = self.rpc("CancelTask", {"id": "nope"})
        self.assertEqual(cancel_missing["error"]["code"], -32001)
        sent = self.rpc("SendMessage", {"message": self.message(data={"tags": ["devops"], "maxResults": 3})})
        task_id = sent["result"]["task"]["id"]
        cancel_done = self.rpc("CancelTask", {"id": task_id})
        self.assertEqual(cancel_done["error"]["code"], -32002)
        self.assertEqual(cancel_done["error"]["data"][0]["reason"], "TASK_NOT_CANCELABLE")

    def test_unknown_method_and_unsupported_capabilities(self):
        response = self.rpc("NopeMethod", {})
        self.assertEqual(response["error"]["code"], -32601)
        for method in ("SendStreamingMessage", "SubscribeToTask", "GetExtendedAgentCard"):
            response = self.rpc(method, {})
            self.assertEqual(response["error"]["code"], -32004, method)
            self.assertEqual(response["error"]["data"][0]["reason"], "UNSUPPORTED_OPERATION")
        response = self.rpc("CreateTaskPushNotificationConfig", {})
        self.assertEqual(response["error"]["code"], -32003)

    def test_version_header(self):
        response = self.rpc("ListTasks", {}, headers={"A2A-Version": "0.3"})
        self.assertEqual(response["error"]["code"], -32009)
        response = self.rpc("ListTasks", {}, headers={"A2A-Version": "1.0"})
        self.assertNotIn("error", response)

    def test_return_immediately_and_cancel(self):
        response = self.rpc(
            "SendMessage",
            {
                "message": self.message(data={"tags": ["devops"], "maxResults": 498}),
                "configuration": {"returnImmediately": True},
            },
        )
        task = response["result"]["task"]
        task_id = task["id"]
        self.assertIn(task["status"]["state"], ("TASK_STATE_SUBMITTED", "TASK_STATE_WORKING"))
        deadline = time.time() + 3
        while time.time() < deadline:
            with self.mock.lock:
                if self.mock.actor_inputs and self.mock.actor_inputs[-1].get("maxResults") == 498:
                    break
            time.sleep(0.01)
        canceled = self.rpc("CancelTask", {"id": task_id})
        self.assertEqual(canceled["result"]["status"]["state"], "TASK_STATE_CANCELED")
        deadline = time.time() + 3
        while time.time() < deadline and not self.mock.aborts:
            time.sleep(0.01)
        self.assertTrue(self.mock.aborts)
        got = self.rpc("GetTask", {"id": task_id})
        self.assertEqual(got["result"]["status"]["state"], "TASK_STATE_CANCELED")

    def test_return_immediately_completes(self):
        response = self.rpc(
            "SendMessage",
            {
                "message": self.message(data={"tags": ["devops"], "maxResults": 4}),
                "configuration": {"returnImmediately": True},
            },
        )
        task_id = response["result"]["task"]["id"]
        deadline = time.time() + 3
        state = None
        while time.time() < deadline:
            got = self.rpc("GetTask", {"id": task_id})
            state = got["result"]["status"]["state"]
            if state in ("TASK_STATE_COMPLETED", "TASK_STATE_FAILED"):
                break
            time.sleep(0.02)
        self.assertEqual(state, "TASK_STATE_COMPLETED")
        self.assertEqual(got["result"]["artifacts"][0]["parts"][0]["data"]["count"], len(FIXTURE_ROWS))

    def test_actor_failure_becomes_failed_task(self):
        response = self.rpc("SendMessage", {"message": self.message(data={"tags": ["devops"], "maxResults": 499})})
        task = response["result"]["task"]
        self.assertEqual(task["status"]["state"], "TASK_STATE_FAILED")
        self.assertIn("FAILED", task["status"]["message"]["parts"][0]["text"])
        self.assertEqual(task["artifacts"], [])

    def test_json_rpc_protocol_errors(self):
        status, _, body = request(self.base + "/a2a", "POST", raw="{not json")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["error"]["code"], -32700)
        status, _, body = request(self.base + "/a2a", "POST", {"jsonrpc": "1.0", "id": 1, "method": "ListTasks"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["error"]["code"], -32600)
        status, _, body = request(self.base + "/a2a", "POST", [])
        self.assertEqual(json.loads(body)["error"]["code"], -32600)

    def test_batch_requests(self):
        batch = [
            {"jsonrpc": "2.0", "id": 1, "method": "ListTasks", "params": {"pageSize": 5}},
            {"jsonrpc": "2.0", "id": 2, "method": "GetTask", "params": {"id": "missing"}},
        ]
        status, _, body = request(self.base + "/a2a", "POST", batch)
        self.assertEqual(status, 200)
        results = json.loads(body)
        self.assertEqual(len(results), 2)
        self.assertIn("result", results[0])
        self.assertEqual(results[1]["error"]["code"], -32001)

    def test_notification_returns_no_content(self):
        status, _, body = request(
            self.base + "/a2a",
            "POST",
            {"jsonrpc": "2.0", "method": "ListTasks", "params": {}},
        )
        self.assertEqual(status, 204)
        self.assertEqual(body, b"")

    def test_task_history_length_and_pagination(self):
        context_id = "ctx-page-1"
        ids = []
        for idx in range(3):
            sent = self.rpc(
                "SendMessage",
                {
                    "message": self.message(
                        data={"tags": ["devops"], "maxResults": idx + 1}, context_id=context_id
                    )
                },
            )
            ids.append(sent["result"]["task"]["id"])
        page1 = self.rpc("ListTasks", {"contextId": context_id, "pageSize": 2})
        self.assertEqual(len(page1["result"]["tasks"]), 2)
        self.assertEqual(page1["result"]["totalSize"], 3)
        self.assertTrue(page1["result"]["nextPageToken"])
        page2 = self.rpc(
            "ListTasks", {"contextId": context_id, "pageSize": 2, "pageToken": page1["result"]["nextPageToken"]}
        )
        self.assertEqual(len(page2["result"]["tasks"]), 1)
        self.assertEqual(page2["result"]["nextPageToken"], "")
        got = self.rpc("GetTask", {"id": ids[0], "historyLength": 1})
        self.assertEqual(len(got["result"]["history"]), 1)
        got = self.rpc("GetTask", {"id": ids[0], "historyLength": 0})
        self.assertNotIn("history", got["result"])


class AuthAndConfigTests(unittest.TestCase):
    def setUp(self):
        self.mock = MockApify(("127.0.0.1", 0))
        self.mock_thread = threading.Thread(target=self.mock.serve_forever, daemon=True)
        self.mock_thread.start()
        self.mock_url = f"http://127.0.0.1:{self.mock.server_address[1]}"
        self.httpds = []

    def tearDown(self):
        for httpd in self.httpds:
            httpd.shutdown()
            httpd.server_close()
        self.mock.shutdown()
        self.mock.server_close()

    def make_server(self, token="test-token", bearer_token=""):
        client = server.ApifyClient(
            token=token,
            base_url=self.mock_url,
            actor="benthepythondev~remote-jobs-intelligence",
            timeout=5,
            poll_interval=0.01,
        )
        httpd = server.create_server("127.0.0.1", 0, client=client, public_url="", bearer_token=bearer_token)
        self.httpds.append(httpd)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        return httpd, f"http://127.0.0.1:{httpd.server_address[1]}"

    def test_bearer_token_protects_rpc_and_card_declares_scheme(self):
        httpd, base = self.make_server(bearer_token="s3cret")
        message = {"messageId": "m1", "role": "ROLE_USER", "parts": [{"data": {"tags": ["devops"], "maxResults": 3}}]}
        payload = {"jsonrpc": "2.0", "id": 1, "method": "SendMessage", "params": {"message": message}}
        status, _, _ = request(base + "/a2a", "POST", payload)
        self.assertEqual(status, 401)
        status, _, _ = request(base + "/a2a", "POST", payload, {"Authorization": "Bearer wrong"})
        self.assertEqual(status, 401)
        status, _, body = request(base + "/a2a", "POST", payload, {"Authorization": "Bearer s3cret"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["result"]["task"]["status"]["state"], "TASK_STATE_COMPLETED")
        status, _, card_body = request(base + "/.well-known/agent-card.json")
        self.assertEqual(status, 200)
        card = json.loads(card_body)
        self.assertIn("bearerAuth", card["securitySchemes"])
        self.assertEqual(card["securitySchemes"]["bearerAuth"]["httpAuthSecurityScheme"]["scheme"], "Bearer")
        self.assertEqual(card["securityRequirements"], [{"schemes": {"bearerAuth": {"list": []}}}])

    def test_missing_apify_token_fails_task_with_actionable_message(self):
        _, base = self.make_server(token="")
        message = {"messageId": "m1", "role": "ROLE_USER", "parts": [{"data": {"tags": ["devops"], "maxResults": 3}}]}
        status, _, body = request(
            base + "/a2a", "POST", {"jsonrpc": "2.0", "id": 1, "method": "SendMessage", "params": {"message": message}}
        )
        self.assertEqual(status, 200)
        task = json.loads(body)["result"]["task"]
        self.assertEqual(task["status"]["state"], "TASK_STATE_FAILED")
        self.assertIn("APIFY_TOKEN", task["status"]["message"]["parts"][0]["text"])

    def test_bad_apify_token_is_failed_not_crash(self):
        _, base = self.make_server(token="wrong-token")
        message = {"messageId": "m1", "role": "ROLE_USER", "parts": [{"data": {"tags": ["devops"], "maxResults": 3}}]}
        status, _, body = request(
            base + "/a2a", "POST", {"jsonrpc": "2.0", "id": 1, "method": "SendMessage", "params": {"message": message}}
        )
        self.assertEqual(status, 200)
        task = json.loads(body)["result"]["task"]
        self.assertEqual(task["status"]["state"], "TASK_STATE_FAILED")
        self.assertIn("401", task["status"]["message"]["parts"][0]["text"])


class HelperTests(unittest.TestCase):
    def test_build_actor_input_defaults_and_validation(self):
        self.assertEqual(server.build_actor_input({}), DEFAULT_INPUT)
        self.assertEqual(
            server.build_actor_input({"tags": ["DevOps"]}),
            {"tags": ["devops"], "maxResults": 100},
        )
        self.assertEqual(
            server.build_actor_input(
                {
                    "tags": ["DevOps", "devops", "Programming"],
                    "company": " CrowdStrike ",
                    "location": " US Only ",
                    "maxResults": 25,
                }
            ),
            {
                "tags": ["devops", "programming"],
                "company": "CrowdStrike",
                "location": "US Only",
                "maxResults": 25,
            },
        )
        self.assertEqual(server.build_actor_input({"maxResults": "25"}), {"maxResults": 25})
        self.assertEqual(
            server.build_actor_input({"company": None, "location": None, "maxResults": None}),
            DEFAULT_INPUT,
        )
        for bad in (
            {"maxResults": 0},
            {"maxResults": -1},
            {"maxResults": 501},
            {"maxResults": True},
            {"maxResults": 3.5},
            {"maxResults": "abc"},
            {"tags": [123]},
            {"tags": ["x" * 101]},
            {"tags": ["a"] * 51},
            {"company": 1},
            {"company": "x" * 201},
            {"location": 5},
            {"location": "x" * 201},
            {"tags": ["devops"], "unknown": 1},
        ):
            with self.assertRaises(server.InvalidParams):
                server.build_actor_input(bad)

    def test_parse_text_extracts_terms_and_limits(self):
        self.assertEqual(server._parse_text("Search RemoteOK for devops jobs"), {"tags": ["devops"]})
        self.assertEqual(
            server._parse_text("Find remote programming jobs at CrowdStrike, limit 5"),
            {"tags": ["programming"], "company": "CrowdStrike", "maxResults": 5},
        )
        self.assertEqual(
            server._parse_text("Show worldwide remote jobs on RemoteOK"), {"location": "Worldwide"}
        )
        self.assertEqual(
            server._parse_text("Get design jobs in Europe, maxResults 10"),
            {"tags": ["design"], "location": "Europe", "maxResults": 10},
        )
        self.assertEqual(
            server._parse_text('Search "machine learning" jobs across RemoteOK'),
            {"tags": ["machine learning"]},
        )
        self.assertEqual(
            server._parse_text(
                "tags: react, typescript; company: Acme; location: US Only; limit 30"
            ),
            {
                "tags": ["react", "typescript"],
                "company": "Acme",
                "location": "US Only",
                "maxResults": 30,
            },
        )
        self.assertEqual(server._parse_text("Find customer support jobs"), {"tags": ["customer support"]})
        self.assertEqual(server._parse_text("List open jobs"), {})

    def test_wants_summary(self):
        self.assertTrue(server._wants_summary("Summarize RemoteOK salary coverage"))
        self.assertTrue(server._wants_summary("Break down top tags and companies"))
        self.assertTrue(server._wants_summary("What is the average salary and salary coverage?"))
        self.assertTrue(server._wants_summary("How many jobs are US only?"))
        self.assertFalse(server._wants_summary("Search RemoteOK for devops jobs"))
        self.assertFalse(server._wants_summary("Find remote programming jobs at CrowdStrike"))

    def test_summarize_jobs_handles_empty_and_malformed_rows(self):
        summary = server.summarize_jobs([{"status": "no_results", "message": "no rows"}])
        self.assertEqual(summary["job_count"], 0)
        self.assertEqual(summary["company_count"], 0)
        self.assertEqual(summary["with_salary_count"], 0)
        self.assertEqual(summary["by_tag"], {})
        self.assertEqual(summary["top_companies"], {})
        self.assertEqual(summary["by_location"], {})
        self.assertIsNone(summary["salary_usd_yearly"]["lowest_min"])
        self.assertIsNone(summary["newest_date"])
        self.assertIsNone(summary["first_job"])

        summary = server.summarize_jobs(
            [
                "not a row",
                {"status": "no_results", "message": "x"},
                {
                    "position": "Solo",
                    "company": " Solo Co ",
                    "location": "",
                    "tags": "design",
                    "salary_min": None,
                    "salary_max": 50000,
                    "description": "hi",
                    "apply_url": "https://remoteOK.com/x",
                    "company_logo": "",
                    "date": "2026-12-25T00:00:00+00:00",
                },
                {
                    "position": "Second",
                    "company": "Solo Co",
                    "location": "Europe",
                    "tags": ["design", 123],
                    "salary_min": 60000,
                    "salary_max": 90000,
                    "date": "2026-12-26T00:00:00+00:00",
                },
            ]
        )
        self.assertEqual(summary["job_count"], 2)
        self.assertEqual(summary["company_count"], 1)
        self.assertEqual(summary["with_salary_count"], 2)
        self.assertEqual(summary["salary_usd_yearly"]["jobs_with_salary"], 2)
        self.assertEqual(summary["salary_usd_yearly"]["lowest_min"], 60000)
        self.assertEqual(summary["salary_usd_yearly"]["highest_max"], 90000)
        self.assertEqual(summary["salary_usd_yearly"]["mean_min"], 60000)
        self.assertEqual(summary["salary_usd_yearly"]["mean_max"], 70000)
        self.assertEqual(summary["salary_usd_yearly"]["median_min"], 60000)
        self.assertEqual(summary["salary_usd_yearly"]["median_max"], 70000)
        self.assertEqual(summary["by_tag"], {"design": 2})
        self.assertEqual(summary["top_companies"], {"Solo Co": 2})
        self.assertEqual(summary["by_location"], {"Europe": 1})
        self.assertEqual(summary["missing_location_count"], 1)
        self.assertEqual(summary["description_present_count"], 1)
        self.assertEqual(summary["with_apply_url_count"], 1)
        self.assertEqual(summary["newest_date"], "2026-12-26T00:00:00+00:00")
        self.assertEqual(summary["oldest_date"], "2026-12-25T00:00:00+00:00")

    def test_summary_statistics_median_and_mean(self):
        self.assertEqual(server._median([10, 20, 30]), 20)
        self.assertEqual(server._median([10, 20, 30, 40]), 25)
        self.assertEqual(server._median([]), None)
        self.assertEqual(server._mean([10, 20]), 15)
        self.assertEqual(server._mean([]), None)
        summary = server.summarize_jobs(
            [
                {"position": "A", "salary_min": 30000, "salary_max": 60000},
                {"position": "B", "salary_min": 50000, "salary_max": 80000},
                {"position": "C", "salary_min": 40000, "salary_max": 70000},
            ]
        )
        stats = summary["salary_usd_yearly"]
        self.assertEqual(stats["lowest_min"], 30000)
        self.assertEqual(stats["highest_max"], 80000)
        self.assertEqual(stats["median_min"], 40000)
        self.assertEqual(stats["median_max"], 70000)
        self.assertEqual(stats["mean_min"], 40000)
        self.assertEqual(stats["mean_max"], 70000)

    def test_sample_output_matches_actor_row_shape_and_summary(self):
        rows = json.loads((ROOT / "examples" / "sample-output.json").read_text(encoding="utf-8"))
        self.assertEqual(len(rows), 3)
        for row in rows:
            self.assertEqual(len(row), 13)
            self.assertEqual(row["tags"], ["devops"])
            self.assertEqual(row["location"], "US Only")
            self.assertEqual(row["company"], "CrowdStrike")
            self.assertEqual(row["salary_min"], 0)
            self.assertEqual(row["salary_max"], 0)
            self.assertTrue(row["url"].startswith("https://remoteOK.com/remote-jobs/"))
            self.assertTrue(row["apply_url"].startswith("https://remoteOK.com/remote-jobs/"))
        summary = server.summarize_jobs(rows)
        self.assertEqual(summary["job_count"], 3)
        self.assertEqual(summary["company_count"], 1)
        self.assertEqual(summary["with_salary_count"], 0)
        self.assertEqual(summary["by_tag"], {"devops": 3})
        self.assertEqual(summary["by_location"], {"US Only": 3})
        self.assertEqual(summary["top_companies"], {"CrowdStrike": 3})
        self.assertEqual(summary["description_present_count"], 3)
        self.assertEqual(summary["first_job"]["id"], "1139536")

    def test_job_rows_drops_markers_and_empty_rows(self):
        rows = server._job_rows(
            [
                {"status": "no_results", "message": "x"},
                "bad",
                {"position": "A"},
                {"url": "https://remoteOK.com/remote-jobs/a"},
                {"position": "  ", "url": "  "},
            ]
        )
        self.assertEqual(len(rows), 2)

    def test_validate_card(self):
        card = json.loads((ROOT / "agent-card.json").read_text(encoding="utf-8"))
        self.assertEqual(generate_card.validate_card(card), [])
        broken = json.loads(json.dumps(card))
        broken["supportedInterfaces"][0]["protocolBinding"] = "REST"
        broken["skills"] = []
        errors = generate_card.validate_card(broken)
        self.assertTrue(any("protocolBinding" in e for e in errors))
        self.assertTrue(any("skills" in e for e in errors))
