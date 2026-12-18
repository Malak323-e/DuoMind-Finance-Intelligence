"""Stage 54.19. Preserve the v2 provenance rules and validate the exact fallback variant."""
from documentary_reference import HEADERS, check_documentary as check_v2
from verify_documentary_pilot import PRECHECK_MESSAGES, fallback_display_exact


def check_documentary(result, bank, year, topic, registry, *, question):
    if result["status"] != "extractive_fallback":
        return check_v2(result, bank, year, topic, registry)

    reason = result["verification"].get("reason")
    row = {**result, "question": question, "fallback": True}
    valid = (result["verification"].get("passed") is False
             and not result["claims"] and fallback_display_exact(row))
    # No original text is rewritten. Only after exact reconstruction of the entire
    # response do we adapt the header for the historical parser. Keep every quote byte.
    parsed = result
    if valid and reason in PRECHECK_MESSAGES:
        _, separator, body = result["answer"].partition("\n\n")
        parsed = dict(result, answer=HEADERS["extractive_fallback"] + separator + body)
    checks = check_v2(parsed, bank, year, topic, registry)
    checks["fallback_format_verified"] = valid
    if not valid:
        checks.update(displayed_quotes_authentic=False, displayed_quotes_valid=0, documentary_pass=False)
    return checks
