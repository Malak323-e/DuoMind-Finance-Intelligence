"""Single-worker public API boundary. No client-controlled proxy or session identity."""
import asyncio
import json
import os
import re
import time
from collections import deque
from urllib.parse import urlsplit

from starlette.datastructures import Headers, QueryParams
from starlette.responses import JSONResponse

GET = {
    "health": "", "analyst/status": "", "research/index/status": "", "research/corpus": "",
    "finance/compare-banks": "bank_a bank_b year", "finance/advanced": "bank_a bank_b year",
    "finance/regulatory": "bank_a bank_b year", "finance/history": "bank_a bank_b metric start_year end_year",
    "finance/quarterly": "bank_a bank_b year quarter", "finance/quarterly/availability": "bank year",
    "finance/quarterly/history": "bank_a bank_b metric start_year end_year",
    "finance/quarterly/published-ratios": "bank year quarter",
    "finance/quality/reconciliation": "bank year", "finance/ratio-coverage": "bank year metric",
    "indicators/nim-cet1": "bank year metric",
}

def public():
    mode = os.getenv("DUOMIND_PROFILE", "local")
    if mode not in {"local", "public"}:
        raise ValueError("Invalid DUOMIND_PROFILE")
    return mode == "public"

def origins():
    defaults = "" if public() else "http://localhost:3000,http://127.0.0.1:3000"
    configured = os.getenv("DUOMIND_ALLOWED_ORIGINS", defaults)
    if not public() and os.getenv("DUOMIND_FRONTEND_ORIGIN"):
        configured += "," + os.environ["DUOMIND_FRONTEND_ORIGIN"]
    result = []
    for item in configured.split(","):
        value = item.strip()
        if not value:
            continue
        url = urlsplit(value)
        local = url.hostname in {"localhost", "127.0.0.1"}
        if not (re.fullmatch(r"https?://[a-z0-9.-]+(?::[1-9]\d{0,4})?", value)
                and (url.scheme == "https" or (local and not public()))
                and (url.port is None or 1 <= url.port <= 65535)):
            raise ValueError("Use explicit HTTPS origins or local HTTP in local mode")
        result.append(value)
    return result

def setting(name, default, maximum):
    n = int(os.getenv("DUOMIND_"+name, str(default)))
    if not 1 <= n <= maximum:
        raise ValueError("Invalid DUOMIND_"+name)
    return n

def unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return fields


def valid_query(path, raw):
    if len(raw)>512:
        return False
    pairs = QueryParams(raw).multi_items()
    if len(pairs)!=len(dict(pairs)):
        return False
    for key,val in pairs:
        if key not in GET.get(path, "").split():
            return False
        if key.startswith("bank"):
            if val.upper() not in {"JPM","BAC","WFC","C","GS","MS"}:
                return False
        elif key.endswith("year"):
            if not re.fullmatch("202[0-5]", val):
                return False
        elif key=="quarter":
            if val not in {"1","2","3","4"}:
                return False
        elif not re.fullmatch("[a-zA-Z0-9_]{1,64}",val):
            return False
    return True

class PublicBoundary:
    """Rate and concurrency bounds are local to one worker, including late completions."""
    def __init__(self, app, models):
        self.app = app
        self.models = models
        self.allowed = origins()
        self.active = set()
        self.limits = (setting("REQUESTS_PER_MINUTE",120,1200),setting("COSTLY_PER_MINUTE",20,300))
        self.windows = ({},{})
        self.maximum = setting("CONCURRENCY",4,16)
        self.timeout = setting("TIMEOUT_SECONDS",90,180)

    def admit(self,client,costly):
        now = time.monotonic()
        for i in range(1+int(costly)):
            bucket = self.windows[i]
            if len(bucket)>=2048 and client not in bucket:
                for k in list(bucket):
                    if not bucket[k] or bucket[k][-1]<=now-60:
                        del bucket[k]
                if len(bucket)>=2048:
                    return False
            hits = bucket.setdefault(client,deque())
            while hits and hits[0]<=now-60:
                hits.popleft()
            if len(hits)>=self.limits[i]:
                return False
            hits.append(now)
        return True

    def finished(self,task):
        self.active.discard(task)
        if not task.cancelled():
            task.exception()

    async def __call__(self,scope,receive,send):
        if scope["type"]!="http":
            return await self.app(scope,receive,send)
        async def reject(code):
            headers = {"Cache-Control":"no-store"}
            if code==429:
                headers["Retry-After"]="60"
            await JSONResponse({"detail":"Request rejected","status":code},status_code=code,headers=headers)(scope,receive,send)
        origin = Headers(scope=scope).get("origin")
        if origin and origin not in self.allowed:
            return await reject(403)
        path = scope["path"].removeprefix("/api/")
        method = scope["method"]
        if not scope["path"].startswith("/api/") or not (
            method=="GET" and path in GET or method=="POST" and path in self.models):
            return await reject(404)
        if not valid_query(path,scope["query_string"]):
            return await reject(422)
        costly = method=="POST"
        if not self.admit((scope.get("client") or ("unknown",))[0],costly):
            return await reject(429)
        if path!="health" and len(self.active)>=self.maximum:
            return await reject(429)
        messages=[]
        body_received = not costly
        async def dispatch():
            nonlocal body_received
            if costly:
                if Headers(scope=scope).get("content-type","").split(";")[0].strip().lower()!="application/json":
                    return 415
                raw=bytearray()
                while True:
                    msg=await receive()
                    if msg["type"]=="http.disconnect":
                        return 400
                    raw.extend(msg.get("body",b""))
                    if len(raw)>32768:
                        return 413
                    if not msg.get("more_body"):
                        break
                body_received = True
                try:
                    json.loads(raw.decode("utf-8"), object_pairs_hook=unique_fields)
                    payload = self.models[path].model_validate_json(bytes(raw),strict=True,extra="forbid")
                    question = getattr(payload, "question", None)
                    bank = getattr(payload, "bank", None)
                    if question is not None and (len(question.strip()) < 3 or "\x00" in question):
                        return 422
                    if bank and bank.upper() not in {"JPM","BAC","WFC","C","GS","MS"}:
                        return 422
                except (ValueError, RecursionError):
                    return 422
                async def replay():
                    return {"type":"http.request","body":bytes(raw),"more_body":False}
            else:
                replay=receive
            async def collect(message):
                messages.append(message)
            await self.app(scope,replay,collect)
            return 0

        job=asyncio.create_task(dispatch())
        self.active.add(job)
        job.add_done_callback(self.finished)
        done,_=await asyncio.wait({job},timeout=self.timeout)
        # Don't release a slot for a synchronous model call still running after the HTTP deadline.
        if not done:
            # Receiving bytes is cancellable, unlike a model already running in a worker.
            if not body_received:
                job.cancel()
                await asyncio.gather(job, return_exceptions=True)
            return await reject(504)
        if job.cancelled() or job.exception():
            return await reject(500)
        if job.result():
            return await reject(job.result())
        for msg in messages:
            if msg["type"]=="http.response.start":
                msg["headers"]=[(k,v) for k,v in msg["headers"] if k.lower()!=b"cache-control"]
                msg["headers"].extend([(b"cache-control",b"no-store"),(b"x-content-type-options",b"nosniff")])
            await send(msg)
