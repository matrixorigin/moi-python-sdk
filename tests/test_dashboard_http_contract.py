import json
import threading
import unittest
import urllib.parse
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from google.protobuf import json_format

import moi_product_sdk as sdk
from moi_product_sdk.client import SQLQueryResult
from loopback_http import loopback_proxy_environment


class DashboardHTTPContractTest(unittest.TestCase):
    def test_requests_and_results_match_shared_owner_contract(self):
        self.enterContext(loopback_proxy_environment())
        cases = json.loads((Path(__file__).resolve().parents[2] / "go-sdk/testdata/dashboard_http_contract.json").read_text())
        current, requests = {}, []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def record(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                requests.append((
                    self.command,
                    self.path,
                    self.headers.get("X-API-Key"),
                    self.headers.get("Authorization"),
                    self.headers.get("Cookie"),
                    self.headers.get("X-Workspace-ID"),
                    self.headers.get("X-MOI-Role-ID"),
                    raw or b"null",
                ))
                csv = current.get("csv")
                self.send_response(current["status"])
                self.send_header("Content-Type", "text/csv; charset=utf-8" if csv is not None else "application/json")
                self.end_headers()
                self.wfile.write(csv.encode() if csv is not None else json.dumps(current["response"]).encode())

            do_GET = record
            do_POST = record
            do_PATCH = record
            do_DELETE = record

        server = HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        service = sdk.Client(
            f"http://127.0.0.1:{server.server_port}/newmoi",
            sdk.with_api_key("synthetic-key"),
            sdk.with_token("synthetic-bearer"),
            sdk.with_session_cookie("moi_session=synthetic"),
            sdk.with_workspace_current_role_id("workspace-1", "7"),
        ).dashboard("workspace-1")
        types = {
            "create": (sdk.DataDashboardMutationRequest, sdk.DataDashboard),
            "list": (sdk.DataDashboardListRequest, sdk.DataDashboardListResult),
            "get": (None, sdk.DataDashboard),
            "update": (sdk.DataDashboardMutationRequest, sdk.DataDashboardMutationResult),
            "delete": (None, sdk.DataDashboardMutationResult),
            "get-data-dashboard-publication": (None, sdk.DataDashboardPublication),
            "publish-data-dashboard": (sdk.DataDashboardPublishRequest, sdk.DataDashboardPublication),
            "get-public-data-dashboard": (None, sdk.PublicDataDashboard),
            "get-public-data-dashboard-chart-result": (None, sdk.DataDashboardChartExecution),
            "create-chart": (sdk.DataDashboardChartMutationRequest, sdk.DataDashboardChart),
            "update-chart": (sdk.DataDashboardChartMutationRequest, sdk.DataDashboardChart),
            "delete-chart": (None, sdk.DataDashboardMutationResult),
            "update-chart-order": (sdk.DataDashboardChartOrderRequest, sdk.DataDashboardChartOrderRequest),
            "preview-sql": (None, SQLQueryResult),
            "generate-sql": (None, sdk.DataDashboardGeneratedSQLResult),
            "refresh": (None, sdk.DataDashboardChartRuns),
            "run-chart": (None, sdk.DataDashboardChartRun),
            "chart-result": (None, sdk.DataDashboardChartExecution),
            "download-chart-result": (None, None),
            "drill-through": (sdk.DataDashboardDrillThroughRequest, sdk.DataDashboardDrillThroughResult),
            "download-drill-through": (sdk.DataDashboardDrillThroughRequest, None),
            "task-execution-overview": (None, None),
        }
        for case in cases:
            with self.subTest(case=case["name"]):
                current.clear()
                current.update(case)
                requests.clear()
                request_type, response_type = types[case["operation"]]
                args = []
                for key in ("dashboard_id", "public_token", "chart_id"):
                    if key in case:
                        args.append(case[key])
                if request_type is not None:
                    args.append(json_format.ParseDict(case["input"], request_type()))
                elif case["operation"] == "preview-sql":
                    args.append(case["input"]["sql_text"])
                    if "chart_id" in case["input"]:
                        args.append(sdk.with_dashboard_preview_chart_id(case["input"]["chart_id"]))
                elif case["operation"] == "generate-sql":
                    args.extend([case["input"]["question"], case["input"]["title"]])
                for name, value in case["query"].items():
                    args.append(sdk.with_query_param(name, value))
                method = getattr(service, case["operation"].replace("-", "_"))
                if case["status"] >= 400:
                    with self.assertRaises(sdk.Error) as raised:
                        method(*args)
                    self.assertEqual((raised.exception.code, raised.exception.message, raised.exception.status), (case["response"]["code"], case["response"]["msg"], case["status"]))
                else:
                    result = method(*args)
                    if "csv" in case:
                        try:
                            self.assertEqual(result.read(), case["csv"].encode())
                        finally:
                            result.close()
                    elif case["operation"] == "task-execution-overview":
                        expected = case["response"]["data"]
                        self.assertEqual({key: getattr(result, key) for key in expected}, expected)
                    else:
                        self.assertEqual(result, json_format.ParseDict(case["response"]["data"], response_type()))
                self.assertEqual(len(requests), 1)
                method_name, raw_path, key, bearer, cookie, workspace, role_id, body = requests[0]
                path = urllib.parse.urlsplit(raw_path)
                if case.get("anonymous"):
                    self.assertEqual(
                        (method_name, path.path, key, bearer, cookie, workspace, role_id),
                        (case["method"], case["path"], None, None, None, None, None),
                    )
                else:
                    self.assertEqual(
                        (method_name, path.path, key, workspace, role_id),
                        (case["method"], case["path"], "synthetic-key", "workspace-1", "7"),
                    )
                self.assertEqual(urllib.parse.parse_qs(path.query, keep_blank_values=True), {name: [value] for name, value in case["query"].items()})
                # Compare exact JSON numeric values: 0 and 0.0 are the same
                # number; false is a distinct type, and large IDs never round.
                def number(value):
                    return ("number", Decimal(value))

                self.assertEqual(
                    json.loads(body, parse_int=number, parse_float=number),
                    json.loads(json.dumps(case["request"]), parse_int=number, parse_float=number),
                )

    def test_public_dashboard_anonymous_and_validation_boundaries(self):
        self.enterContext(loopback_proxy_environment())

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_GET(self):
                for header in ("X-API-Key", "Authorization", "Cookie", "X-Workspace-ID", "X-MOI-Role-ID"):
                    assert self.headers.get(header) is None, f"leaked {header}"
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                if self.path == "/newmoi/public/data-dashboards/leaked-token":
                    payload = {"code": "OK", "msg": "ok", "data": {"name": "board", "published_at": "2026-11-16T04:00:00Z", "charts": [{"ID": "c1", "Name": "Chart", "ChartType": "line", "SQLText": "SELECT secret"}]}}
                else:
                    payload = {"code": "OK", "msg": "ok", "data": {"name": "board", "published_at": "2026-11-16T04:00:00Z", "charts": []}}
                self.wfile.write(json.dumps(payload).encode())

        server = HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        client = sdk.Client(f"http://127.0.0.1:{server.server_port}/newmoi", sdk.with_unauthenticated())
        try:
            board = client.dashboard().get_public_data_dashboard("clean-token")
            self.assertEqual(board.name, "board")
            with self.assertRaises(sdk.Error) as leaked:
                client.dashboard().get_public_data_dashboard("leaked-token")
            self.assertEqual(leaked.exception.code, "ErrResponseInvalid")
            with self.assertRaises(sdk.Error) as missing_ws:
                client.dashboard().get_data_dashboard_publication("d-1")
            self.assertEqual(missing_ws.exception.code, sdk.ErrWorkspaceRequired.code)
            with self.assertRaises(TypeError):
                client.dashboard("ws-1").publish_data_dashboard("d-1", object())
            with self.assertRaises(sdk.Error) as missing_token:
                client.dashboard().get_public_data_dashboard("")
            self.assertEqual(missing_token.exception.code, sdk.ErrIDRequired.code)
        finally:
            server.shutdown()
            thread.join()
            server.server_close()

        with self.assertRaises(sdk.Error) as offline:
            client.dashboard().get_public_data_dashboard("tok-1")
        self.assertEqual(offline.exception.code, "ErrTransportUnavailable")
