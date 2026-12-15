#!/usr/bin/env python3
"""Resolve HTTP redirects/duplicates and extract clean page text for adaptive-web-research in Antigravity."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import gzip
import html
from html.parser import HTMLParser
import io
import json
from pathlib import Path
import re
import sys
from typing import Any
import urllib.error
from urllib.parse import quote, unquote_plus, urljoin, urlsplit, urlunsplit
import urllib.request
import zlib

try:
    from pypdf import PdfReader
except ImportError:
    PdfReader = None  # type: ignore[assignment,misc]


USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
ACCEPT_LANGUAGE = "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7"
ACCEPT_ENCODING = "gzip, deflate"

BLOCKED_HTTP_CODES = {401, 403, 429, 451, 503}
TRACKING_KEYS = {
    "dclid",
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
    "msclkid",
    "yclid",
    "ysclid",
    "_openstat",
}

MAX_RESOLVE_GET_BYTES = 65_536
MAX_FETCH_RAW_BYTES = 2_097_152
MAX_PDF_RAW_BYTES = 12_582_912

TEXT_MIME_TYPES = {
    "text/plain",
    "text/markdown",
    "application/json",
    "text/csv",
    "application/xml",
    "text/xml",
}
HTML_MIME_TYPES = {"text/html", "application/xhtml+xml"}
PDF_MIME_TYPES = {"application/pdf", "application/x-pdf"}

BOT_WALL_MARKERS = (
    "just a moment...",
    "attention required! | cloudflare",
    "checking your browser",
    "verify you are human",
    "enable javascript and cookies to continue",
    "access denied",
    "are you a robot",
    "ddos-guard",
    "cf-browser-verification",
)
JS_SHELL_MARKERS = (
    'id="root"',
    "id='root'",
    'id="app"',
    "id='app'",
    "__next_data__",
    "__nuxt__",
    "enable javascript",
)

NO_SPACE_BEFORE_CHARS = set(".,;:!?)]}»\"'—–-…/%°")
NO_SPACE_AFTER_CHARS = set("([{«/")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def validate_url(value: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("URL must be a non-empty string")
    parts = urlsplit(value.strip())
    _ = parts.port
    if parts.scheme.lower() not in {"http", "https"} or not parts.hostname:
        raise ValueError("URL must be an absolute http or https URL")
    if parts.username is not None or parts.password is not None:
        raise ValueError("URL must not contain user credentials")


def encode_request_url(value: str) -> str:
    """Convert an IRI/URL into an ASCII-safe URL for urllib without altering ASCII parameters."""
    parts = urlsplit(value.strip())
    host = (parts.hostname or "").encode("idna").decode("ascii")
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    netloc = host if parts.port is None else f"{host}:{parts.port}"
    path = quote(parts.path or "/", safe="/:@!$&'()*+,;=-._~%")
    query = quote(parts.query, safe="/?:@!$&'()*+,;=-._~%")
    return urlunsplit((parts.scheme.lower(), netloc, path, query, ""))


def remove_tracking_query(query: str) -> str:
    if not query:
        return ""
    kept: list[str] = []
    for segment in query.split("&"):
        if not segment:
            continue
        encoded_key = segment.split("=", 1)[0]
        key = unquote_plus(encoded_key).lower()
        if key.startswith("utm_") or key in TRACKING_KEYS:
            continue
        kept.append(segment)
    return "&".join(kept)


def normalize_url_parts(value: str) -> dict[str, str]:
    validate_url(value)
    parts = urlsplit(value.strip())
    scheme = parts.scheme.lower()
    raw_host = (parts.hostname or "").lower().rstrip(".")
    host_ascii = raw_host.encode("idna").decode("ascii")

    port = parts.port
    if (scheme == "http" and port == 80) or (scheme == "https" and port == 443):
        port = None

    netloc_clean = raw_host if port is None else f"{raw_host}:{port}"
    path_clean = parts.path or "/"
    query = remove_tracking_query(parts.query)

    clean_url = urlunsplit((scheme, netloc_clean, path_clean, query, ""))

    host_key = host_ascii
    if host_key.startswith("www."):
        host_key = host_key[4:]
    elif host_key.startswith("m."):
        host_key = host_key[2:]
    domain = raw_host[4:] if raw_host.startswith("www.") else raw_host

    netloc_key = host_key if port is None else f"{host_key}:{port}"
    path_key = path_clean.rstrip("/") or "/"
    url_key = f"{netloc_key}{path_key}"
    if query:
        url_key += f"?{query}"

    return {
        "clean_url": clean_url,
        "url_key": url_key,
        "domain": domain,
    }


def decompress_body(raw_bytes: bytes, content_encoding: str) -> bytes:
    enc = (content_encoding or "").lower()
    if not raw_bytes:
        return b""
    if "gzip" in enc:
        try:
            return gzip.decompress(raw_bytes)
        except Exception:
            try:
                return zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(raw_bytes)
            except Exception:
                return raw_bytes
    if "deflate" in enc:
        for wbits in (zlib.MAX_WBITS, -zlib.MAX_WBITS):
            try:
                return zlib.decompressobj(wbits).decompress(raw_bytes)
            except Exception:
                continue
    return raw_bytes


def detect_charset(header_charset: str | None, raw_bytes: bytes) -> str:
    if header_charset:
        return header_charset.strip().strip("\"'")
    head_sample = raw_bytes[:4096].decode("latin-1", errors="ignore")
    m = re.search(
        r"""<meta[^>]+charset\s*=\s*["']?\s*([A-Za-z0-9._-]+)""",
        head_sample,
        re.IGNORECASE,
    )
    if m:
        return m.group(1).strip()
    return "utf-8"


def decode_text(raw_bytes: bytes, charset: str) -> str:
    try:
        return raw_bytes.decode(charset, errors="replace")
    except LookupError:
        return raw_bytes.decode("utf-8", errors="replace")


