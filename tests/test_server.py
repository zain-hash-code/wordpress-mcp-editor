import json

from mcp import Client

from wpmcp.server import build_server


async def test_tools_over_a_real_mcp_session(editor, wp):
    async with Client(build_server(editor)) as client:
        tools = {t.name for t in (await client.list_tools()).tools}
        assert {"get_page", "update_text", "replace_image", "create_translation", "restore_snapshot"} <= tools
        page = json.loads((await client.call_tool("get_page", {"page_id": wp.home_id})).content[0].text)
        assert page["title"] == "Home"
        bad = await client.call_tool("update_text", {"page_id": wp.home_id, "ref": "nope.title", "current_text": "a", "new_text": "b"})
        assert bad.is_error and "Call get_page" in bad.content[0].text  # the model gets a reason it can act on
