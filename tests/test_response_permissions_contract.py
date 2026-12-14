import json
import unittest

import moi_product_sdk as sdk
import moi_product_sdk.client as sdk_client


class ResponsePermissionsContractTest(unittest.TestCase):
    def test_migrated_permissions_stay_outside_business_data(self):
        for message_type in (
            sdk_client.Connector, sdk_client.ImportTask, sdk_client.ExportTask,
            sdk_client.ExportTaskInfo, sdk_client.WorkspaceMember, sdk_client.DataTag,
        ):
            with self.subTest(message=message_type.__name__):
                data = {"id": "37", "name": "resource"}
                plain = sdk_client._product_message(data, message_type(), "business data")
                wire = {
                    "code": "OK", "data": data,
                    "permissions": {
                        "workspace_id": "workspace", "effective_role_id": "role",
                        "resources": [{
                            "resource_type": "workspace", "resource_id": "workspace",
                            "allowed_actions": [],
                        }],
                    },
                }
                projected = sdk_client._product_message(
                    sdk_client._parse_response(json.dumps(wire).encode(), ""),
                    message_type(), "business data",
                )
                self.assertEqual(plain, projected)
                with self.assertRaisesRegex(sdk.Error, "allowed_actions"):
                    sdk_client._product_message(
                        {**data, "allowed_actions": []}, message_type(), "business data",
                    )
