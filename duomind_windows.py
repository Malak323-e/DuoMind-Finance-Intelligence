"""Installation et lancement depuis la racine du projet Windows."""
from pathlib import Path
import os, subprocess as sp, sys, time, shutil, socket, urllib.request, webbrowser
from scripts.corpus import verify
ROOT=Path(__file__).resolve().parent
B,F=ROOT/"backend",ROOT/"frontend"
PY=B/".venv/Scripts/python.exe"
NODE=shutil.which("node.exe")
NPM=shutil.which("npm.cmd")

def run(*cmd, cwd=B):
    sp.run(cmd,cwd=cwd,check=True)

def install():
    if sys.version_info[:2]!=(3,12) or not NODE or not NPM:
        raise RuntimeError("Python 3.12 et Node.js 22 avec npm sont requis")
    run(NODE,"-e","if (+process.versions.node.split('.')[0]<22)process.exit(1)")
    verify(os.getenv("DUOMIND_CORPUS_BASE",""))
    if not PY.exists():
        run(sys.executable,"-m","venv",".venv")
    run(PY,"-m","pip","install","--disable-pip-version-check","-r","requirements.txt")
    run(PY,"-m","pip","check")
    run(NPM,"ci","--no-audit","--no-fund",cwd=F)
    run(NPM,"run","build",cwd=F)
    print("Ollama facultatif pour la recherche agentique : ollama pull llama3.2:3b")

def ready(url):
    try:
        with urllib.request.urlopen(url,timeout=2) as r:
            return r.status==200
    except OSError:
        return False

def start():
    if not PY.exists() or not NODE or not (F/".next/BUILD_ID").exists():
        raise RuntimeError("Lancer INSTALL.bat")
    verify()
    for port in (8000,3000):
        with socket.socket() as s:
            s.bind(("127.0.0.1",port))
    if not ready("http://127.0.0.1:11434/api/tags"):
        print("Ollama indisponible. Recherche documentaire disponible, repli signale en mode agentique.")
    children=[]
    try:
        for cwd,args in [(B,[PY,"-m","uvicorn","main:app","--host","127.0.0.1","--port","8000","--no-proxy-headers"]),
                         (F,[NODE,"node_modules/next/dist/bin/next","start","-H","127.0.0.1","-p","3000"])]:
            children.append(sp.Popen(args,cwd=cwd,creationflags=sp.CREATE_NEW_PROCESS_GROUP))
        for _ in range(120):
            if any(p.poll() is not None for p in children):
                raise RuntimeError("Service arrete au demarrage")
            if ready("http://127.0.0.1:8000/api/health") and ready("http://127.0.0.1:3000"):
                break
            time.sleep(.5)
        else:
            raise RuntimeError("Delai de demarrage depasse")
        print("DuoMind pret. http://localhost:3000 - Ctrl+C pour arreter.",flush=True)
        if not os.getenv("DUOMIND_UNATTENDED"):
            webbrowser.open("http://localhost:3000")
        while all(p.poll() is None for p in children):
            if os.getenv("DUOMIND_UNATTENDED") and (ROOT/".validation-temp/stop").exists():
                return
            time.sleep(1)
        raise RuntimeError("Un service est indisponible")
    finally:
        import signal
        for p in children:
            if p.poll() is None:
                try:
                    p.send_signal(signal.CTRL_BREAK_EVENT)
                    p.wait(6)
                except (OSError,sp.TimeoutExpired):
                    p.terminate()
                    p.wait(8)

if __name__=="__main__":
    os.environ.setdefault("NEXT_TELEMETRY_DISABLED","1")
    try:
        {"install":install,"start":start}[sys.argv[1]]()
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        print("DuoMind :",exc,file=sys.stderr)
        sys.exit(1)
