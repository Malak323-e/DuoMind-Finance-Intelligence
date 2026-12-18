"""Local read-only MCP tools. The API remains the owner of SEC and finance logic."""
import os
from typing import Annotated, Literal

import httpx
from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field

server = FastMCP("DuoMind Finance")
Bank = Literal["JPM", "BAC", "WFC", "C", "GS", "MS"]
Year = Annotated[int, Field(ge=2020, le=2025)]
Quarter = Annotated[int, Field(ge=1, le=3)]
Topic = Literal["credit risk", "market risk", "liquidity risk"]
Metric = Literal["total assets", "net income", "deposits"]


class Reading(BaseModel):
    status: str
    answer: str
    evidence: list[dict]
    verification: dict


async def call(path: str, payload: dict) -> dict:
    port = int(os.getenv("DUOMIND_LOCAL_API_PORT", "8000"))
    if not 1 <= port <= 65535:
        raise ValueError("Invalid local API port.")
    async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=50) as client:
        try:
            response = await client.post(path, json=payload)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise ValueError("Local DuoMind API unavailable or request rejected.") from exc
        return response.json()


@server.tool()
async def financial_metric(bank: Bank, year: Year, metric: Metric, quarter: Quarter | None = None) -> Reading:
    """Read a reported metric and its provenance, for FY or Q1-Q3."""
    period = f"Q{quarter} {year}" if quarter else str(year)
    data = await call("/api/analyst/ask", {"question": f"{metric} {bank} {period}", "bank": bank,
                                         "year": year, "include_research": False})
    return Reading(status=data["status"], answer=data.get("narrative", ""), evidence=data["evidence"],
                   verification=data["verification"])


@server.tool()
async def search_sec(bank: Bank, year: Year, topic: Topic, quarter: Quarter | None = None) -> Reading:
    """Retrieve scoped SEC passages without an LLM. A passage is not a verified claim."""
    payload = {"bank": bank, "year": year, "question": topic}
    if quarter:
        data = await call("/api/research/quarterly/search", {**payload, "quarter": quarter, "risk_category": topic.split()[0]})
    else:
        data = await call("/api/research/ask", payload)
    return Reading(status=data["status"], answer=data.get("answer", data.get("warning", "")), evidence=data["sources"],
                   verification=data.get("verification", {"passed": None}))


if __name__ == "__main__":
    server.run(transport="stdio")
