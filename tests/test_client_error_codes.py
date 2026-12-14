import unittest

import moi_product_sdk as sdk
from moi_product_sdk import (
    ERR_REQUEST_CANCELLED,
    ERR_RESPONSE_INVALID,
    ERR_TIMEOUT,
    ERR_TRANSPORT_UNAVAILABLE,
)


class ClientErrorCodeContractTest(unittest.TestCase):
    def test_terminal_error_codes_are_public_root_exports(self) -> None:
        cases = (
            ("ERR_RESPONSE_INVALID", ERR_RESPONSE_INVALID, "ErrResponseInvalid"),
            ("ERR_TRANSPORT_UNAVAILABLE", ERR_TRANSPORT_UNAVAILABLE, "ErrTransportUnavailable"),
            ("ERR_TIMEOUT", ERR_TIMEOUT, "ErrTimeout"),
            ("ERR_REQUEST_CANCELLED", ERR_REQUEST_CANCELLED, "ErrRequestCancelled"),
        )
        for name, value, wire_value in cases:
            with self.subTest(name=name):
                self.assertEqual(wire_value, value)
                self.assertEqual(value, getattr(sdk, name))
                self.assertIn(name, sdk.__all__)


if __name__ == "__main__":
    unittest.main()
