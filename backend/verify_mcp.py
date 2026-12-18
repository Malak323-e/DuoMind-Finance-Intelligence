"""End-to-end SDK client: launch the stdio server, discover and call its tools."""
import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def verify():
    params = StdioServerParameters(command=sys.executable, args=[str(Path(__file__).with_name("duomind_mcp.py"))],
                                   env={"DUOMIND_LOCAL_API_PORT": os.getenv("DUOMIND_LOCAL_API_PORT", "8000")})
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        tools = (await client.list_tools()).tools
        assert {t.name for t in tools} == {"financial_metric", "search_sec"}
        assert all(t.inputSchema and t.outputSchema for t in tools)
        args = {"bank": "BAC", "year": 2025, "topic": "credit risk"}
        invalid = await client.call_tool("search_sec", {**args, "quarter": 5})
        assert invalid.isError
        for name, arguments in [("search_sec", {**args, "quarter": 2}),
                                ("financial_metric", {"bank": "JPM", "year": 2025, "metric": "total assets"})]:
            result = await client.call_tool(name, arguments)
            assert not result.isError, result.content
            data = result.structuredContent
            assert data["evidence"]
            if name == "search_sec":
                assert all((s["bank"], s["year"], s["quarter"]) == ("BAC", 2025, 2) for s in data["evidence"])
            else:
                assert all(s["ticker"] == "JPM" and "2025" in s["period"] for s in data["evidence"])
            print(json.dumps({"tool": name, "status": data["status"], "evidence_count": len(data["evidence"])}))
        print("Discovery, schemas, invalid argument and both scoped reads passed.")


if __name__ == "__main__":
    asyncio.run(verify())
