# MOI Product Python SDK

[简体中文](README_zh-CN.md)

Use the MatrixOne Intelligence (MOI) AI Studio product API from Python to manage workspaces, Catalog resources and files, workflows, knowledge bases, SQL, and agents. The server enforces workspace and role permissions.

## Requirements and installation

Use Python 3.11 or newer. The distribution name is `moi-product-sdk` and the import name is `moi_product_sdk`.

### Install from PyPI

In an activated Python virtual environment, install the latest stable version available on PyPI and verify the import:

```sh
python -m pip install moi-product-sdk
python -c "from importlib.metadata import version; import moi_product_sdk; print(version('moi-product-sdk'))"
```

See [PyPI](https://pypi.org/project/moi-product-sdk/) for available versions.

## Authentication and quickstart

Create an AI Studio personal access token (PAT) in the MOI console. The example reads the endpoint and token from the environment and passes them explicitly to the client. The SDK sends the raw token as `X-API-Key`, without a `Bearer` prefix. Use the hosted endpoint below or the full API endpoint and path prefix supplied by your deployment administrator. Send the token only to a trusted AI Studio product endpoint. Inject it through a protected environment and keep it out of source, shell history, and logs.

```sh
export PRODUCT_API_BASE_URL='https://api.moi.matrixorigin.cn/v5'
export PRODUCT_API_KEY='YOUR_PERSONAL_ACCESS_TOKEN'
```

Save the following as `list_workspaces.py` and run `python list_workspaces.py` to list the workspaces visible to your account.

```python
import os

import moi_product_sdk as sdk

client = sdk.new_with_personal_access_token(
    os.environ["PRODUCT_API_BASE_URL"],
    os.environ["PRODUCT_API_KEY"],
)

for workspace in client.workspaces().list().workspaces:
    print(workspace.id, workspace.name)
```

To find a workspace by name and create it if missing, use `client.ensure_workspace("my-first-workspace")`. To work with a known workspace ID, use `client.workspace(workspace_id)`.

The PAT identifies your account. Workspace requests use the server's Default Role unless you select a role for that workspace with `with_workspace_current_role_id` when constructing the client. Use an assigned role ID. The server validates the role and rejects invalid explicit selections.

## Compatibility and license

See the [Release notes](https://github.com/matrixorigin/moi-python-sdk/releases) or your MOI deployment documentation for compatibility.

The [legacy Catalog SDK](https://github.com/matrixorigin/moi-python-sdk/tree/legacy) targets MOI 4.0 and uses `moi-python-sdk`, `moi`, and `RawClient` / `SDKClient`. To migrate to MOI 5.x, switch to the Product SDK's package, import, API endpoint, and client methods, then verify each business operation.

This Product SDK is licensed under the [Apache License 2.0](LICENSE). Third-party dependencies retain their own licenses and copyright notices.

## Documentation

- [AI Studio SDK quickstart](https://docs.matrixorigin.cn/moi/en/5.0/developer/quickstart/ai-studio/sdk.html) and [API setup](https://docs.matrixorigin.cn/moi/en/5.0/developer/quickstart/ai-studio/http-api.html)
- [Tasks and API notes](#tasks-and-api-notes) for files, workflows, knowledge bases, and Agent A2A.

## Tasks and API notes

| Task | Entry point |
| --- | --- |
| Bind a workspace and select resources | `WorkspaceHandle` |
| Manage volumes and files | `VolumeHandle` / `FileHandle` |
| Deploy, run, and inspect workflows | `WorkflowHandle` / `WorkflowRunHandle` |
| Manage knowledge bases and semantic entries | `SemanticModelHandle` |
| Invoke agents and follow A2A tasks | `AgentHandle` / `send_text` |

- The SDK returns typed product results. `Error.details` retains structured diagnostics from the server.
- For Excel files with merged headers, enable column names and specify the first and last header rows and the first data row. Include the same `columnNameRowEnd` in the upload table configuration. Column mappings use the original file column numbers.

  ```python
  import os
  import moi_product_sdk as sdk

  client = sdk.new_with_personal_access_token(os.environ["PRODUCT_API_BASE_URL"], os.environ["PRODUCT_API_KEY"])
  result = client.connectors(os.environ["WORKSPACE_ID"]).preview_file(
      os.environ["CONNECTOR_ID"], os.environ["FILE_URI"],
      sdk.with_connector_preview_column_name(True),
      sdk.with_connector_preview_column_name_row(1),
      sdk.with_connector_preview_column_name_row_end(2),
      sdk.with_connector_preview_row_start(3),
  )
  print(result)
  ```
- Use `with_connector_preview_sheets_only(True)` to discover sheets before selecting and previewing one.
- Pass capability IDs to `current_principal_capabilities` to check specific permissions. The server reports unrecognized IDs separately.
- `SQLService.download_query_result` streams the saved CSV result for a statement ID. Close the response stream after reading. [Run SQL queries](https://docs.matrixorigin.cn/moi/en/5.0/developer/sdk/ai-studio/%E6%95%B0%E6%8D%AE%E5%A4%84%E7%90%86/%E6%89%A7%E8%A1%8CSQL%E6%9F%A5%E8%AF%A2.html)
- A2A `message/send` responds at admission and may return a task in `submitted` or `working`. The server rejects `configuration.blocking: true` with HTTP 400, JSON-RPC `-32602`, and `BLOCKING_UNSUPPORTED`.
- `AgentHandle.send_text` and `AgentService.a2a` follow pending tasks with `tasks/resubscribe` and poll `tasks/get` every 2 seconds if streaming is unavailable. Handle the returned terminal state or `input-required` or `auth-required` status. `with_a2a_wait_timeout` defaults to 10 minutes for the whole follow, independent of per-request `with_timeout`. After `ErrTimeout`, use `task_id` in `Error.details` to query the same task.
- Set `no_wait=True` on an explicit A2A request to return at admission. The setting controls client-side following. Keep the returned task ID. [Invoke agents and track tasks](https://docs.matrixorigin.cn/moi/en/5.0/developer/sdk/ai-studio/%E6%99%BA%E8%83%BD%E4%BD%93/%E8%B0%83%E7%94%A8%E6%99%BA%E8%83%BD%E4%BD%93%E5%B9%B6%E8%B7%9F%E8%B8%AA%E4%BB%BB%E5%8A%A1.html)
- `MemoryService` and `ConsumerMemoryHandle` refer to the legacy Consumer Memory/Profile API. Current MOI product deployments do not expose those endpoints.
- `client.runtime_gateway().for_workspace(workspace_id)` selects the Product workspace for `resolve_model`, `invoke_model`, `mcp`, and `authorize_executor`. `authorize_executor` checks access to the named working task and bound executor. Provider dispatch uses the native gateway.

## Search passages in a knowledge base

Pass existing knowledge-base IDs from the target workspace when starting a search. Use a fresh request ID for each distinct request. Follow-up evidence reads and citations use the artifact and source identifiers in the returned result.

```python
import moi_product_sdk as sdk

result = client.knowledge(workspace_id).search(sdk.KnowledgeSearchRequest(
    request_id=request_id,
    knowledge_base_ids=[knowledge_base_id],
    keywords=["retention policy"],
    max_hits=8,
))
```
