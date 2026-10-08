"""Safe, bounded HTML page fetching and section extraction."""

from html.parser import HTMLParser
import ipaddress
import socket
from urllib.parse import urlsplit

import httpx

from app.core.config import get_settings
from app.ingestion.cleaning import clean_text
from app.ingestion.parsers.base import DocumentParser, ParsedDocument, ParsedSection


class _PageText(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.heading: list[str] = []
        self.sections: list[tuple[str | None, list[str]]] = []
        self._active: str | None = None
        self._capture_title = False
        self._hidden_depth = 0
        self.current_heading: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "noscript", "svg"}:
            self._hidden_depth += 1
        if tag == "title":
            self._capture_title = True
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self._active = tag
            self.heading.clear()
        if tag in {"p", "li", "pre", "blockquote", "td", "th"} and not self._hidden_depth:
            self.sections.append((self._current_heading(), []))

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript", "svg"} and self._hidden_depth:
            self._hidden_depth -= 1
        if tag == "title":
            self._capture_title = False
        if tag == self._active:
            value = " ".join(self.heading).strip()
            if value:
                self._active = None
                self.current_heading = value

    def handle_data(self, data: str) -> None:
        if self._capture_title:
            self.title += data
        if self._active and data.strip():
            self.heading.append(data.strip())
        elif self.sections and not self._hidden_depth and data.strip():
            self.sections[-1][1].append(data.strip())

    def _current_heading(self) -> str | None:
        return self.current_heading


class WebParser(DocumentParser):
    source_type = "web"

    @staticmethod
    def validate_url(url: str) -> str:
        parts = urlsplit(url)
        if parts.scheme not in {"http", "https"} or not parts.hostname:
            raise ValueError("URL must use HTTP or HTTPS")
        if parts.username or parts.password or parts.port not in {None, 80, 443}:
            raise ValueError("URL contains unsupported credentials or port")
        try:
            addresses = {item[4][0] for item in socket.getaddrinfo(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80))}
        except OSError as exc:
            raise ValueError("Website host could not be resolved") from exc
        if not addresses or any(not ipaddress.ip_address(address).is_global for address in addresses):
            raise ValueError("Private and local network URLs are not allowed")
        return url

    def parse(self, content: bytes, *, filename: str, source_uri: str | None = None) -> ParsedDocument:
        if not source_uri:
            raise ValueError("Web documents require a source URL")
        parser = _PageText()
        parser.feed(content.decode("utf-8", errors="replace"))
        sections = [
            ParsedSection(text=value, section=heading)
            for heading, parts in parser.sections
            if (value := clean_text(" ".join(parts)))
        ]
        if not sections:
            raise ValueError("Web page contains no readable text")
        title = clean_text(parser.title) or filename
        return ParsedDocument(title, self.source_type, source_uri, sections, {"domain": urlsplit(source_uri).hostname or ""})

    def fetch_and_parse(self, url: str) -> ParsedDocument:
        url = self.validate_url(url)
        settings = get_settings()
        with httpx.Client(timeout=settings.web_fetch_timeout_seconds, follow_redirects=False, trust_env=False) as client:
            with client.stream("GET", url, headers={"Accept": "text/html"}) as response:
                if response.is_redirect:
                    raise ValueError("Redirected web pages are not accepted")
                response.raise_for_status()
                if "text/html" not in response.headers.get("content-type", "").lower():
                    raise ValueError("URL did not return an HTML page")
                data = bytearray()
                for part in response.iter_bytes():
                    data.extend(part)
                    if len(data) > settings.max_document_size_bytes:
                        raise ValueError("Web page exceeds the configured size limit")
        return self.parse(bytes(data), filename=urlsplit(url).hostname or "web-page", source_uri=url)