def clean_inline_space(value: str | None) -> str | None:
    if not value:
        return None
    text = re.sub(r"\s+", " ", html.unescape(value)).strip()
    return text or None


class HTMLContentExtractor(HTMLParser):
    """Extract clean readable text and metadata from HTML using Python stdlib only."""

    BASE_SKIP_TAGS = {"script", "style", "noscript", "svg", "template", "iframe", "head"}
    CHROME_SKIP_TAGS = {"nav", "aside", "footer"}
    CHROME_SKIP_ROLES = {
        "navigation",
        "banner",
        "contentinfo",
        "complementary",
        "menu",
        "menubar",
        "search",
    }
    CHROME_SKIP_CLASSES = {
        "vector-menu",
        "vector-dropdown",
        "vector-page-toolbar",
        "vector-column-end",
        "vector-pinned-container",
        "vector-unpinned-container",
        "mw-portlet",
        "mw-jump-link",
        "mw-editsection",
        "noprint",
        "navbox",
        "breadcrumb",
        "breadcrumbs",
        "cookie-banner",
        "cookie-consent",
        "cookie-notice",
        "site-nav",
        "site-navigation",
        "skip-link",
        "sr-only",
        "visually-hidden",
    }
    VOID_TAGS = {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
    BLOCK_TAGS = {
        "p",
        "div",
        "br",
        "li",
        "tr",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "section",
        "article",
        "blockquote",
        "pre",
        "hr",
        "header",
        "footer",
        "main",
        "aside",
        "table",
        "ul",
        "ol",
        "dl",
        "dt",
        "dd",
        "figcaption",
    }
    INLINE_GAP_TAGS = {"a", "button", "option", "label", "span", "td", "th"}

    def __init__(self, base_url: str, strip_chrome: bool = True) -> None:
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.strip_chrome = strip_chrome

        self._open_tags: list[str] = []
        self._skip_until_len: int | None = None
        self._main_until_len: int | None = None
        self._article_until_len: int | None = None

        self._in_title = False
        self._in_ld_json = False
        self._title_parts: list[str] = []
        self._ld_json_parts: list[str] = []

        self._body_parts: list[str] = []
        self._body_pending_space = False
        self._main_parts: list[str] = []
        self._main_pending_space = False
        self._article_parts: list[str] = []
        self._article_pending_space = False

        self.meta: dict[str, str] = {}
        self.canonical_url: str | None = None
        self.first_time_datetime: str | None = None
        self.ld_json_blocks: list[Any] = []
        self._in_link = False
        self._current_link_href: str | None = None
        self._current_link_parts: list[str] = []
        self._raw_links: list[tuple[str, str]] = []

    def _is_skipping(self) -> bool:
        return self._skip_until_len is not None

    def _in_main(self) -> bool:
        return self._main_until_len is not None

    def _in_article(self) -> bool:
        return self._article_until_len is not None

    def _should_skip_element(self, tag: str, attr_map: dict[str, str]) -> bool:
        if tag in self.BASE_SKIP_TAGS:
            return True
        if not self.strip_chrome:
            return False
        if tag in self.CHROME_SKIP_TAGS:
            return True
        if attr_map.get("aria-hidden", "").strip().lower() == "true":
            return True
        if "hidden" in attr_map:
            return True
        roles = set(attr_map.get("role", "").lower().split())
        if roles & self.CHROME_SKIP_ROLES:
            return True
        classes = set(attr_map.get("class", "").lower().split())
        if classes & self.CHROME_SKIP_CLASSES:
            return True
        return False

    def _capture_metadata_tag(self, tag: str, attr_map: dict[str, str]) -> None:
        if tag == "meta":
            content = clean_inline_space(attr_map.get("content"))
            if content:
                for key_attr in ("name", "property"):
                    key_val = attr_map.get(key_attr, "").lower().strip()
                    if key_val and key_val not in self.meta:
                        self.meta[key_val] = content
        elif tag == "link":
            rels = {r.lower() for r in attr_map.get("rel", "").split()}
            href = attr_map.get("href", "").strip()
            if "canonical" in rels and href and not self.canonical_url:
                self.canonical_url = urljoin(self.base_url, href)
        elif tag == "time" and not self.first_time_datetime:
            dt = clean_inline_space(attr_map.get("datetime"))
            if dt:
                self.first_time_datetime = dt

    @staticmethod
    def _emit_newline_to(parts: list[str]) -> bool:
        if parts and not parts[-1].endswith("\n"):
            parts.append("\n")
        return False

    @staticmethod
    def _mark_gap_on(parts: list[str], pending: bool) -> bool:
        if parts and parts[-1] and not parts[-1][-1].isspace():
            return True
        return pending

    @staticmethod
    def _emit_data_to(parts: list[str], pending: bool, data: str) -> bool:
        if not data:
            return pending
        if (
            pending
            and parts
            and parts[-1]
            and not parts[-1][-1].isspace()
            and parts[-1][-1] not in NO_SPACE_AFTER_CHARS
        ):
            first = data[0]
            if not first.isspace() and first not in NO_SPACE_BEFORE_CHARS:
                parts.append(" ")
        parts.append(data)
        return False

    def _emit_newline(self) -> None:
        self._body_pending_space = self._emit_newline_to(self._body_parts)
        if self._in_main():
            self._main_pending_space = self._emit_newline_to(self._main_parts)
        if self._in_article():
            self._article_pending_space = self._emit_newline_to(self._article_parts)

    def _mark_inline_gap(self) -> None:
        self._body_pending_space = self._mark_gap_on(self._body_parts, self._body_pending_space)
        if self._in_main():
            self._main_pending_space = self._mark_gap_on(
                self._main_parts, self._main_pending_space
            )
        if self._in_article():
            self._article_pending_space = self._mark_gap_on(
                self._article_parts, self._article_pending_space
            )

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        self._capture_metadata_tag(t, attr_map)
        if not self._is_skipping():
            if t in {"br", "hr"}:
                self._emit_newline()
            elif t in self.INLINE_GAP_TAGS:
                self._mark_inline_gap()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}

        if t == "title" and not self._title_parts:
            self._in_title = True
        elif t == "script" and attr_map.get("type", "").lower().strip() == "application/ld+json":
            self._in_ld_json = True
            self._ld_json_parts = []

        self._capture_metadata_tag(t, attr_map)

        if t == "a" and self._in_link:
            link_text = clean_inline_space("".join(self._current_link_parts)) or ""
            if self._current_link_href:
                self._raw_links.append((self._current_link_href, link_text))
            self._in_link = False
            self._current_link_href = None
            self._current_link_parts = []

        if t in self.VOID_TAGS:
            if not self._is_skipping() and t in {"br", "hr"}:
                self._emit_newline()
            return

        self._open_tags.append(t)
        depth = len(self._open_tags)

        if self._skip_until_len is None and self._should_skip_element(t, attr_map):
            self._skip_until_len = depth
            return

        if self._is_skipping():
            return

        roles = set(attr_map.get("role", "").lower().split())
        if self._main_until_len is None and (t == "main" or "main" in roles):
            self._main_until_len = depth
        if self._article_until_len is None and (
            t == "article" or attr_map.get("itemprop", "").strip().lower() == "articlebody"
        ):
            self._article_until_len = depth

        if t in self.BLOCK_TAGS:
            self._emit_newline()
        elif t in self.INLINE_GAP_TAGS:
            self._mark_inline_gap()

        if t == "a":
            href = attr_map.get("href", "").strip()
            if href:
                self._in_link = True
                self._current_link_href = href
                self._current_link_parts = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "title":
            self._in_title = False
        if t == "script" and self._in_ld_json:
            self._in_ld_json = False
            raw_json = "".join(self._ld_json_parts).strip()
            self._ld_json_parts = []
            if raw_json:
                try:
                    self.ld_json_blocks.append(json.loads(raw_json))
                except Exception:
                    pass

        if t == "a" and self._in_link:
            link_text = clean_inline_space("".join(self._current_link_parts)) or ""
            if self._current_link_href:
                self._raw_links.append((self._current_link_href, link_text))
            self._in_link = False
            self._current_link_href = None
            self._current_link_parts = []

        if t in self.VOID_TAGS:
            return

        was_skipping = self._is_skipping()
        was_in_main = self._in_main()
        was_in_article = self._in_article()

        if t in self._open_tags:
            idx = len(self._open_tags) - 1 - self._open_tags[::-1].index(t)
            del self._open_tags[idx:]

        depth = len(self._open_tags)
        if self._skip_until_len is not None and depth < self._skip_until_len:
            self._skip_until_len = None

        if not was_skipping:
            if t in self.BLOCK_TAGS:
                self._emit_newline()
            elif t in self.INLINE_GAP_TAGS:
                self._mark_inline_gap()

        if self._main_until_len is not None and depth < self._main_until_len:
            if was_in_main:
                self._main_pending_space = self._emit_newline_to(self._main_parts)
            self._main_until_len = None

        if self._article_until_len is not None and depth < self._article_until_len:
            if was_in_article:
                self._article_pending_space = self._emit_newline_to(self._article_parts)
            self._article_until_len = None

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self._title_parts.append(data)
        if self._in_ld_json:
            self._ld_json_parts.append(data)
        if not self._is_skipping():
            if self._in_link:
                self._current_link_parts.append(data)
            self._body_pending_space = self._emit_data_to(
                self._body_parts, self._body_pending_space, data
            )
            if self._in_main():
                self._main_pending_space = self._emit_data_to(
                    self._main_parts, self._main_pending_space, data
                )
            if self._in_article():
                self._article_pending_space = self._emit_data_to(
                    self._article_parts, self._article_pending_space, data
                )

    def extracted_title(self) -> str | None:
        return clean_inline_space("".join(self._title_parts)) or self.meta.get("og:title")

    @staticmethod
    def _normalize_lines(parts: list[str]) -> str:
        raw = "".join(parts).replace("\r\n", "\n").replace("\r", "\n")
        lines: list[str] = []
        for line in raw.split("\n"):
            collapsed = re.sub(r"[ \t\f\v]+", " ", line).strip()
            if collapsed:
                lines.append(collapsed)
            elif lines and lines[-1] != "":
                lines.append("")
        return "\n".join(lines).strip()

    def extracted_text(self) -> str:
        return self._normalize_lines(self._body_parts)

    def extracted_main_text(self) -> str:
        return self._normalize_lines(self._main_parts)

    def extracted_article_text(self) -> str:
        return self._normalize_lines(self._article_parts)

    def extracted_links(self) -> list[dict[str, str]]:
        seen: set[str] = set()
        results: list[dict[str, str]] = []
        for raw_href, text in self._raw_links:
            href = raw_href.strip()
            if not href or href.startswith(("#", "javascript:", "mailto:", "tel:", "data:")):
                continue
            abs_url = urljoin(self.base_url, href)
            try:
                norm = normalize_url_parts(abs_url)
            except ValueError:
                continue
            key = norm["url_key"]
            if key in seen:
                continue
            seen.add(key)
            results.append(
                {
                    "text": text or norm["clean_url"],
                    "url": norm["clean_url"],
                    "domain": norm["domain"],
                }
            )
        return results


