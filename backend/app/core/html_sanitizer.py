"""Allow-list sanitiser for rich-text fields (plan §6: stored XSS defence).

Admin-authored HTML is cleaned on the way *in*, so the database never holds script, event
handlers or javascript: URLs, and every consumer (public site, RSS, previews) is safe by
construction. Anything not explicitly allowed is dropped; the text inside dropped tags is kept
except for tags whose content is itself dangerous (script, style, ...).
"""

from __future__ import annotations

from html import escape
from html.parser import HTMLParser

ALLOWED_TAGS = frozenset(
    {
        "p", "br", "hr", "strong", "b", "em", "i", "u", "s", "code", "pre", "blockquote",
        "ul", "ol", "li", "h2", "h3", "h4", "a", "table", "thead", "tbody", "tr", "th", "td",
    }
)  # fmt: skip
VOID_TAGS = frozenset({"br", "hr"})
# Tags whose *contents* must disappear along with the tag.
DROP_CONTENT_TAGS = frozenset(
    {"script", "style", "iframe", "object", "embed", "noscript", "template", "svg", "math"}
)
SAFE_SCHEMES = ("http://", "https://", "mailto:", "tel:")


def _safe_href(value: str) -> str | None:
    href = value.strip()
    compact = "".join(href.split()).lower()  # "java\nscript:" tricks
    # Browsers treat "\\" like "/", so "/\\host" would leave the site.
    if compact.startswith(SAFE_SCHEMES) or (
        compact.startswith(("/", "#")) and not compact.replace("\\", "/").startswith("//")
    ):
        return href
    return None


class _Sanitizer(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.open_tags: list[str] = []
        self.skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in DROP_CONTENT_TAGS:
            self.skip_depth += 1
            return
        if self.skip_depth or tag not in ALLOWED_TAGS:
            return
        rendered = ""
        if tag == "a":
            href = next((v for k, v in attrs if k == "href" and v), None)
            safe = _safe_href(href) if href else None
            if safe:
                rendered = f' href="{escape(safe, quote=True)}" rel="noopener noreferrer nofollow"'
        self.out.append(f"<{tag}{rendered}>")
        if tag not in VOID_TAGS:
            self.open_tags.append(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in DROP_CONTENT_TAGS:
            self.skip_depth = max(0, self.skip_depth - 1)
            return
        if self.skip_depth or tag not in self.open_tags:
            return
        while self.open_tags:
            current = self.open_tags.pop()
            self.out.append(f"</{current}>")
            if current == tag:
                break

    def handle_data(self, data: str) -> None:
        if not self.skip_depth:
            self.out.append(escape(data, quote=False))

    def result(self) -> str:
        while self.open_tags:
            self.out.append(f"</{self.open_tags.pop()}>")
        return "".join(self.out)


def sanitize_html(value: str | None) -> str | None:
    if value is None:
        return None
    parser = _Sanitizer()
    parser.feed(value)
    parser.close()
    return parser.result()
