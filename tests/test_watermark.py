import io
import urllib.error
import unittest
import urllib.request
from unittest.mock import patch
from types import SimpleNamespace

from moi_product_sdk.client import Client, Error, with_api_key


class WatermarkTest(unittest.TestCase):
    def test_order_and_scope(self):
        client = Client("https://moi.example", with_api_key("test"))
        token = "1797426258164165547-12." + "a" * 43
        response = SimpleNamespace(headers={"X-MOI-Watermark": token})
        with patch("moi_product_sdk.client._open_product_response", return_value=response):
            for workspace, expected in [("a", None), ("a", token), ("b", None)]:
                req = urllib.request.Request("https://moi.example/api")
                req.add_header("X-Workspace-ID", workspace)
                client._watermark_transport.open(req, 1)
                self.assertEqual(expected, req.get_header("X-moi-watermark"))
                response.headers["X-MOI-Watermark"] = token.replace("-12", "-9")

    def test_http_error_records_watermark_before_translation(self):
        client = Client("https://moi.example", with_api_key("test"))
        token = "1797426258164165547-12." + "a" * 43
        url = "https://moi.example/api"
        error = urllib.error.HTTPError(url, 500, "failure", {"X-MOI-Watermark": token},
                                       io.BytesIO(b'{"code":"FAILED","message":"failure"}'))
        with patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaises(Error) as caught:
                client._watermark_transport.open(urllib.request.Request(url), 1)
        self.assertEqual(caught.exception.status, 500)
        req = urllib.request.Request(url)
        with patch("urllib.request.urlopen", return_value=SimpleNamespace(headers={})):
            client._watermark_transport.open(req, 1)
        self.assertEqual(req.get_header("X-moi-watermark"), token)
