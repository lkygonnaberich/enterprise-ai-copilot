"""角色专用 MCP 服务。应用使用 SDK 的内存双向流，命令行提供相同能力的 stdio 入口。"""

from datetime import timedelta
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from mcp.server.fastmcp import FastMCP

from ..schemas.collaboration import Check, Reviewer, Tool
from ..schemas.contracts import Model
from ..skills.checks import CHECKS, RIGHTS


def make_server(role: Reviewer) -> "FastMCP":
    from mcp.server.fastmcp import FastMCP
    from mcp.types import ToolAnnotations

    server = FastMCP("copilot-" + role, log_level="ERROR")
    for name in RIGHTS[role]:
        server.add_tool(
            CHECKS[name],
            name=name,
            annotations=ToolAnnotations(
                readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
            ),
        )
    return server


def connection(role: Reviewer):
    from mcp.shared.memory import create_connected_server_and_client_session

    return create_connected_server_and_client_session(
        make_server(role), read_timeout_seconds=timedelta(seconds=6)
    )


async def check_directory(client, role: Reviewer):
    listing = await client.list_tools()
    if (
        listing.nextCursor
        or len(listing.tools) != len(RIGHTS[role])
        or {t.name for t in listing.tools if t.annotations and t.annotations.readOnlyHint is True}
        != set(RIGHTS[role])
    ):
        raise ValueError("MCP 目录与角色不符")


async def invoke(client, role: Reviewer, name: Tool, value: Model) -> Check:
    if name not in RIGHTS[role]:
        raise ValueError("越权工具")
    res = await client.call_tool(name, arguments={"data": value.model_dump(mode="json")})
    if res.isError or not res.structuredContent:
        raise ValueError("工具未返回结构化结果")
    check = Check.model_validate(res.structuredContent)
    # 工具输出仍须与确定性的本地函数一致，防止文本或伪造的通过结论成为写入依据。
    if check != CHECKS[name](value):
        raise ValueError("工具输出与原始规则不符")
    return check


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="本机只读复核 MCP，不开放网络端口。")
    parser.add_argument("role", choices=tuple(RIGHTS))
    make_server(parser.parse_args().role).run(transport="stdio")
