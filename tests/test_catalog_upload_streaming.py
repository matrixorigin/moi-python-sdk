import hashlib
import json
from pathlib import Path
import tempfile
import threading
import tracemalloc
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

import moi_product_sdk as sdk
from loopback_http import loopback_proxy_environment


FILE_SIZE = 2 * 1024 * 1024
IO_CHUNK_SIZE = 64 * 1024


class CatalogUploadStreamingTest(unittest.TestCase):
    def test_path_uploads_stay_below_file_size(self):
        for operation in ("ordinary", "private"):
            with self.subTest(operation=operation):
                observed, peak, result = self._run_upload(operation, source="path")
                self.assertEqual(observed["path"], self._expected_path(operation))
                self.assertEqual(observed["workspace"], "workspace-1")
                self.assertTrue(observed["prefix_valid"])
                self.assertTrue(observed["suffix_valid"])
                self.assertEqual(observed["file_length"], FILE_SIZE)
                self.assertEqual(observed["sha256"], self._zeros_sha256())
                self.assertEqual(observed["content_length"], observed["multipart_length"])
                self.assertLess(peak, FILE_SIZE)
                self.assertEqual(result.file_id, "uploaded-file")

    def test_bytes_uploads_keep_existing_contract(self):
        content = b"\x00\xffbinary\r\ncontent"
        for operation in ("ordinary", "private"):
            with self.subTest(operation=operation):
                observed, peak, result = self._run_upload(operation, source="bytes", content=content)
                self.assertIsNone(peak)
                self.assertEqual(observed["path"], self._expected_path(operation))
                self.assertEqual(observed["workspace"], "workspace-1")
                self.assertTrue(observed["prefix_valid"])
                self.assertTrue(observed["suffix_valid"])
                self.assertEqual(observed["file_length"], len(content))
                self.assertEqual(observed["sha256"], hashlib.sha256(content).hexdigest())
                self.assertEqual(observed["content_length"], observed["multipart_length"])
                self.assertEqual(result.file_id, "uploaded-file")

    @staticmethod
    def _expected_path(operation):
        if operation == "private":
            return "/newmoi/workspaces/workspace-1/catalog-files/uploads"
        return "/newmoi/catalog/file/upload"

    @staticmethod
    def _zeros_sha256():
        digest = hashlib.sha256()
        chunk = bytes(IO_CHUNK_SIZE)
        for _ in range(FILE_SIZE // IO_CHUNK_SIZE):
            digest.update(chunk)
        return digest.hexdigest()

    def _run_upload(self, operation, *, source, content=None):
        filename = f"{source}-{operation}.bin"
        file_size = FILE_SIZE if source == "path" else len(content)
        observed = {}

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def read_exact(self, length):
                chunks = []
                remaining = length
                while remaining:
                    chunk = self.rfile.read(min(IO_CHUNK_SIZE, remaining))
                    if not chunk:
                        raise AssertionError(f"unexpected EOF with {remaining} bytes remaining")
                    chunks.append(chunk)
                    remaining -= len(chunk)
                return b"".join(chunks)

            def do_POST(self):
                observed["path"] = self.path
                observed["workspace"] = self.headers.get("X-Workspace-ID")
                content_type = self.headers.get("Content-Type", "")
                boundary = content_type.rsplit("boundary=", 1)[-1]
                prefix = (
                    f"--{boundary}\r\n"
                    f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
                    "Content-Type: application/octet-stream\r\n\r\n"
                ).encode("utf-8")
                suffix = f"\r\n--{boundary}--\r\n".encode("utf-8")
                observed["content_length"] = int(self.headers.get("Content-Length", "0"))
                observed["multipart_length"] = len(prefix) + file_size + len(suffix)
                observed["prefix_valid"] = self.read_exact(len(prefix)) == prefix
                digest = hashlib.sha256()
                remaining = file_size
                while remaining:
                    chunk = self.rfile.read(min(IO_CHUNK_SIZE, remaining))
                    if not chunk:
                        raise AssertionError(f"unexpected file EOF with {remaining} bytes remaining")
                    digest.update(chunk)
                    remaining -= len(chunk)
                observed["file_length"] = file_size - remaining
                observed["sha256"] = digest.hexdigest()
                observed["suffix_valid"] = self.read_exact(len(suffix)) == suffix
                response = json.dumps({
                    "code": "OK",
                    "msg": "success",
                    "data": {
                        "file_id": "uploaded-file",
                        "original_name": filename,
                        "size": file_size,
                        "md5": observed["sha256"],
                    },
                }).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(response)))
                self.end_headers()
                self.wfile.write(response)

        self.enterContext(loopback_proxy_environment())
        server = HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.01), daemon=True)
        thread.start()
        peak = None
        try:
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / filename
                if source == "path":
                    with path.open("wb") as file:
                        file.truncate(FILE_SIZE)
                client = sdk.Client(
                    f"http://127.0.0.1:{server.server_port}/newmoi",
                    sdk.with_api_key("synthetic-key"),
                )
                service = client.catalog("workspace-1")
                if source == "path":
                    tracemalloc.start()
                try:
                    if source == "bytes":
                        if operation == "private":
                            result = service.upload_private_bytes(filename, content)
                        else:
                            result = service.upload_bytes(filename, content)
                    elif operation == "private":
                        result = service.upload_private_file(str(path))
                    else:
                        result = service.upload_file(str(path))
                    if source == "path":
                        _, peak = tracemalloc.get_traced_memory()
                finally:
                    if source == "path":
                        tracemalloc.stop()
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
        return observed, peak, result


if __name__ == "__main__":
    unittest.main()
