"""Additional boundary checks for a single public worker, without a remote provider."""
import asyncio
import hashlib
import importlib.util
import io
import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from main import PUBLIC_MODELS, app
from public_access import PublicBoundary
from duomind_insights.models import InsightsRequest
from duomind_insights.orchestrator import InsightsOrchestrator
from test_financial_insights import scoped_data, draft

@pytest.fixture
def boundary(monkeypatch):
    monkeypatch.setenv("DUOMIND_PROFILE","public")
    monkeypatch.setenv("DUOMIND_ALLOWED_ORIGINS","https://demo.example.org")
    return PublicBoundary(app,PUBLIC_MODELS)

def test_stalled_upload_releases_slot(boundary):
    async def test():
        boundary.timeout=.03
        gate=asyncio.Event()
        replies=[]
        async def send(msg):
            replies.append(msg)
        await boundary({"type":"http","path":"/api/research/ask","method":"POST",
                        "headers":[(b"content-type",b"application/json")],"query_string":b""},
                       gate.wait,send)
        assert replies[0]["status"]==504
        assert not boundary.active
    asyncio.run(test())

def test_duplicate_fields_and_unexpected_input(boundary):
    with TestClient(boundary) as client:
        for raw in ['{"question":"First","question":"Second"}', '{"question": "  "}', '{"question":"valid","bank":"unknown"}']:
            r=client.post("/api/research/ask",content=raw,headers={"content-type":"application/json"})
            assert r.status_code==422 and raw not in r.text
        assert client.get("/api/finance/history?start_year=2025&start_year=2020").status_code==422

def test_rate_window_and_untrusted_headers(boundary):
    boundary.limits=(1,1)
    with TestClient(boundary) as client:
        assert client.get("/api/health").status_code==200
        assert client.get("/api/health",headers={"x-forwarded-for":"192.0.2.1"}).status_code==429
        with patch("public_access.time.monotonic",return_value=10**12):
            assert boundary.admit("testclient",False)

def test_public_synthesis_has_no_cross_session_cache(boundary,monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY","unit-test")
    async def test():
        engine=InsightsOrchestrator()
        engine.collection.collect=AsyncMock(side_effect=lambda _:scoped_data())
        engine.provider.generate=AsyncMock(return_value=draft())
        scope=InsightsRequest(view="snapshot",banks=["JPM","BAC"],metrics=["net_income"])
        for _ in range(2):
            result=await engine.run(scope)
            assert result.status=="validated" and not result.cached
        assert engine.provider.generate.await_count==2
        assert not engine.cache
    asyncio.run(test())

def test_download_requires_https_and_valid_hash(tmp_path,monkeypatch):
    spec=importlib.util.spec_from_file_location("corpus",Path(__file__).resolve().parents[2]/"scripts/corpus.py")
    tool=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    content=b"controlled local fixture"
    name="backend/.cache/sample"
    digest=hashlib.sha256(content).hexdigest()
    meta={"sha256":digest,"bytes":len(content)}
    (tmp_path/"corpus").mkdir()
    (tmp_path/"corpus/manifest.json").write_text(json.dumps({name:meta}))
    monkeypatch.setattr(tool,"ROOT",tmp_path)
    def response(data):
        body=io.BytesIO(data)
        body.geturl=lambda:"https://data.example.org/"+digest
        return body
    with patch.object(tool.urllib.request,"urlopen") as request:
        with pytest.raises(ValueError):
            tool.verify("http://data.example.org")
        request.assert_not_called()
        request.return_value=response(b"!"*len(content))
        with pytest.raises(ValueError):
            tool.verify("https://data.example.org")
        assert not (tmp_path/name).exists()
        request.return_value=response(content)
        tool.verify("https://data.example.org",tmp_path/"pack")
        assert (tmp_path/"pack"/digest).read_bytes()==content
        (tmp_path/name).write_bytes(b"different")
        with pytest.raises(ValueError):
            tool.verify("https://data.example.org")
        assert (tmp_path/name).read_bytes()==b"different"


def test_public_template_uses_python_without_provider(boundary, monkeypatch):
    root = Path(__file__).resolve().parents[2]
    for name in (".env.example", "Dockerfile"):
        assert "DUOMIND_FINANCIAL_WRITING=python" in (root / name).read_text(encoding="utf8")
    monkeypatch.setenv("DUOMIND_FINANCIAL_WRITING", "python")
    monkeypatch.setenv("GROQ_API_KEY", "unit-test")
    monkeypatch.setenv("DUOMIND_OLLAMA_WRITING", "1")
    engine = InsightsOrchestrator()
    engine.collection.collect = AsyncMock(side_effect=lambda _: scoped_data())
    engine.provider.generate = AsyncMock(side_effect=AssertionError("remote provider called"))
    scope = InsightsRequest(view="snapshot", banks=["JPM", "BAC"], metrics=["net_income"])
    result = asyncio.run(engine.run(scope))
    engine.provider.generate.assert_not_awaited()
    assert result.origin == "deterministic" and result.reason == "deterministic_requested"
    assert not result.writing_provider
