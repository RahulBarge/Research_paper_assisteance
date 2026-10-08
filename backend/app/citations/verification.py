"""Conservative citation and lexical evidence checks for draft claims."""

from dataclasses import dataclass
import re

from app.core.constants import INSUFFICIENT_EVIDENCE

CITATION_PATTERN = re.compile(r"\[SOURCE\s+(\d+)\]", re.IGNORECASE)
WORD_PATTERN = re.compile(r"[\w]+", re.UNICODE)
STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "by", "for", "from", "in", "is", "it", "of",
    "on", "or", "that", "the", "their", "this", "to", "was", "were", "with", "we", "they", "used",
}


@dataclass(frozen=True, slots=True)
class VerificationResult:
    answer: str
    sources: list[dict[str, object]]
    citation_numbers: list[int]
    removed_claim_count: int


class CitationVerifier:
    """Keep claims only when they cite a retrieved source with lexical support."""

    def verify(self, answer: str, sources: list[dict[str, object]]) -> VerificationResult:
        source_by_number = {int(source["source_number"]): source for source in sources}
        verified_sentences: list[str] = []
        cited_numbers: set[int] = set()
        removed = 0
        for sentence in re.findall(r"[^.!?]+(?:[.!?]+|$)", answer):
            markers = {int(value) for value in CITATION_PATTERN.findall(sentence)}
            valid = [number for number in markers if number in source_by_number]
            claim = CITATION_PATTERN.sub("", sentence).strip()
            if claim.startswith(INSUFFICIENT_EVIDENCE):
                verified_sentences.append(claim)
                continue
            if not valid:
                removed += 1
                continue
            claim_terms = {word.casefold() for word in WORD_PATTERN.findall(claim)} - STOP_WORDS
            supported = []
            for number in valid:
                evidence_terms = {
                    word.casefold()
                    for word in WORD_PATTERN.findall(str(source_by_number[number].get("text", "")))
                }
                overlap = claim_terms & evidence_terms
                minimum_overlap = 1 if len(claim_terms) <= 1 else 2
                if len(overlap) >= minimum_overlap and len(overlap) / max(1, len(claim_terms)) >= 0.25:
                    supported.append(number)
            if not supported:
                removed += 1
                continue
            sentence_markers = " ".join(f"[SOURCE {number}]" for number in sorted(supported))
            punctuation = sentence.rstrip()[-1] if sentence.rstrip()[-1:] in {".", "!", "?"} else ""
            claim = claim.rstrip(".!? ")
            verified_sentences.append(f"{claim} {sentence_markers}{punctuation}".strip())
            cited_numbers.update(supported)
        final_answer = " ".join(part.strip() for part in verified_sentences if part.strip()).strip()
        if not final_answer:
            final_answer = INSUFFICIENT_EVIDENCE
        verified_sources = [source_by_number[number] for number in sorted(cited_numbers)]
        return VerificationResult(final_answer, verified_sources, sorted(cited_numbers), removed)
