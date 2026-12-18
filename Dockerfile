FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DUOMIND_PROFILE=public DUOMIND_CORPUS_MODE=frozen DUOMIND_FINANCIAL_WRITING=python
WORKDIR /app
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt && useradd -m -u 10001 duomind
COPY --chown=10001:10001 backend/*.py backend/
COPY --chown=10001:10001 backend/duomind_analyst/*.py backend/duomind_analyst/
COPY --chown=10001:10001 backend/duomind_insights/*.py backend/duomind_insights/
COPY --chown=10001:10001 backend/duomind_research/*.py backend/duomind_research/
COPY --chown=10001:10001 backend/data/*.csv backend/data/*.json backend/data/
RUN mkdir -p backend/.cache && chown 10001:10001 backend/.cache backend/data
COPY corpus/manifest.json corpus/manifest.json
COPY scripts/corpus.py scripts/corpus.py
USER 10001
EXPOSE 7860
CMD ["sh","-ec","python scripts/corpus.py --fetch && cd backend && exec python -m uvicorn main:app --host 0.0.0.0 --port \"${PORT:-7860}\" --workers 1 --no-proxy-headers --timeout-keep-alive 5 --limit-concurrency 32 --timeout-graceful-shutdown 100"]
