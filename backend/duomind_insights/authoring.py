"""Bounded financial writing. Models supply wording; typed operands resolve only after a full-clause check."""
import asyncio
from decimal import Decimal
import json
import os
import re

import groq
import httpx

from .analysis import CATALOG_EN, SUBJECT_FR, _display
from .models import NarrativeParagraph

# The verifier parses the whole proposition. An extra number, adjective, cause, reversed role,
# polarity change or unbound operand makes the entire sentence ineligible for publication.
GRAMMAR = {
    "fr": {
        "level": r"(?:chez @B, @M (?:atteint|représente|ressort à|s’établit à) @V|@M (?:atteint|représente|ressort à|s’établit à) @V chez @B)",
        "gap": r"(?:@B (?:devance|dépasse) @L de @V (?:sur|pour) @M|(?:pour|sur) @M, @B (?:devance|dépasse) @L de @V|(?:pour|sur) @M, l’écart (?:atteint|est de) @V en faveur de @B (?:face à|par rapport à) @L)",
        "equal": r"(?:@B et @L (?:affichent|présentent) le même niveau (?:sur|pour) @M|(?:pour|sur) @M, @B et @L sont au même niveau)",
        "up": r"(?:chez @B, @M (?:augmente|s’accroît|est en hausse) de @V|@M (?:augmente|s’accroît|est en hausse) de @V chez @B)",
        "down": r"(?:chez @B, @M (?:diminue|recule|est en baisse) de @V|@M (?:diminue|recule|est en baisse) de @V chez @B)",
        "flat": r"(?:chez @B, @M (?:reste stable|est inchangé)|@M reste stable chez @B)",
    },
    "en": {
        "level": r"(?:at @B, @M (?:stood at|was|reached|totalled) @V|@M (?:stood at|was|reached|totalled) @V at @B)",
        "gap": r"(?:@M was @V higher at @B than at @L|@B (?:exceeded|outpaced) @L by @V (?:on|for) @M|for @M, @B (?:exceeded|outpaced) @L by @V)",
        "equal": r"(?:@B and @L (?:reported|recorded) the same level for @M|for @M, @B and @L were level)",
        "up": r"(?:at @B, @M (?:rose|increased|grew) by @V|@M (?:rose|increased|grew) by @V at @B)",
        "down": r"(?:at @B, @M (?:fell|decreased|declined) by @V|@M (?:fell|decreased|declined) by @V at @B)",
        "flat": r"(?:at @B, @M (?:held steady|was unchanged)|@M held steady at @B)",
    },
}
PERIOD = {"fr": {"one": "en @P", "two": "entre @P et @T"},
          "en": {"one": "in @P", "two": "from @P to @T"}}


def operands(item, english):
    a, *rest = item.records
    b = rest[0] if rest else None
    amount = Decimal(item.amount)
    role = ("level" if item.kind == "level" else ("gap" if amount else "equal") if item.kind == "gap"
            else "up" if amount > 0 else "down" if amount < 0 else "flat")
    def period(value):
        return value[2:] if value.startswith("FY") else value if english else value.replace("Q", "T", 1)
    values = {"@P": period(a.period), "@M": CATALOG_EN[item.metric] if english else SUBJECT_FR[item.metric],
              "@B": a.bank, "@V": _display(amount if role == "level" else abs(amount), item.unit, english)}
    if b:
        if item.kind == "gap":
            values["@B"], values["@L"] = (b.bank, a.bank) if amount >= 0 else (a.bank, b.bank)
        else:
            values["@T"] = period(b.period)
    return role, values


# Optional interpretive clauses carry a definition, never an inferred explanation of earnings.
MEANINGS = {
    "efficiency_ratio": (r"(?:à définition comparable, )?(?:un coefficient|un ratio) plus (?:élevé|haut) (?:signifie|indique) (?:que les charges absorbent une plus grande part des revenus|une part plus importante des revenus absorbée par les charges)",
                         r"(?:under a comparable definition, )?a higher ratio (?:means|indicates) that expenses absorb a larger share of revenue"),
    "roa": (r"(?:le roa|ce ratio) (?:rapporte le résultat aux actifs|mesure le rendement des actifs)",r"(?:roa|this ratio) (?:relates earnings to assets|measures the return on assets)"),
    "roe": (r"(?:le roe|ce ratio) (?:rapporte le résultat aux capitaux propres|mesure le rendement des capitaux propres)",r"(?:roe|this ratio) (?:relates earnings to equity|measures the return on equity)"),
    "total_assets": (r"(?:les actifs|cet indicateur) (?:renseignent sur|mesure|décrivent) la taille du bilan",r"(?:total assets|this measure) (?:indicate|indicates|reflect|reflects) balance sheet size"),
}


