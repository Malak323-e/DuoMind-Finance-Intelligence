"""Allow the local model to select indexed sentences by ID; text stays server-owned."""
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field

from .agents import Evidence
from .passages import fingerprint, near_duplicate, ranked_spans


class SentenceSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sentence_ids: list[str] = Field(max_length=2)


@dataclass(frozen=True)
class Candidate:
    id: str
    source: Evidence
    start: int
    end: int
    anchor: str

    @property
    def quote(self) -> str:
        return self.source.excerpt[self.start:self.end]


def candidates_for(sources: list[Evidence], phrases: tuple[str, ...], *, risk: bool) -> dict[str, Candidate]:
    ranked = []
    for source in sources:
        if not source.sha256 or not source.accession_number:
            continue
        spans = ranked_spans(source.excerpt, phrases, risk=risk)
        for i, span in enumerate(sorted(spans, key=lambda item: item.start), 1):
            row = Candidate(f"{source.source_id}-P{i}", source, span.start, span.end, span.anchor)
            ranked.append((span.score, row))
    ranked.sort(key=lambda row: row[0], reverse=True)
    picked, anchors, seen = {}, set(), []
    # Lead with distinct topical anchors, then offer a small number of alternatives.
    for diversify in (True, False):
        for _, row in ranked:
            if row.id in picked or (diversify and row.anchor in anchors):
                continue
            key = fingerprint(row.quote)
            if any(near_duplicate(key, previous) for previous in seen):
                continue
            picked[row.id] = row
            anchors.add(row.anchor)
            seen.append(key)
            if len(picked) == 8:
                return picked
    return picked


def selection_schema(candidates: dict[str, Candidate]) -> dict:
    schema = SentenceSelection.model_json_schema()
    schema["properties"]["sentence_ids"]["items"]["enum"] = list(candidates)
    return schema
