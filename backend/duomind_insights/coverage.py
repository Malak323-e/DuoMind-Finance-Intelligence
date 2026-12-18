"""Compare the dimensions carried by verified facts with the requested available data."""
from .analysis import FinancialFact


def dimensions(fact: FinancialFact) -> set[str]:
    tags = {"metric:" + fact.metric}
    for r in (fact.first, fact.second):
        if r is not None:
            tags.update(("bank:" + r.bank, "period:" + r.period))
    if fact.kind == "gap":
        tags.add("gap:" + fact.metric)
    if fact.kind in {"trend", "qoq", "yoy"}:
        tags.add("trend:" + fact.first.bank)
    return tags


class ComparisonCoverage:
    def __init__(self, collection, facts):
        self.facts = {k: f for k, f in facts.items() if f.sources}
        self.tags = {k: dimensions(f) for k, f in self.facts.items()}
        self.required = {tag for row in collection.records if row.value is not None
                         for tag in ("bank:" + row.bank, "metric:" + row.metric, "period:" + row.period)}
        self.required.update(tag for tags in self.tags.values() for tag in tags if tag.startswith(("gap:", "trend:")))
        # A short representative set. Use approved gaps and changes before isolated levels.
        remaining = self.required.copy()
        self.representatives = []
        while remaining and self.tags:
            key = max(self.tags, key=lambda k: len(self.tags[k] & remaining))
            gain = self.tags[key] & remaining
            if not gain:
                break
            self.representatives.append(key)
            remaining -= gain

    def check(self, keys):
        covered = set().union(*(self.tags[k] for k in keys if k in self.tags))
        missing = sorted(self.required - covered)
        return {"complete": not missing, "required": sorted(self.required), "covered": sorted(covered),
                "missing": missing}

    def model_choices(self, eligible):
        # Each slot may be filled by an alternative fact covering at least the same dimensions.
        return {f"slot{i}": [k for k in eligible if k in self.tags and self.tags[key] <= self.tags[k]]
                for i, key in enumerate(self.representatives, 1)}