def validate_sentence(sentence, item, english):
    if not isinstance(sentence, str) or len(sentence) > 250 or item.review_required or not item.sources:
        return None
    role, values = operands(item, english)
    lang = "en" if english else "fr"
    time = PERIOD[lang]["two" if "@T" in values else "one"]
    clause = GRAMMAR[lang][role]
    definition = ""
    pieces = sentence.strip().split(". ")
    if len(pieces) == 2 and item.metric in MEANINGS and re.fullmatch(MEANINGS[item.metric][english] + r"\.", pieces[1], re.I):
        sentence, definition = pieces[0] + ".", " " + pieces[1]
    clean = " ".join(sentence.strip().replace("'", "’").split())
    # Some writers spell out the supplied operands. Bind only exact scoped literals, including the unit.
    for symbol, literal in sorted(values.items(), key=lambda pair: -len(pair[1])):
        literal = " ".join(literal.split())
        clean = re.sub(r"(?<![\w@])" + re.escape(literal) + r"(?!\w)", symbol, clean, flags=re.I)
    if not re.fullmatch(rf"(?:{time}, {clause}|{clause} {time})\.", clean, re.I):
        return None
    prose = re.sub(r"@[A-Z]", lambda m: values[m.group().upper()], clean, flags=re.I)
    if not english and values["@M"].startswith("les "):
        for singular, plural in ((" atteint ", " atteignent "), (" représente ", " représentent "),
          (" ressort à ", " ressortent à "), (" s’établit ", " s’établissent "), (" augmente ", " augmentent "),
          (" diminue ", " diminuent "), (" recule ", " reculent "), (" reste ", " restent "),
          (" est ", " sont "), (" s’accroît ", " s’accroissent ")):
            prose = prose.replace(singular, plural)
    return prose[:1].upper() + prose[1:] + definition


async def request_writing(provider, prompt, model, key, schema):
    if provider == "Groq":
        async with groq.AsyncGroq(api_key=key, base_url="https://api.groq.com", timeout=16, max_retries=0) as client:
            result = await client.chat.completions.create(model=model, messages=[{"role":"user","content":prompt}],
                response_format=({"type":"json_schema","json_schema":{"name":"verified_financial_writing","strict":True,"schema":schema}}
                                 if model.startswith("openai/gpt-oss") else {"type":"json_object"}), temperature=0.25, max_completion_tokens=2400,
                **({"reasoning_effort":"low"} if model.startswith("openai/gpt-oss") else {}))
        if result.choices[0].finish_reason != "stop":
            raise ValueError("incomplete")
        return result.choices[0].message.content
    async with httpx.AsyncClient(timeout=25, trust_env=False) as client:
        r = await client.post("http://127.0.0.1:11434/api/generate", json={"model":"llama3.2:3b",
            "prompt":prompt, "stream":False, "format":schema, "options":{"temperature":0.2,"num_predict":1600}})
        r.raise_for_status()
        body = r.json()
        if not body.get("done") or body.get("done_reason") == "length":
            raise ValueError("incomplete")
        return body["response"]


