import unittest
from unittest.mock import patch

import moi_product_sdk as sdk


class CurrentPrincipalTest(unittest.TestCase):
    def test_compact_bootstrap_preserves_effective_role(self):
        client = sdk.Client("http://localhost/newmoi", sdk.with_token("token"))
        payload = {
            "user": "alice", "role": "analyst", "is_admin": False,
            "user_info": {"id": "u1", "name": "alice", "status": "enabled", "reserved": False},
            "iam_context": {
                "explicit_role_id": "10",
                "effective_role_id": "10", "role_context_status": "ready",
            },
            "iam_snapshot_version": "snapshot1",
        }
        with patch.object(client, "_request", return_value=payload):
            result = client.workspace_members("ws1").current_principal()
        self.assertIsInstance(result, sdk.CurrentWorkspacePrincipalResult)
        self.assertEqual(result.user_info.id, "u1")
        context = result.iam_context
        self.assertEqual(context.effective_role_id, "10")
        self.assertEqual(context.explicit_role_id, "10")
        self.assertEqual(context.role_context_status, "ready")
        self.assertEqual(result.iam_snapshot_version, "snapshot1")
