"""Shared parser contracts and parsed document structures."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class ParsedSection:
    text: str
    page_number: int | None = None
    section: str | None = None
    subsection: str | None = None
    metadata: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ParsedDocument:
    title: str
    source_type: str
    source_uri: str | None
    sections: list[ParsedSection]
    metadata: dict[str, object] = field(default_factory=dict)

    @property
    def text(self) -> str:
        return "\n\n".join(section.text for section in self.sections if section.text)


class DocumentParser(ABC):
    source_type: str

    @abstractmethod
    def parse(self, content: bytes, *, filename: str, source_uri: str | None = None) -> ParsedDocument:
        """Parse input bytes while retaining source structure and metadata."""