def extract_html_metadata(parser: HTMLContentExtractor) -> tuple[str | None, str | None, str | None]:
    """Return (title, author, published_at) from a parsed HTMLContentExtractor."""
    title = parser.extracted_title()
    ld_author, ld_published = extract_ld_json_fields(parser.ld_json_blocks)
    author = parser.meta.get("author") or parser.meta.get("og:site_name") or ld_author
    published_at = (
        parser.meta.get("article:published_time")
        or parser.meta.get("article:modified_time")
        or parser.meta.get("date")
        or parser.meta.get("pubdate")
        or parser.meta.get("dc.date")
        or parser.meta.get("dc.date.issued")
        or ld_published
        or parser.first_time_datetime
    )
    return title, author, published_at


def parse_pdf_date(raw: str | None) -> str | None:
    if not raw or not isinstance(raw, str):
        return None
    m = re.search(r"(?:D:)?(\d{4})(\d{2})?(\d{2})?", raw.strip())
    if not m:
        return None
    year, month, day = m.group(1), m.group(2), m.group(3)
    if year and month and day:
        return f"{year}-{month}-{day}"
    if year and month:
        return f"{year}-{month}"
    return year


def extract_pdf_content(
    raw_bytes: bytes,
) -> tuple[str, list[tuple[int, int, int]], dict[str, str | None], str | None]:
    """Extract page-delimited text from PDF bytes.

    Returns (clean_text, page_spans[(page_num, start_char, end_char)], meta, error_msg).
    """
    if PdfReader is None:
        return (
            "",
            [],
            {},
            "PDF extraction requires pypdf (`pip install pypdf`) or downloading and inspecting visually with read_file",
        )
    try:
        reader = PdfReader(io.BytesIO(raw_bytes))
    except Exception as exc:
        return "", [], {}, f"Failed to parse PDF: {exc}"

    meta_raw = reader.metadata or {}
    meta: dict[str, str | None] = {
        "title": clean_inline_space(str(meta_raw.get("/Title") or "")) or None,
        "author": clean_inline_space(str(meta_raw.get("/Author") or "")) or None,
        "published_at": parse_pdf_date(str(meta_raw.get("/ModDate") or ""))
        or parse_pdf_date(str(meta_raw.get("/CreationDate") or "")),
    }

    chunks: list[str] = []
    page_spans: list[tuple[int, int, int]] = []
    cursor = 0
    total_pages = len(reader.pages)
    for page_idx, page in enumerate(reader.pages, start=1):
        try:
            page_text = page.extract_text() or ""
        except Exception:
            page_text = ""
        lines = [re.sub(r"[ \t\f\v]+", " ", ln).strip() for ln in page_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
        cleaned_lines: list[str] = []
        for ln in lines:
            if ln:
                cleaned_lines.append(ln)
            elif cleaned_lines and cleaned_lines[-1] != "":
                cleaned_lines.append("")
        normalized = "\n".join(cleaned_lines).strip()
        if not normalized:
            continue
        block = f"[Page {page_idx}/{total_pages}]\n{normalized}"
        if chunks:
            cursor += 2  # "\n\n" separator
        start = cursor
        end = start + len(block)
        page_spans.append((page_idx, start, end))
        chunks.append(block)
        cursor = end

    full_text = "\n\n".join(chunks)
    if len(full_text.strip()) < 40 and total_pages > 0:
        return (
            "",
            [],
            meta,
            f"PDF ({total_pages} pages) has no extractable text (likely scanned image); download and inspect visually with read_file",
        )
    return full_text, page_spans, meta, None


def extract_ld_json_fields(blocks: list[Any]) -> tuple[str | None, str | None]:
    """Extract author/publisher name and published/modified date from JSON-LD objects."""
    author: str | None = None
    published: str | None = None

    def walk(node: Any) -> None:
        nonlocal author, published
        if isinstance(node, list):
            for item in node:
                walk(item)
            return
        if not isinstance(node, dict):
            return
        if not author:
            for key in ("author", "publisher"):
                val = node.get(key)
                if isinstance(val, dict) and isinstance(val.get("name"), str):
                    author = clean_inline_space(val["name"])
                elif isinstance(val, list):
                    for entry in val:
                        if isinstance(entry, dict) and isinstance(entry.get("name"), str):
                            author = clean_inline_space(entry["name"])
                            break
                        if isinstance(entry, str):
                            author = clean_inline_space(entry)
                            break
                elif isinstance(val, str):
                    author = clean_inline_space(val)
                if author:
                    break
        if not published:
            for key in ("datePublished", "dateModified"):
                val = node.get(key)
                if isinstance(val, str):
                    published = clean_inline_space(val)
                    if published:
                        break
        if "@graph" in node:
            walk(node["@graph"])

    walk(blocks)
    return author, published


def build_opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(urllib.request.HTTPRedirectHandler())


def make_request(url: str, method: str) -> urllib.request.Request:
    return urllib.request.Request(
        encode_request_url(url),
        method=method,
        headers={
            "User-Agent": USER_AGENT,
            "Accept-Language": ACCEPT_LANGUAGE,
            "Accept-Encoding": ACCEPT_ENCODING,
        },
    )


def resolve_one(raw_url: str, timeout: float) -> dict[str, Any]:
    record: dict[str, Any] = {
        "raw_url": raw_url,
        "resolve_status": "failed",
        "http_status": None,
        "final_url": None,
        "clean_url": None,
        "url_key": None,
        "domain": None,
        "title": None,
        "author": None,
        "published_at": None,
        "content_type": None,
        "error": None,
    }
    try:
        validate_url(raw_url)
    except ValueError as exc:
        record["error"] = str(exc)
        return record

    opener = build_opener()
    req = make_request(raw_url, "GET")
    try:
        with opener.open(req, timeout=timeout) as resp:
            status = getattr(resp, "status", None) or resp.getcode()
            final_url = resp.geturl()
            content_type = resp.headers.get("Content-Type", "")
            charset = resp.headers.get_content_charset()
            encoding = resp.headers.get("Content-Encoding", "")
            raw_body = resp.read(MAX_RESOLVE_GET_BYTES)
            body = decompress_body(raw_body, encoding) if raw_body else b""
    except urllib.error.HTTPError as exc:
        err_url = exc.geturl() or raw_url
        record["http_status"] = exc.code
        record["final_url"] = err_url
        record["resolve_status"] = "blocked" if exc.code in BLOCKED_HTTP_CODES else "failed"
        record["error"] = f"HTTP {exc.code}: {exc.reason}"
        try:
            norm = normalize_url_parts(err_url)
            record.update(norm)
        except ValueError:
            pass
        return record
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        record["error"] = str(exc)
        return record

    record["http_status"] = status
    record["final_url"] = final_url
    record["content_type"] = content_type
    if status is not None and 200 <= status < 300:
        record["resolve_status"] = "ok"
    else:
        record["resolve_status"] = "failed"
        record["error"] = f"Unexpected HTTP status: {status}"

    if final_url:
        try:
            record.update(normalize_url_parts(final_url))
        except ValueError as exc:
            record["resolve_status"] = "failed"
            record["error"] = str(exc)

    if body and (
        any(m in content_type.lower() for m in HTML_MIME_TYPES)
        or (not content_type and b"<title" in body.lower())
    ):
        text_sample = decode_text(body, detect_charset(charset, body))
        parser = HTMLContentExtractor(final_url or raw_url, strip_chrome=False)
        parser.feed(text_sample)
        parser.close()
        title, author, published_at = extract_html_metadata(parser)
        record["title"] = title
        record["author"] = author
        record["published_at"] = published_at

    return record


def resolve_batch(urls: list[str], timeout: float, concurrency: int) -> dict[str, Any]:
    records: list[dict[str, Any]] = []
    if urls:
        workers = min(concurrency, len(urls))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            records = list(pool.map(lambda u: resolve_one(u, timeout), urls))

    grouped: dict[str, list[dict[str, Any]]] = {}
    group_order: list[str] = []
    for rec in records:
        key = rec.get("url_key") or rec["raw_url"]
        if key not in grouped:
            grouped[key] = []
            group_order.append(key)
        grouped[key].append(rec)

    url_groups: list[dict[str, Any]] = []
    for key in group_order:
        items = grouped[key]
        raw_urls: list[str] = []
        for item in items:
            if item["raw_url"] not in raw_urls:
                raw_urls.append(item["raw_url"])

        ok_items = [i for i in items if i["resolve_status"] == "ok"]
        blocked_items = [i for i in items if i["resolve_status"] == "blocked"]
        if ok_items:
            group_status = "ok"
            candidates = ok_items
        elif blocked_items:
            group_status = "blocked"
            candidates = blocked_items
        else:
            group_status = "failed"
            candidates = items

        https_candidates = [
            c for c in candidates if (c.get("clean_url") or "").startswith("https://")
        ]
        chosen = https_candidates[0] if https_candidates else candidates[0]
        preferred_url = chosen.get("clean_url") or chosen.get("final_url") or chosen["raw_url"]
        title = next((i["title"] for i in items if i.get("title")), None)
        author = next((i["author"] for i in items if i.get("author")), None)
        published_at = next((i["published_at"] for i in items if i.get("published_at")), None)

        url_groups.append(
            {
                "url_key": key,
                "preferred_url": preferred_url,
                "domain": chosen.get("domain"),
                "raw_urls": raw_urls,
                "http_status": chosen.get("http_status"),
                "content_type": chosen.get("content_type"),
                "resolve_status": group_status,
                "title": title,
                "author": author,
                "published_at": published_at,
            }
        )

    return {
        "mode": "resolve",
        "resolved_at": utc_now_iso(),
        "stats": {
            "input_urls": len(records),
            "unique_groups": len(url_groups),
            "ok": sum(1 for r in records if r["resolve_status"] == "ok"),
            "blocked": sum(1 for r in records if r["resolve_status"] == "blocked"),
            "failed": sum(1 for r in records if r["resolve_status"] == "failed"),
        },
        "url_groups": url_groups,
        "records": records,
    }


def _load_page(
    requested_url: str, timeout: float
) -> tuple[dict[str, Any], str, list[tuple[int, int, int]], list[dict[str, str]], bool, int]:
    """Fetch and extract full page text (HTML, plain text, or PDF), page spans, and HTML links.

    Returns (meta_result, clean_text, page_spans, links, raw_truncated, raw_limit_bytes).
    If loading fails or is blocked, meta_result['reading_status'] is 'failed' or 'blocked'.
    """
    result: dict[str, Any] = {
        "requested_url": requested_url,
        "final_url": None,
        "clean_url": None,
        "url_key": None,
        "read_at": utc_now_iso(),
        "http_status": None,
        "content_type": None,
        "reading_status": "failed",
        "read_limit": "",
        "title": None,
        "author": None,
        "published_at": None,
        "canonical_url": None,
        "char_count": 0,
    }
    try:
        validate_url(requested_url)
    except ValueError as exc:
        result["read_limit"] = str(exc)
        return result, "", [], [], False, MAX_FETCH_RAW_BYTES

    opener = build_opener()
    req = make_request(requested_url, "GET")
    try:
        with opener.open(req, timeout=timeout) as resp:
            status = getattr(resp, "status", None) or resp.getcode()
            final_url = resp.geturl()
            content_type = resp.headers.get("Content-Type", "")
            charset = resp.headers.get_content_charset()
            encoding = resp.headers.get("Content-Encoding", "")
            mime_hint = content_type.split(";")[0].strip().lower()
            is_pdf_hint = mime_hint in PDF_MIME_TYPES or (
                urlsplit(final_url or requested_url).path.lower().endswith(".pdf")
            )
            byte_limit = MAX_PDF_RAW_BYTES if is_pdf_hint else MAX_FETCH_RAW_BYTES
            raw_chunk = resp.read(byte_limit + 1)
    except urllib.error.HTTPError as exc:
        err_url = exc.geturl() or requested_url
        result["http_status"] = exc.code
        result["final_url"] = err_url
        result["content_type"] = exc.headers.get("Content-Type", "") if exc.headers else None
        result["reading_status"] = "blocked" if exc.code in BLOCKED_HTTP_CODES else "failed"
        result["read_limit"] = f"HTTP {exc.code}: {exc.reason}"
        try:
            norm = normalize_url_parts(err_url)
            result["clean_url"] = norm["clean_url"]
            result["url_key"] = norm["url_key"]
        except ValueError:
            pass
        return result, "", [], [], False, MAX_FETCH_RAW_BYTES
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        result["read_limit"] = str(exc)
        return result, "", [], [], False, MAX_FETCH_RAW_BYTES

    result["read_at"] = utc_now_iso()
    result["http_status"] = status
    result["final_url"] = final_url
    result["content_type"] = content_type
    if final_url:
        try:
            norm = normalize_url_parts(final_url)
            result["clean_url"] = norm["clean_url"]
            result["url_key"] = norm["url_key"]
        except ValueError:
            pass

    raw_truncated = len(raw_chunk) > byte_limit
    raw_bytes = decompress_body(raw_chunk[:byte_limit], encoding)
    mime = content_type.split(";")[0].strip().lower()

    is_pdf = mime in PDF_MIME_TYPES or raw_bytes[:5] == b"%PDF-"
    is_html = (not is_pdf) and (
        mime in HTML_MIME_TYPES
        or (not mime and bool(re.search(rb"<!doctype\s+html|<html[\s>]", raw_bytes[:1024], re.I)))
    )
    is_text = (not is_pdf) and (mime in TEXT_MIME_TYPES or (mime.startswith("text/") and not is_html))

    if is_pdf:
        if raw_truncated:
            result["reading_status"] = "blocked"
            result["read_limit"] = (
                f"PDF exceeded {MAX_PDF_RAW_BYTES} bytes limit; download and inspect locally"
            )
            return result, "", [], [], True, byte_limit
        clean_text, page_spans, pdf_meta, pdf_err = extract_pdf_content(raw_bytes)
        result["title"] = pdf_meta.get("title")
        result["author"] = pdf_meta.get("author")
        result["published_at"] = pdf_meta.get("published_at")
        if pdf_err:
            result["reading_status"] = "blocked"
            result["read_limit"] = pdf_err
            return result, "", [], [], False, byte_limit
        result["char_count"] = len(clean_text)
        result["reading_status"] = "full"
        result["read_limit"] = "Full extracted PDF text"
        return result, clean_text, page_spans, [], False, byte_limit

    if not is_html and not is_text:
        result["reading_status"] = "blocked"
        result["read_limit"] = (
            f"Unsupported binary content-type: {content_type or 'unknown'}"
        )
        return result, "", [], [], raw_truncated, byte_limit

    detected_charset = detect_charset(charset, raw_bytes)
    decoded = decode_text(raw_bytes, detected_charset)

    links: list[dict[str, str]] = []
    if is_text:
        clean_text = decoded.replace("\r\n", "\n").replace("\r", "\n").strip()
    else:
        parser = HTMLContentExtractor(final_url or requested_url, strip_chrome=True)
        parser.feed(decoded)
        parser.close()

        article_text = parser.extracted_article_text()
        main_text = parser.extracted_main_text()
        body_text = parser.extracted_text()
        if len(article_text) >= 200 and (
            len(main_text) < 200 or len(article_text) >= 0.3 * len(main_text)
        ):
            clean_text = article_text
        elif len(main_text) >= 200:
            clean_text = main_text
        elif len(body_text) >= 200:
            clean_text = body_text
        else:
            fallback_parser = HTMLContentExtractor(final_url or requested_url, strip_chrome=False)
            fallback_parser.feed(decoded)
            fallback_parser.close()
            fallback_text = fallback_parser.extracted_text()
            clean_text = fallback_text if len(fallback_text) > len(body_text) else body_text

        links = parser.extracted_links()
        if not links:
            fb_links_parser = HTMLContentExtractor(final_url or requested_url, strip_chrome=False)
            fb_links_parser.feed(decoded)
            fb_links_parser.close()
            links = fb_links_parser.extracted_links()

        title, author, published_at = extract_html_metadata(parser)
        result["title"] = title
        result["author"] = author
        result["published_at"] = published_at
        result["canonical_url"] = parser.canonical_url

        probe = f"{title or ''}\n{clean_text[:2000]}".lower()
        if any(marker in probe for marker in BOT_WALL_MARKERS) and len(clean_text) < 1500:
            result["reading_status"] = "blocked"
            result["read_limit"] = "Bot protection / CAPTCHA / access gate detected"
            return result, "", [], [], raw_truncated, byte_limit

        raw_lower = decoded[:40000].lower()
        if (
            len(clean_text) < 150
            and len(raw_bytes) > 4000
            and any(marker in raw_lower for marker in JS_SHELL_MARKERS)
        ):
            result["reading_status"] = "blocked"
            result["read_limit"] = (
                "JS-rendered or empty DOM after HTTP fetch; use browser or alternative source"
            )
            return result, "", [], [], raw_truncated, byte_limit

    result["char_count"] = len(clean_text)
    result["reading_status"] = "partial" if raw_truncated else "full"
    result["read_limit"] = (
        f"Raw HTTP response exceeded {byte_limit} bytes limit"
        if raw_truncated
        else "Full extracted page text"
    )
    return result, clean_text, [], links, raw_truncated, byte_limit


def _compact_page_result(result: dict[str, Any]) -> dict[str, Any]:
    """Drop redundant URL/null fields while keeping final_url, published_at, and reading_status."""
    final_url = result.get("final_url")
    if final_url:
        if result.get("requested_url") == final_url:
            result.pop("requested_url", None)
        if result.get("clean_url") in (None, final_url):
            result.pop("clean_url", None)
        if result.get("canonical_url") in (None, final_url):
            result.pop("canonical_url", None)
    else:
        for k in ("clean_url", "canonical_url"):
            if result.get(k) is None:
                result.pop(k, None)
    result.pop("url_key", None)
    if result.get("author") is None:
        result.pop("author", None)
    return result


def fetch_one(
    requested_url: str, timeout: float, max_chars: int, offset: int = 0
) -> dict[str, Any]:
    result, clean_text, _, _, raw_truncated, byte_limit = _load_page(requested_url, timeout)
    result["offset"] = offset
    result["next_offset"] = None
    result["text"] = ""
    if result["reading_status"] in {"failed", "blocked"}:
        return _compact_page_result(result)

    char_count = len(clean_text)
    start = max(0, min(offset, char_count))
    end = min(char_count, start + max_chars)
    result["text"] = clean_text[start:end]
    result["offset"] = start
    if end < char_count:
        result["next_offset"] = end

    if start > 0 or end < char_count:
        result["reading_status"] = "partial"
        if start == 0:
            result["read_limit"] = (
                f"Truncated to {end} of {char_count} extracted characters"
            )
        else:
            result["read_limit"] = (
                f"Slice {start}..{end} of {char_count} extracted characters"
            )
    elif raw_truncated:
        result["reading_status"] = "partial"
        result["read_limit"] = f"Raw HTTP response exceeded {byte_limit} bytes limit"
    else:
        result["reading_status"] = "full"
        result["read_limit"] = result["read_limit"] or "Full extracted page text"

    return _compact_page_result(result)


def fetch_batch(
    urls: list[str], timeout: float, concurrency: int, max_chars: int, offset: int = 0
) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    if urls:
        workers = min(concurrency, len(urls))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(lambda u: fetch_one(u, timeout, max_chars, offset), urls))
    return {
        "mode": "fetch",
        "fetched_at": utc_now_iso(),
        "results": results,
    }


