"""Public origin of financial text. Documentary evidence retains its own verification."""
from datetime import datetime, timezone


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def provenance(origin, status, reason=None, cached=False, generated_at=None, refresh_reason=None, writer=None):
    selected = origin == "groq" and status == "validated"
    mode = "llm_selection" if selected else "none" if origin == "none" else "deterministic"
    delivery = "cache" if cached else "model_call" if selected else "local"
    if selected:
        fr, en = "Sélection des faits par Groq · Texte financier rédigé par Python", "Facts selected by Groq · Financial text rendered by Python"
    elif mode == "none":
        fr, en = "Aucune analyse financière produite", "No financial analysis produced"
    else:
        fr, en = "Analyse déterministe · Rédaction Python", "Deterministic analysis · Python rendering"
    if writer:
        mode = "llm_writing"
        fr = f"Rédaction financière contrôlée · {writer} · Chiffres et compléments Python"
        en = f"Verified financial writing · {writer} · Figures and supporting context from Python"
        if selected:
            fr = "Sélection des faits par Groq · " + fr
            en = "Facts selected by Groq · " + en
        delivery = "cache" if cached else "model_call"
    authorship = {"fr": fr, "en": en}
    if cached:
        fr += " · Cache"
        en += " · Cached result"
    elif selected or writer:
        fr += " · Nouvel appel au modèle"
        en += " · New model call"
    fallback = reason if mode == "deterministic" and reason != "deterministic_requested" else None
    if fallback:
        refused = fallback in {"validation_failed", "coverage_failed"}
        fr += (" · Repli après rejet" if refused else " · Repli après indisponibilité de Groq" if fallback.startswith("groq_") else " · Repli local")
        en += (" · Fallback after rejection" if refused else " · Groq unavailable; local fallback" if fallback.startswith("groq_") else " · Local fallback")
    if writer == "Ollama" and reason and reason not in {"deterministic_requested", "ollama_requested"}:
        fallback = reason
        fr += " · Relais local après indisponibilité ou rejet de Groq"
        en += " · Local writer after Groq unavailability or rejection"
    if refresh_reason:
        fr += " · Actualisation indisponible"
        en += " · Refresh unavailable"
    return {"mode": mode, "writer": writer or ("python" if mode != "none" else None), "delivery": delivery,
            "generated_at": generated_at, "fallback_reason": fallback, "refresh_reason": refresh_reason,
            "authorship": authorship, "label": {"fr": fr, "en": en}}

