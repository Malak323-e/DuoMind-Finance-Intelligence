"""Short ARM-only CPU check against the two loopback services. No campaign inputs."""
import json
import platform
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

MODEL = 'llama3.2:3b'
LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def call(port, route, data=None):
    payload = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(f'http://127.0.0.1:{port}{route}', payload,
                                 {'Content-Type': 'application/json'})
    start = time.perf_counter()
    with LOCAL.open(req, timeout=120) as response:
        result = json.load(response)
    return result, round(time.perf_counter() - start, 3)


def rate(stats):
    ns = stats['eval_duration']
    return round(stats['eval_count'] * 1e9 / ns, 2) if ns > 0 else None


def main():
    if platform.system() != 'Linux' or platform.machine() not in ('aarch64', 'arm64'):
        raise SystemExit('Requires Linux ARM64. No inference attempted.')
    if call(11434, '/api/ps')[0]['models']:
        raise SystemExit('A model is already loaded. Wait for idle expiry before measuring.')
    models = call(11434, '/api/tags')[0]['models']
    chosen = next((m for m in models if m['name'] == MODEL), None)
    if not chosen:
        raise SystemExit('Missing llama3.2:3b')
    directory = Path('measurements')
    directory.mkdir(exist_ok=True)
    path = directory / (datetime.now(timezone.utc).strftime('arm-%Y%m%dT%H%M%SZ') + '.jsonl')
    with path.open('x', encoding='utf8') as log:
        def record(**fields):
            print(json.dumps(fields), file=log, flush=True)
            print(fields)
        record(machine=platform.machine(), model=MODEL, digest=chosen['digest'],
               ollama=call(11434, '/api/version')[0]['version'])
        try:
            for state in ('first_load', 'warm_1', 'warm_2'):
                answer, seconds = call(11434, '/api/generate', {
                    'model': MODEL, 'stream': False, 'keep_alive': '5m',
                    'prompt': 'Explain in two sentences why liquidity buffers are held by a bank.',
                    'options': {'temperature': 0, 'num_predict': 96, 'num_gpu': 0}})
                runtime = call(11434, '/api/ps')[0]['models']
                if not answer.get('done') or not answer.get('response') or len(runtime) != 1 or runtime[0].get('size_vram') != 0:
                    raise RuntimeError('CPU-only inference could not be verified')
                record(test=state, elapsed_s=seconds, vram_bytes=0, tokens_s=rate(answer),
                       **{k:answer.get(k) for k in ('load_duration','prompt_eval_duration',
                                                    'eval_duration','eval_count','done_reason')})
            response, seconds = call(8000, '/api/research/agents/ask', {
                'bank': 'JPM', 'year': 2025,
                'question': 'What liquidity risks does JPMorgan Chase describe in its 2025 annual report?'})
            status = response.get('status')
            used = call(11434, '/api/ps')[0]['models']
            verified_cpu = any(m.get('name') == MODEL and m.get('size_vram') == 0 for m in used)
            trace = response.get('agent_trace', [])
            success = status == 'generated_grounded_checks_passed' and bool(response.get('sources')) and verified_cpu
            record(test='application_warm', elapsed_s=seconds, status=status, success=success,
                   cpu_verified=verified_cpu, sources=len(response.get('sources') or []),
                   steps=[{k:s.get(k) for k in ('agent','status','attempt')} for s in trace if isinstance(s,dict)])
            if not success:
                raise SystemExit('Agentic generation not confirmed. Inspect the trace and fallback.')
        except Exception as exc:
            record(error=type(exc).__name__, success=False)
            raise


if __name__ == '__main__':
    main()