def _page_for_offset(page_spans: list[tuple[int, int, int]], pos: int) -> int | None:
    for page_num, start, end in page_spans:
        if start <= pos <= end:
            return page_num
    return None


def find_one(
    requested_url: str,
    pattern: str,
    timeout: float,
    context_chars: int = 400,
    max_matches: int = 12,
    use_regex: bool = False,
) -> dict[str, Any]:
    result, clean_text, page_spans, _, _, _ = _load_page(requested_url, timeout)
    result["pattern"] = pattern
    result["match_count"] = 0
    result["matches"] = []
    if result["reading_status"] in {"failed", "blocked"}:
        return result

    try:
        regex = (
            re.compile(pattern, re.IGNORECASE | re.MULTILINE)
            if use_regex
            else re.compile(re.escape(pattern), re.IGNORECASE)
        )
    except re.error as exc:
        result["reading_status"] = "failed"
        result["read_limit"] = f"Invalid regex pattern: {exc}"
        return result

    all_matches = list(regex.finditer(clean_text))
    result["match_count"] = len(all_matches)
    selected: list[dict[str, Any]] = []
    last_end = -1
    for m in all_matches:
        if len(selected) >= max_matches:
            break
        if m.start() < last_end:
            continue
        start = max(0, m.start() - context_chars)
        end = min(len(clean_text), m.end() + context_chars)
        snippet = clean_text[start:end].strip()
        selected.append(
            {
                "index": len(selected) + 1,
                "char_offset": m.start(),
                "page": _page_for_offset(page_spans, m.start()) if page_spans else None,
                "matched": m.group(0),
                "snippet": snippet,
            }
        )
        last_end = end
    result["matches"] = selected
    return _compact_page_result(result)


