import base64
import json
from pathlib import Path
import threading
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

import moi_product_sdk as sdk
from loopback_http import loopback_proxy_environment
from moi_product_sdk.routes import route_mappings


class WebappPublicHTTPContractTest(unittest.TestCase):
    def test_webapp_route_mappings(self):
        routes = [r for r in route_mappings() if r["sdk_method"].startswith("Client.webapp().")]
        self.assertEqual(routes, [{
            "language": "python", "sdk_method": "Client.webapp().current",
            "method": "GET", "path": "/newmoi/workspaces/:id/publications/current", "kind": "read",
        }])

    def test_invalid_publication_locator_never_connects(self):
        service = sdk.Client("http://127.0.0.1/newmoi", sdk.with_unauthenticated()).webapp()
        link_id = "Abcdefghijklmnopqrst_-"
        with patch("socket.create_connection", side_effect=AssertionError("unexpected connection")):
            for invalid in ("", "../workspace", "w" * 65, "ws\n", None):
                with self.subTest(workspace=invalid):
                    with self.assertRaises(sdk.Error) as failure:
                        service.current(invalid, link_id)
                    self.assertEqual(failure.exception.code, sdk.ErrWorkspaceRequired.code)
            for invalid in ("", link_id[:-1], link_id + "a", "!" * 22, link_id + "\n", None):
                with self.subTest(link=invalid):
                    with self.assertRaises(sdk.Error) as failure:
                        service.current("workspace-1", invalid)
                    self.assertEqual(failure.exception.code, sdk.ErrIDRequired.code)

    def test_publication_redirect_is_not_followed(self):
        self.enterContext(loopback_proxy_environment())
        self._run_scenario({
            "name": "redirect", "method": "GET", "operation": "current",
            "path": "/newmoi/workspaces/ws/publications/current",
            "input": {"workspace_id": "ws", "link_id": "Abcdefghijklmnopqrst_-"},
            "status": 302, "response_headers": {"Location": "/elsewhere"},
            "response": {},
        })

    def test_shared_http_contracts(self):
        self.enterContext(loopback_proxy_environment())
        cases = json.loads((Path(__file__).resolve().parents[1] / "testdata/webapp_public_http_contract.json").read_text())
        for scenario in cases:
            with self.subTest(scenario=scenario["name"]):
                self._run_scenario(scenario)

    def _run_scenario(self, scenario):
        observed = {}

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def _handle(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
                parsed = urllib.parse.urlsplit(self.path)
                observed.update(
                    method=self.command,
                    path=parsed.path,
                    query=urllib.parse.parse_qs(parsed.query, keep_blank_values=True),
                    body=raw,
                    content_type=self.headers.get("Content-Type"),
                    accept=self.headers.get("Accept"),
                    workspace=self.headers.get_all("X-Workspace-ID"),
                    role=self.headers.get("X-MOI-Role-ID"),
                    api_key=self.headers.get("X-API-Key"),
                    authorization=self.headers.get("Authorization"),
                    cookie=self.headers.get("Cookie"),
                    runtime=self.headers.get("X-MOI-Runtime-Authorization"),
                    legacy_link=self.headers.get("X-Webapp-Link"),
                    legacy_session=self.headers.get("X-Webapp-Session"),
                    publication=self.headers.get_all("X-MOI-Publication"),
                    probe=self.headers.get("X-Webapp-Probe"),
                )
                if scenario.get("response_base64"):
                    payload = base64.b64decode(scenario["response_base64"])
                else:
                    payload = json.dumps(scenario["response"], ensure_ascii=False).encode("utf-8")
                self.send_response(scenario["status"])
                self.send_header("Content-Type", scenario.get("response_content_type", "application/json"))
                for key, value in scenario.get("response_headers", {}).items():
                    self.send_header(key, value)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            do_GET = _handle
            do_POST = _handle
            do_PATCH = _handle
            do_DELETE = _handle

        server = HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.01), daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        client = sdk.Client(
            f"http://127.0.0.1:{server.server_port}/newmoi",
            sdk.with_api_key("private-key"),
            sdk.with_token("private-token"),
            sdk.with_session_cookie("private-cookie"),
            sdk.with_runtime_authorization("private-runtime-grant"),
            sdk.with_workspace_current_role_id("workspace-1", "7"),
            sdk.with_custom_header("X-Workspace-ID", "other-workspace"),
            sdk.with_custom_header("X-MOI-Role-ID", "8"),
            sdk.with_custom_header("X-MOI-Publication", "spoofed"),
            sdk.with_custom_header("x-webapp-LINK", "old-link"),
            sdk.with_custom_header("X-Webapp-Session", "old-session"),
            sdk.with_custom_header("Cookie", "private-cookie"),
            sdk.with_custom_header("Authorization", "Bearer private-token"),
            sdk.with_custom_header("X-API-Key", "private-key"),
            sdk.with_custom_header("X-Webapp-Probe", "preserved"),
        )
        service = client.webapp()
        locator = scenario["input"]
        self.assertEqual(scenario["operation"], "current")
        try:
            result = service.current(locator["workspace_id"], locator["link_id"])
        except sdk.Error as error:
            self.assertTrue(self._expects_error(scenario), error)
            if scenario["name"] in ("malformed-envelope", "redirect"):
                self.assertEqual(error.code, "ErrResponseInvalid")
            else:
                self.assertEqual(error.code, str(scenario["response"]["code"]))
                self.assertEqual(error.message, scenario["response"].get("msg") or scenario["response"]["message"])
            self.assertEqual(error.status, scenario["status"])
            self.assertEqual(error.request_id, scenario.get("response_headers", {}).get("X-Request-ID", ""))
        else:
            self.assertFalse(self._expects_error(scenario))
            self.assertEqual(result, scenario["response"]["data"])

        self.assertEqual(observed["method"], scenario["method"])
        self.assertEqual(observed["path"], scenario["path"])
        self.assertEqual(observed["query"], scenario.get("query", {}))
        self.assertEqual(observed["body"], b"")
        self.assertEqual(observed["publication"], [locator["link_id"]])
        self.assertEqual(observed["workspace"], [locator["workspace_id"]])
        for key in ("role", "api_key", "authorization", "cookie", "runtime", "legacy_link", "legacy_session"):
            self.assertIsNone(observed[key], key)
        self.assertEqual(observed["probe"], "preserved")
        self.assertEqual(observed["accept"], "application/json")
        self.assertIsNone(observed["content_type"])

    @staticmethod
    def _expects_error(scenario):
        return scenario["status"] >= 300 or scenario["name"] == "malformed-envelope"


if __name__ == "__main__":
    unittest.main()
