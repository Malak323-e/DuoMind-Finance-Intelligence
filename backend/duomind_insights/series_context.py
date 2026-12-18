"""Sourced context for broad peer groups and multi-period charts. No interpolation or new financial metric."""
from collections import defaultdict
from .analysis import CATALOG_EN, CATALOG_FR, _display
from .report_data import period_key


def scope_context(data, scope):
    english = scope.language == "en"
    groups = defaultdict(list)
    for r in data.records:
        groups[r.metric, r.bank].append(r)
    series = {}
    for (metric, bank), records in groups.items():
        if len({r.period for r in records}) < 2:
            continue
        ordered = sorted(records, key=lambda r: period_key(r.period))
        rendered, sources = [], []
        for row in ordered:
            value = _display(row.value, row.unit, english) if row.value is not None and row.sources else ("unavailable" if english else "indisponible")
            rendered.append(f"{row.period} · {value}")
            sources.extend(row.sources)
        links = {(c.first.period,c.second.period) for c in data.comparisons
                 if c.first.bank == bank == c.second.bank and c.first.metric == metric and not c.review_required}
        changes = [(a,b) for a,b in zip(ordered, ordered[1:]) if (a.period,b.period) in links
                   and a.value is not None and b.value is not None]
        if len(changes) == len(ordered)-1:
            signs = {(b.value>a.value)-(b.value<a.value) for a,b in changes}
            direction = (("augmente à chaque observation", "rose at every observation") if signs == {1}
                         else ("diminue à chaque observation","fell at every observation") if signs == {-1}
                         else ("reste stable","remained stable") if signs == {0}
                         else ("évolue dans les deux sens","moved in both directions") if signs >= {-1,1}
                         else ("évolue avec des périodes de stabilité","changed with some flat periods"))
            label = (CATALOG_EN if english else CATALOG_FR)[metric]
            reading = (f"{bank} ({ordered[0].period}–{ordered[-1].period}) — {label}: the series {direction[1]}."
                       if english else f"{bank} ({ordered[0].period}–{ordered[-1].period}) — {label} : la série {direction[0]}.")
        else:
            reading = (f"{bank} — some changes cannot be verified across this interval." if english else
                       f"{bank} — certaines variations ne sont pas vérifiables sur cet intervalle.")
        series.setdefault(metric, []).append({"text":reading + " " + " / ".join(rendered), "sources":list(dict.fromkeys(sources))})
    peers = []
    if len(scope.banks) > 2:
        metric = next((m for m in ("net_income", "total_assets", *scope.metrics) if any((m,b) in groups for b in scope.banks)), None)
        if metric:
            period = max((r.period for r in data.records if r.metric == metric),key=period_key)
            label = (CATALOG_EN if english else CATALOG_FR)[metric]
            texts, sources = [], []
            for bank in scope.banks:
                row = next((r for r in groups[metric,bank] if r.period == period and r.value is not None and r.sources), None)
                value = _display(row.value,row.unit,english) if row else ("unavailable" if english else "indisponible")
                texts.append(f"{bank} · {value}")
                if row:
                    sources.extend(row.sources)
            peers.append({"text": f"{label} ({period}) — " + " / ".join(texts), "sources":list(dict.fromkeys(sources))})
    # The executive reading also needs evidence from the historical interval, even when the
    # model chose a closing-year gap. Use published endpoints only on a verified trajectory.
    main_metric = next((m for m in ("net_income", *scope.metrics) if m in series), None)
    if main_metric:
        clauses, sources = [], []
        for bank in scope.banks:
            rows = sorted(groups[main_metric,bank], key=lambda r:period_key(r.period))
            if len(rows) < 2:
                continue
            first,last = rows[0],rows[-1]
            verified = {(c.first.period,c.second.period) for c in data.comparisons if c.first.metric == main_metric
                        and c.first.bank == bank == c.second.bank and not c.review_required}
            if all(r.value is not None and r.sources for r in rows) and all((a.period,b.period) in verified for a,b in zip(rows,rows[1:])):
                first_value,last_value = _display(first.value,first.unit,english),_display(last.value,last.unit,english)
                clauses.append(f"{bank} · {first_value} ({first.period}) → {last_value} ({last.period})")
                sources.extend(s for r in rows for s in r.sources)
        if clauses:
            label = (CATALOG_EN if english else CATALOG_FR)[main_metric]
            heading = "Historical perspective" if english else "Mise en perspective sur la période"
            peers.append({"text": f"{heading} · {label}. " + " / ".join(clauses), "sources":list(dict.fromkeys(sources))})
    return peers, series