def find_batch(
    urls: list[str],
    pattern: str,
    timeout: float,
    concurrency: int,
    context_chars: int = 400,
    max_matches: int = 12,
    use_regex: bool = False,
) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    if urls:
        workers = min(concurrency, len(urls))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(
                pool.map(
                    lambda u: find_one(u, pattern, timeout, context_chars, max_matches, use_regex),
                    urls,
                )
            )
    return {
        "mode": "find",
        "pattern": pattern,
        "fetched_at": utc_now_iso(),
        "results": results,
    }


def links_one(
    requested_url: str,
    timeout: float,
    same_domain: bool = False,
    link_filter: str | None = None,
    max_links: int = 50,
) -> dict[str, Any]:
    result, _, _, links, _, _ = _load_page(requested_url, timeout)
    result["total_links"] = 0
    result["links"] = []
    if result["reading_status"] in {"failed", "blocked"}:
        return result

    page_domain = None
    if result.get("final_url"):
        try:
            page_domain = normalize_url_parts(result["final_url"])["domain"]
        except ValueError:
            page_domain = None

    filtered: list[dict[str, Any]] = []
    lf = link_filter.lower() if link_filter else None
    for item in links:
        if same_domain and page_domain:
            d = item["domain"]
            if d != page_domain and not d.endswith(f".{page_domain}"):
                continue
        if lf and lf not in item["text"].lower() and lf not in item["url"].lower():
            continue
        filtered.append(item)

    result["total_links"] = len(filtered)
    result["links"] = [
        {"id": idx, **item} for idx, item in enumerate(filtered[:max_links], start=1)
    ]
    return _compact_page_result(result)


