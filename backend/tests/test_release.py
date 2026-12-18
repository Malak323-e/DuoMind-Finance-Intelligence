"""54.22. Network-independent checks of the public perimeter and snapshot."""
import asyncio
import os
import socket
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.middleware.cors import CORSMiddleware

from main import PUBLIC_MODELS, app
from public_access import PublicBoundary, origins
from duomind_analyst.sources import CompanyFactsLoader, Unavailable
from duomind_research.provenance import verified_url

ROOT=Path(__file__).resolve().parents[1]
ORIGIN="https://demo.example.org"

def guarded():
    wrapped=PublicBoundary(app,PUBLIC_MODELS)
    return CORSMiddleware(wrapped,allow_origins=origins(),allow_methods=["GET","POST"])

@pytest.fixture
def public_env(monkeypatch):
    monkeypatch.setenv("DUOMIND_PROFILE","public")
    monkeypatch.setenv("DUOMIND_ALLOWED_ORIGINS",ORIGIN)
    monkeypatch.delenv("SEC_USER_AGENT",raising=False)

def test_origins(public_env,monkeypatch):
    for invalid in ["*","http://external.example.org","https://example.org/path","http://localhost:3000"]:
        monkeypatch.setenv("DUOMIND_ALLOWED_ORIGINS",invalid)
        with pytest.raises(ValueError):
            origins()

def test_surface(public_env):
    with TestClient(guarded()) as c:
        headers={"origin":ORIGIN,"access-control-request-method":"POST"}
        r=c.options("/api/assistant/ask",headers=headers)
        assert r.headers["access-control-allow-origin"]==ORIGIN
        assert c.get("/api/health",headers={"origin":"https://else.example.org"}).status_code==403
        assert c.get("/api/health").headers["cache-control"]=="no-store"
        for path in ["/docs","/openapi.json","/redoc","/api/sec/company/JPM","/api/analyst/catalog","/api/mcp","/api/tags"]:
            assert c.get(path).status_code==404
        assert c.get("/api/finance/history?year=2025&year=2024").status_code==422
        for body in [{"question":"hello","unknown":123},{"question":"hello","year":"2025"},
                     {"question":"hello","context":{"question":"hello","banks":["invalid"]}}]:
            assert c.post("/api/assistant/ask",json=body).status_code==422
        assert c.post("/api/research/ask",content="text").status_code==415
        assert c.post("/api/research/ask",json={"question":"A"*35000}).status_code==413
        assert c.post("/api/research/ask",json={"question":"What about credit risk?","bank":"BAC","year":2025}).status_code==200

def test_expensive_limit(public_env,monkeypatch):
    monkeypatch.setenv("DUOMIND_COSTLY_PER_MINUTE","1")
    with TestClient(guarded()) as c:
        body={"question":"Analyse cette banque"}
        assert c.post("/api/assistant/ask",json=body).status_code==200
        r=c.post("/api/assistant/ask",json=body)
        assert r.status_code==429 and r.headers["Retry-After"]=="60"
        assert c.get("/api/health").status_code==200

def test_concurrency_and_timeout(public_env,monkeypatch):
    monkeypatch.setenv("DUOMIND_CONCURRENCY","1")
    async def scenario():
        site=FastAPI()
        gate=asyncio.Event()
        @site.get("/api/research/corpus")
        async def wait():
            await gate.wait()
            return {}
        wrapper=PublicBoundary(site,{})
        wrapper.timeout=.05
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=wrapper),base_url="http://test") as c:
            get=lambda: c.get("/api/research/corpus")
            first=asyncio.create_task(get())
            await asyncio.sleep(.01)
            assert (await get()).status_code==429
            assert (await first).status_code==504
            assert (await get()).status_code==429
            gate.set()
            await asyncio.sleep(.02)
            assert (await get()).status_code==200
    asyncio.run(scenario())

def test_session_context_is_explicit(public_env):
    with TestClient(guarded()) as a,TestClient(guarded()) as b:
        before=a.post("/api/assistant/ask",json={"question":"Résultat net de BAC en 2021"}).json()
        q={"question":"Et en 2025 ?"}
        assert b.post("/api/assistant/ask",json=q).json()["status"]=="clarification_needed"
        after=a.post("/api/assistant/ask",json={**q,"context":before["conversation_context"]})
        assert after.json()["plan"]["banks"]==["BAC"]

def test_frozen_no_network(public_env,tmp_path):
    with TestClient(guarded()) as c, patch.object(socket.socket,"connect",side_effect=AssertionError("network")):
        for route in ["compare-banks","quarterly","advanced","history","quarterly/history"]:
            params=dict(bank_a="JPM",bank_b="BAC")
            if "history" not in route:params["year"]=2025
            if route=="quarterly":params["quarter"]=2
            assert c.get("/api/finance/"+route,params=params).status_code==200
        assert CompanyFactsLoader(ROOT,{"BAC":70858},ttl=0)("BAC")["facts"]
        with pytest.raises(Unavailable):
            CompanyFactsLoader(tmp_path,{"BAC":70858})("BAC")
        assert c.get("/api/health").json()["corpus"]["last_companyfacts_filed"]["BAC"]

def test_exhibit_binding():
    args=ROOT,"WFC",2025,"0000072971-26-000133","WFC_2025_exhibit13.html"
    digest="0d63831ad3871cbda16ec930404c4fdf7d2756e496ae9cc7010d8ebd3d4ce5b8"
    assert verified_url(*args,digest).endswith("/000007297126000133/wfc-20251231.htm")
    assert verified_url(*args,"0"*64) is None
    assert verified_url(ROOT,"WFC",2025,"wrong",args[-1],digest) is None
    with TestClient(app) as c:
        result=c.post("/api/research/ask",json={"bank":"WFC","year":2025,"question":"Liquidity risk for Wells Fargo in 2025"}).json()
        assert result["sources"] and all(x["official_url"]==verified_url(*args,digest) for x in result["sources"])