async def compose(result, scope, key, defaults=None):
    mode = os.getenv("DUOMIND_FINANCIAL_WRITING", "auto").lower()
    if mode == "off" or not result.insights:
        return result
    providers = []
    if mode in {"auto", "groq"} and key and result.origin == "groq":
        providers.append("Groq")
    if mode == "ollama" or (mode == "auto" and os.getenv("DUOMIND_OLLAMA_WRITING") == "1"):
        providers.append("Ollama")
    if not providers:
        return result
    english = scope.language == "en"
    wanted = list(dict.fromkeys(k for p in result.narrative for k in p.fact_ids))
    wanted.extend(k for ps in result.chart_narratives.values() for p in ps for k in p.fact_ids if k not in wanted)
    facts = {i.fact_id:i for i in result.insights if not i.review_required and i.sources}
    chart_options = {}
    if not result.chart_narratives and defaults and providers == ["Ollama"]:
        for metric, items in defaults.items():
            item = next((i for i in items if not i.review_required and i.sources), None)
            if item:
                known = next((f for f in facts.values() if f.metric == metric and f.kind == item.kind and f.records == item.records), item)
                chart_options[metric] = known
                facts[known.fact_id] = known
                if known.fact_id not in wanted:
                    wanted.append(known.fact_id)
    keys = [k for k in wanted if k in facts][:24]
    if not keys:
        return result
    lang = scope.language
    rows = {k:operands(facts[k], english) for k in keys}
    shapes = {role:expression for role,expression in GRAMMAR[lang].items() if role in {v[0] for v in rows.values()}}
    prompt = ("Write one fluent financial sentence per evidence ID. Return a flat JSON object mapping IDs to sentences. "
              "Write in " + lang + ". Keep @M metric, @B bank, @L comparison bank, @V amount with unit, @P period and @T end period as literal placeholders. "
              "Choose natural phrasing and vary the sentence openings. Each sentence must match the clause grammar for its relation, "
              "with the time phrase first followed by comma, or last without comma. End with a period. Do not print regex, numbers, alternatives, or extra claims. "
              "Vary clause and time placement across the paragraph. For ROA, ROE, efficiency or assets, you may write a second sentence interpreting the metric using its verified definition, matching optional_meanings. "
              "Examples: " + ("En @P, @B dépasse @L de @V sur @M. Entre @P et @T, chez @B, @M augmente de @V. @M ressort à @V chez @B en @P." if not english else
                              "In @P, @M was @V higher at @B than at @L. At @B, @M fell by @V from @P to @T.") +
              "\n" + json.dumps({"clause_patterns":shapes,"time_phrases":PERIOD[lang],"optional_meanings":{facts[k].metric:MEANINGS[facts[k].metric][english] for k in keys if facts[k].metric in MEANINGS},"evidence":rows}, ensure_ascii=False))
    schema = {"type":"object", "properties":{k:{"type":"string"} for k in keys}, "required":keys,"additionalProperties":False}
    for provider in providers:
        trace = {"agent":"FinancialWriter","provider":provider, "model": result.model if provider=="Groq" else "llama3.2:3b"}
        try:
            raw = await asyncio.wait_for(request_writing(provider,prompt,result.model,key,schema), 18 if provider=="Groq" else 28)
            candidate = json.loads(raw)
            if not isinstance(candidate,dict) or not set(candidate) <= set(keys):
                raise ValueError("schema")
            accepted = {k:text for k in keys if (text := validate_sentence(candidate.get(k),facts[k],english))}
            if not accepted:
                raise ValueError("wording_rejected")
        except (groq.APIError, httpx.HTTPError, ValueError, TypeError, KeyError, IndexError, TimeoutError) as exc:
            code = getattr(exc,"status_code",None)
            trace.update(status="rejected" if isinstance(exc,ValueError) else "unavailable",
                         reason=("quota" if code==429 else "schema" if code==400 else str(exc) if str(exc) in {"schema","incomplete","wording_rejected"} else type(exc).__name__))
            result.trace.append(trace)
            continue
        trace.update(status="verified", accepted=list(accepted), rejected=[k for k in keys if k not in accepted])
        result.trace.append(trace)
        def publish(paragraph):
            if paragraph.topic != "conclusion" and all(k in accepted for k in paragraph.fact_ids):
                return paragraph.model_copy(update={"text":" ".join(accepted[k] for k in paragraph.fact_ids),
                                                    "writer":provider})
            return paragraph
        result.narrative = [publish(p) for p in result.narrative]
        result.chart_narratives = {m:[publish(p) for p in ps] for m,ps in result.chart_narratives.items()}
        for metric, item in chart_options.items():
            if item.fact_id in accepted:
                if all(i.fact_id != item.fact_id for i in result.insights):
                    result.insights.append(item)
                result.chart_narratives[metric] = [NarrativeParagraph(topic="overview", text=accepted[item.fact_id], fact_ids=[item.fact_id], writer=provider)]
        published = [p for p in result.narrative if p.writer == provider]
        published.extend(p for ps in result.chart_narratives.values() for p in ps if p.writer == provider)
        if not published:
            continue
        if provider == "Ollama" and result.origin != "groq":
            result.origin, result.status, result.model = "ollama", "validated", "llama3.2:3b"
        result.validation["writing"] = {"provider":provider,"accepted":len(accepted),"submitted":len(keys),
                                        "verified":"typed_operands_and_complete_clause"}
        result.written_facts = accepted
        result.writing_provider = provider
        break
    return result