def links_batch(
    urls: list[str],
    timeout: float,
    concurrency: int,
    same_domain: bool = False,
    link_filter: str | None = None,
    max_links: int = 50,
) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    if urls:
        workers = min(concurrency, len(urls))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(
                pool.map(
                    lambda u: links_one(u, timeout, same_domain, link_filter, max_links),
                    urls,
                )
            )
    return {
        "mode": "links",
        "fetched_at": utc_now_iso(),
        "results": results,
    }


def parse_url_text_input(text: str) -> list[str]:
    stripped = text.strip()
    if not stripped:
        return []
    try:
        parsed = json.loads(stripped)
        if isinstance(parsed, list):
            return [item.strip() for item in parsed if isinstance(item, str) and item.strip()]
        if isinstance(parsed, dict) and isinstance(parsed.get("urls"), list):
            return [
                item.strip()
                for item in parsed["urls"]
                if isinstance(item, str) and item.strip()
            ]
    except json.JSONDecodeError:
        pass
    return [line.strip() for line in stripped.splitlines() if line.strip()]


def load_urls(cli_urls: list[str], input_path: str | None) -> list[str]:
    if cli_urls:
        return [u.strip() for u in cli_urls if u.strip()]
    if input_path:
        raw = Path(input_path).read_text(encoding="utf-8-sig")
        return parse_url_text_input(raw)
    if not sys.stdin.isatty():
        raw = sys.stdin.read()
        return parse_url_text_input(raw)
    return []


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--resolve",
        action="store_true",
        help="Resolve HTTP redirects (including grounding redirects), group duplicates, and capture HTML titles and publication dates.",
    )
    parser.add_argument(
        "--fetch",
        action="store_true",
        help="Fetch selected URLs (HTML, text, or PDF) and extract clean text, metadata, and reading_status. May be combined with --find to search inside fetched pages.",
    )
    parser.add_argument(
        "--find",
        metavar="PATTERN",
        help="Search inside full extracted page/PDF text for PATTERN and return matching snippets with context.",
    )
    parser.add_argument(
        "--links",
        action="store_true",
        help="Extract clean deduplicated absolute links from HTML pages (click/navigation analog).",
    )
    parser.add_argument("urls", nargs="*", help="HTTP/HTTPS URLs to process.")
    parser.add_argument(
        "--input",
        help="Optional UTF-8 file containing a JSON array, {'urls': [...]}, or newline-delimited URLs.",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="Optional UTF-8 output file path to write full JSON (prints a compact status summary to stdout).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=None,
        help="Per-request timeout in seconds (default: 10.0 for --resolve, 15.0 for --fetch/--find/--links).",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=None,
        help="Max worker threads 1..12 (default: 6 for --resolve, 4 for --fetch/--find/--links).",
    )
    parser.add_argument(
        "--max-chars",
        type=int,
        default=None,
        help="Max extracted characters per page in --fetch mode (default: 12000 for 1 URL, or 14000/N min 2500 for multi-URL batches to avoid stdout truncation).",
    )
    parser.add_argument(
        "--offset",
        type=int,
        default=0,
        help="Starting character offset in --fetch mode for paginating long pages (default: 0).",
    )
    parser.add_argument(
        "--context-chars",
        type=int,
        default=400,
        help="Characters of surrounding context before and after each match in --find mode (default: 400).",
    )
    parser.add_argument(
        "--max-matches",
        type=int,
        default=12,
        help="Maximum non-overlapping match snippets per URL in --find mode (default: 12).",
    )
    parser.add_argument(
        "--regex",
        action="store_true",
        help="Interpret --find PATTERN as a regular expression instead of a literal substring.",
    )
    parser.add_argument(
        "--same-domain",
        action="store_true",
        help="Keep only links on the same domain in --links mode.",
    )
    parser.add_argument(
        "--link-filter",
        default=None,
        help="Case-insensitive substring filter on link text or URL in --links mode.",
    )
    parser.add_argument(
        "--max-links",
        type=int,
        default=50,
        help="Maximum links returned per page in --links mode (default: 50).",
    )
    parser.add_argument("--pretty", action="store_true", help="Indent JSON output.")
    args = parser.parse_args(argv)

    active_exclusive = [
        flag
        for flag, enabled in (
            ("--resolve", args.resolve),
            ("--links", args.links),
            ("--fetch/--find", bool(args.fetch or args.find is not None)),
        )
        if enabled
    ]
    if not active_exclusive:
        parser.error("one of --resolve, --fetch, --find, or --links is required")
    if len(active_exclusive) > 1:
        parser.error(f"incompatible modes: {', '.join(active_exclusive)}")
    return args


