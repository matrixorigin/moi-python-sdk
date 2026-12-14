import json
import unittest

from moi_product_sdk.client import _parse_error, _parse_response
from moi_product_sdk.errors import Error


OAUTH_USER_CODE_MARKER = "OAUTH-USER-CODE-SECRET"
OAUTH_VERIFICATION_URL_MARKER = "OAUTH-VERIFICATION-SECRET"


class ErrorCorrelationTest(unittest.TestCase):
    def assert_invalid_response_omits_unverified_data(self, error: Error) -> None:
        self.assertEqual(error.details, {})
        self.assertIsNone(error.data)
        encoded = json.dumps(vars(error), sort_keys=True)
        for sensitive in (OAUTH_USER_CODE_MARKER, OAUTH_VERIFICATION_URL_MARKER):
            self.assertNotIn(sensitive, encoded)

    def test_product_errors_preserve_owner_repair_data(self) -> None:
        feedback = {"diagnostics": [{"field": "name", "reason": "required"}]}
        details = {"reason": "invalid"}
        body = json.dumps({"code": "ErrValidation", "message": "A value is required", "details": details, "data": feedback}).encode()
        error = _parse_error(422, body, "request-1")
        self.assertEqual((error.code, error.message, error.request_id), ("ErrValidation", "A value is required", "request-1"))
        self.assertEqual(error.details, details)
        self.assertEqual(error.data, feedback)
        with self.assertRaises(Error) as raised:
            _parse_response(body, "request-1", status=200)
        self.assertEqual((raised.exception.code, raised.exception.message, raised.exception.status, raised.exception.request_id),
                         ("ErrValidation", "A value is required", 200, "request-1"))
        self.assertEqual(raised.exception.details, details)
        self.assertEqual(raised.exception.data, feedback)

    def test_product_http_error_with_structured_diagnostic_preserves_public_code(self) -> None:
        for diagnostic in (
            {"domain": "semantic_model", "reason": "TABLE_NOT_IN_MODEL", "metadata": {"table": "payments"}},
            {"code": "diagnostic", "message": "not the public message"},
        ):
            with self.subTest(diagnostic=diagnostic):
                body = {"code": "ErrParamInvalid", "msg": "Table is not in the model", "error": diagnostic}
                error = _parse_error(400, json.dumps(body).encode(), "request-1")
                self.assertEqual((error.code, error.message, error.status, error.request_id),
                                 ("ErrParamInvalid", "Table is not in the model", 400, "request-1"))

    def test_a2a_http_error_rejects_malformed_protocol(self) -> None:
        valid = {"jsonrpc": "2.0", "id": "x", "error": {"code": -32005, "message": "denied"}}
        malformed = [
            {**valid, "jsonrpc": "1.0"},
            {"jsonrpc": "2.0", "error": valid["error"]},
            *({**valid, "id": value} for value in (True, {}, [])),
            {**valid, "result": {}},
            *({**valid, "error": {"code": code, "message": "denied"}} for code in (None, True, 1.5, 0, 200)),
            {**valid, "error": {"code": -32005, "message": None}},
            {**valid, "error": {"code": -32005, "message": ""}},
            {**valid, "error": {"code": -32005, "message": " \t\n"}},
        ]
        for value in malformed:
            with self.subTest(value=value):
                value["error"]["data"] = {
                    "user_code": OAUTH_USER_CODE_MARKER,
                    "verification_url": OAUTH_VERIFICATION_URL_MARKER,
                }
                error = _parse_error(403, json.dumps(value).encode(), "header-request")
                self.assertEqual((error.code, error.status, error.request_id), ("ErrResponseInvalid", 403, "header-request"))
                self.assert_invalid_response_omits_unverified_data(error)

    def test_business_error_uses_header_request_id(self) -> None:
        with self.assertRaises(Error) as raised:
            _parse_response(
                b'{"code":"ErrConflict","msg":"name already exists","details":{"request_id":"body-id"}}',
                "header-id",
            )

        self.assertEqual("header-id", raised.exception.request_id)
        self.assertEqual((raised.exception.code, raised.exception.message), ("ErrConflict", "name already exists"))
        self.assertEqual(raised.exception.details, {"request_id": "body-id"})

    def test_http_200_business_error_requires_nonblank_message(self) -> None:
        cases = (
            ("missing message", {"code": "ErrConflict", "details": {"reason": "conflict"}}),
            ("empty msg", {"code": "ErrConflict", "msg": "", "details": {"reason": "conflict"}}),
            ("empty message", {"code": "ErrConflict", "message": "", "details": {"reason": "conflict"}}),
            ("numeric msg", {"code": "ErrConflict", "msg": 42, "details": {"reason": "conflict"}}),
            ("whitespace msg", {"code": "ErrConflict", "msg": " \t\n", "details": {"reason": "conflict"}}),
            ("whitespace message", {"code": "ErrConflict", "message": " \t\n", "details": {"reason": "conflict"}}),
            ("whitespace code", {"code": " \t\n", "msg": "conflict", "details": {"reason": "conflict"}}),
            ("padded code", {"code": " ErrConflict ", "msg": "conflict", "details": {"reason": "conflict"}}),
            ("invalid code", {"code": True, "msg": "conflict", "details": {"reason": "conflict"}}),
            ("response invalid code", {"code": "ErrResponseInvalid", "msg": "conflict", "details": {"reason": "conflict"}}),
            ("transport unavailable code", {"code": "ErrTransportUnavailable", "msg": "conflict", "details": {"reason": "conflict"}}),
            ("timeout code", {"code": "ErrTimeout", "msg": "conflict", "details": {"reason": "conflict"}}),
            ("request cancelled code", {"code": "ErrRequestCancelled", "msg": "conflict", "details": {"reason": "conflict"}}),
        )
        repair_data = {
            "repair": "retry",
            "user_code": OAUTH_USER_CODE_MARKER,
            "verification_url": OAUTH_VERIFICATION_URL_MARKER,
        }
        for name, payload in cases:
            with self.subTest(name=name):
                with self.assertRaises(Error) as raised:
                    _parse_response(json.dumps({**payload, "data": repair_data}).encode(), "request-1", status=200)
                self.assertEqual((raised.exception.code, raised.exception.status, raised.exception.request_id),
                                 ("ErrResponseInvalid", 200, "request-1"))
                self.assertEqual(raised.exception.message, "product response is not a valid envelope")
                self.assert_invalid_response_omits_unverified_data(raised.exception)

    def test_http_error_uses_header_request_id(self) -> None:
        error = _parse_error(409, b'{"code":"ErrConflict","msg":"name already exists"}', "header-id")

        self.assertEqual("header-id", error.request_id)

    def test_http_error_business_error_message_contract(self) -> None:
        cases = (
            ("valid msg", {"code": "ErrConflict", "msg": "name already exists"}, "ErrConflict"),
            ("valid message", {"code": "ErrConflict", "message": "name already exists"}, "ErrConflict"),
            ("missing message", {"code": "ErrConflict"}, "ErrResponseInvalid"),
            ("empty msg", {"code": "ErrConflict", "msg": ""}, "ErrResponseInvalid"),
            ("empty message", {"code": "ErrConflict", "message": ""}, "ErrResponseInvalid"),
            ("numeric msg", {"code": "ErrConflict", "msg": 42}, "ErrResponseInvalid"),
            ("whitespace msg", {"code": "ErrConflict", "msg": " \t\n"}, "ErrResponseInvalid"),
            ("whitespace message", {"code": "ErrConflict", "message": " \t\n"}, "ErrResponseInvalid"),
            ("whitespace code", {"code": " \t\n", "msg": "name already exists"}, "ErrResponseInvalid"),
            ("transport unavailable code", {"code": "ErrTransportUnavailable", "msg": "name already exists"}, "ErrResponseInvalid"),
            ("timeout code", {"code": "ErrTimeout", "msg": "name already exists"}, "ErrResponseInvalid"),
            ("request cancelled code", {"code": "ErrRequestCancelled", "msg": "name already exists"}, "ErrResponseInvalid"),
        )
        details = {"reason": "conflict"}
        repair_data = {
            "repair": "retry",
            "user_code": OAUTH_USER_CODE_MARKER,
            "verification_url": OAUTH_VERIFICATION_URL_MARKER,
        }
        for status in (200, 422):
            for name, value, expected_code in cases:
                with self.subTest(status=status, name=name):
                    error = _parse_error(status, json.dumps({**value, "details": details, "data": repair_data}).encode(), "request-1")
                    self.assertEqual((error.code, error.status, error.request_id), (expected_code, status, "request-1"))
                    self.assertTrue(error.message)
                    if expected_code == "ErrResponseInvalid":
                        self.assert_invalid_response_omits_unverified_data(error)
                        continue
                    self.assertEqual(error.message, "name already exists")
                    self.assertEqual(error.details, details)
                    self.assertEqual(error.data, repair_data)

    def test_legacy_error_code_envelope_is_preserved(self) -> None:
        details = {"reason": "legacy"}
        repair_data = {"repair": "retry"}
        for status in (200, 403):
            for message_field in ("msg", "message"):
                with self.subTest(status=status, message_field=message_field):
                    body = {"error_code": "ErrRuntimeArtifactUploadDenied", message_field: "artifact upload denied", "details": details, "data": repair_data}
                    error = _parse_error(status, json.dumps(body).encode(), "header-id")
                    self.assertEqual((error.code, error.message, error.status, error.request_id),
                                     ("ErrRuntimeArtifactUploadDenied", "artifact upload denied", status, "header-id"))
                    self.assertEqual(error.details, details)
                    self.assertEqual(error.data, repair_data)

    def test_invalid_legacy_error_code_envelope_is_rejected(self) -> None:
        cases = (
            ("missing code", {"msg": "artifact upload denied"}),
            ("empty code", {"error_code": "", "msg": "artifact upload denied"}),
            ("whitespace code", {"error_code": " \t\n", "msg": "artifact upload denied"}),
            ("numeric code", {"error_code": 42, "msg": "artifact upload denied"}),
            ("missing message", {"error_code": "ErrRuntimeArtifactUploadDenied"}),
            ("null message", {"error_code": "ErrRuntimeArtifactUploadDenied", "msg": None}),
            ("empty msg", {"error_code": "ErrRuntimeArtifactUploadDenied", "msg": ""}),
            ("empty message", {"error_code": "ErrRuntimeArtifactUploadDenied", "message": ""}),
            ("whitespace msg", {"error_code": "ErrRuntimeArtifactUploadDenied", "msg": " \t\n"}),
            ("whitespace message", {"error_code": "ErrRuntimeArtifactUploadDenied", "message": " \t\n"}),
            ("transport unavailable code", {"error_code": "ErrTransportUnavailable", "msg": "artifact upload denied"}),
            ("timeout code", {"error_code": "ErrTimeout", "msg": "artifact upload denied"}),
            ("request cancelled code", {"error_code": "ErrRequestCancelled", "msg": "artifact upload denied"}),
        )
        details = {"reason": "legacy"}
        repair_data = {
            "repair": "retry",
            "user_code": OAUTH_USER_CODE_MARKER,
            "verification_url": OAUTH_VERIFICATION_URL_MARKER,
        }
        for status in (200, 403):
            for name, value in cases:
                with self.subTest(status=status, name=name):
                    error = _parse_error(status, json.dumps({**value, "details": details, "data": repair_data}).encode(), "header-id")
                    self.assertEqual((error.code, error.status, error.request_id),
                                     ("ErrResponseInvalid", status, "header-id"))
                    self.assertTrue(error.message)
                    self.assert_invalid_response_omits_unverified_data(error)

    def test_invalid_nested_error_is_rejected(self) -> None:
        cases = (
            ("empty code", ""),
            ("whitespace code", " \t\n"),
            ("transport unavailable code", "ErrTransportUnavailable"),
            ("timeout code", "ErrTimeout"),
            ("request cancelled code", "ErrRequestCancelled"),
        )
        for name, code in cases:
            with self.subTest(name=name):
                error = _parse_error(403, json.dumps({"error": {"code": code, "message": "denied"}}).encode(), "header-id")
                self.assertEqual((error.code, error.status, error.request_id), ("ErrResponseInvalid", 403, "header-id"))
                self.assertTrue(error.message)
        for message in ("", " \t\n"):
            with self.subTest(message=message):
                error = _parse_error(403, json.dumps({"error": {"code": "actor_not_linked", "message": message}}).encode(), "header-id")
                self.assertEqual((error.code, error.status, error.request_id), ("ErrResponseInvalid", 403, "header-id"))
                self.assertTrue(error.message)

    def test_body_request_id_is_not_a_transport_fallback(self) -> None:
        with self.assertRaises(Error) as raised:
            _parse_response(
                b'{"code":"ErrConflict","msg":"name already exists","details":{"request_id":"body-id"}}'
            )

        self.assertEqual("", raised.exception.request_id)

    def test_invalid_required_envelope_uses_header_request_id(self) -> None:
        with self.assertRaises(Error) as raised:
            _parse_response(b'{"unexpected":"response"}', "header-id", require_envelope=True)

        self.assertEqual("ErrResponseInvalid", raised.exception.code)
        self.assertEqual("header-id", raised.exception.request_id)


if __name__ == "__main__":
    unittest.main()
