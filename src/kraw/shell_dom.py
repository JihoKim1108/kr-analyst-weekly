"""Header/footer DOM skeleton of a research-ui v1 page (RV-16).

skeleton(html) returns the shared shell as a list of (depth, tag, attrs): the whole site header
(page-state attributes such as aria-current removed) and the footer frame down to its section
headings. Page-specific footer content (sources, disclaimer, generation info) is not part of it.
"""
from __future__ import annotations

from html.parser import HTMLParser

KEEP = ("id", "class", "href", "type", "aria-label", "aria-labelledby", "data-s", "data-theme-toggle")
VOID = {"meta", "link", "img", "br", "hr", "input", "source", "wbr"}


class _Shell(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[tuple[int, str, tuple]] = []
        self.root: str | None = None
        self.depth = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if self.root is None and a.get("id") in ("site-header", "site-footer"):
            self.root, self.depth = a["id"], 0
        if self.root is None:
            return
        keep = self.root == "site-header" or self.depth <= 2 or (tag == "h2" and self.depth == 3)
        if keep:
            self.out.append((self.depth, tag, tuple((k, a[k] or "") for k in KEEP if k in a)))
        if tag not in VOID:
            self.depth += 1

    def handle_endtag(self, tag):
        if self.root is None or tag in VOID:
            return
        self.depth -= 1
        if self.depth == 0:
            self.root = None


def skeleton(html: str) -> list[tuple[int, str, tuple]]:
    p = _Shell()
    p.feed(html)
    return p.out


def fill_partials(header: str, footer: str) -> str:
    for tok in ("{{CUR_HOME}}", "{{CUR_PF}}", "{{CUR_INV}}", "{{CUR_APT}}", "{{SOURCES}}", "{{DISCLAIMER}}", "{{GENERATED}}"):
        header, footer = header.replace(tok, ""), footer.replace(tok, "<p>x</p>")
    return header + footer