def _default_fetch_max_chars(url_count: int) -> int:
    if url_count <= 1:
        return 12000
    return max(2500, 14000 // url_count)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        urls = load_urls(args.urls, args.input)
    except (OSError, UnicodeError) as exc:
        print(
            json.dumps({"error": "input_read_failed", "message": str(exc)}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 2

    if args.resolve:
        timeout = args.timeout if args.timeout is not None else 10.0
        concurrency = max(1, min(12, args.concurrency if args.concurrency is not None else 6))
        payload = resolve_batch(urls, timeout=timeout, concurrency=concurrency)
    elif args.find is not None:
        timeout = args.timeout if args.timeout is not None else 15.0
        concurrency = max(1, min(12, args.concurrency if args.concurrency is not None else 4))
        context_chars = max(50, args.context_chars)
        max_matches = max(1, args.max_matches)
        payload = find_batch(
            urls,
            pattern=args.find,
            timeout=timeout,
            concurrency=concurrency,
            context_chars=context_chars,
            max_matches=max_matches,
            use_regex=args.regex,
        )
    elif args.fetch:
        timeout = args.timeout if args.timeout is not None else 15.0
        concurrency = max(1, min(12, args.concurrency if args.concurrency is not None else 4))
        max_chars = (
            max(1, args.max_chars)
            if args.max_chars is not None
            else _default_fetch_max_chars(len(urls))
        )
        offset = max(0, args.offset)
        payload = fetch_batch(
            urls, timeout=timeout, concurrency=concurrency, max_chars=max_chars, offset=offset
        )
    else:
        timeout = args.timeout if args.timeout is not None else 15.0
        concurrency = max(1, min(12, args.concurrency if args.concurrency is not None else 4))
        max_links = max(1, args.max_links)
        payload = links_batch(
            urls,
            timeout=timeout,
            concurrency=concurrency,
            same_domain=args.same_domain,
            link_filter=args.link_filter,
            max_links=max_links,
        )

    serialized = json.dumps(
        payload,
        ensure_ascii=False,
        indent=2 if args.pretty else None,
        separators=None if args.pretty else (",", ":"),
    )
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(serialized + "\n", encoding="utf-8")
        count = len(payload.get("results") or payload.get("url_groups") or [])
        print(
            json.dumps(
                {
                    "mode": payload.get("mode"),
                    "output_path": str(out_path.resolve()),
                    "result_count": count,
                    "bytes": len(serialized.encode("utf-8")),
                },
                ensure_ascii=False,
                separators=(",", ":"),
            )
        )
        return 0

    print(serialized)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
