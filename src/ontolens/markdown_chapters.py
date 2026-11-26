"""Compose a GFM snapshot from the same ordered editorial blocks as combined HTML."""
from html import escape
import re
from urllib.parse import quote

from bs4 import BeautifulSoup
from markdownify import MarkdownConverter

from .content import EditorialContent


class ChapterConverter(MarkdownConverter):
    def convert_hN(self, n, el, text, parent_tags):
        heading = super().convert_hN(min(6, n + 1), el, text, parent_tags)
        return (f'\n\n<a name="{escape(el["id"], quote=True)}"></a>' if el.get("id") else "") + heading

    def convert_pre(self, el, text, parent_tags):
        code = el.get_text().removesuffix("\n")
        classes = el.code.get("class", []) if el.code else []
        lang = next((c[9:] for c in classes if re.fullmatch(r"language-[\w.+#-]+", c)), "")
        fence = "`" * max([3, *(len(run) + 1 for run in re.findall(r"`+", code))])
        return f"\n\n{fence}{lang}\n{code}\n{fence}\n\n"

    def convert_div(self, el, text, parent_tags):
        # Keep footnote IDs and backlinks, for which GFM has no inline equivalent.
        if "footnote" in el.get("class", []):
            return "\n\n" + str(el) + "\n\n"
        return super().convert_div(el, text, parent_tags)

    def convert_sup(self, el, text, parent_tags):
        return str(el)

    def convert_a(self, el, text, parent_tags):
        if not text and (anchor := el.get("id") or el.get("name")):
            return f'<a name="{escape(anchor, quote=True)}"></a>'
        return super().convert_a(el, text, parent_tags)


def compose_chapters(content: EditorialContent, sections: dict, groups: list[str],
                     term_targets: dict[str, str], ui: dict[str, str]) -> tuple[list[tuple[int, str, str]], list[str]]:
    toc, body = [], []
    converter = ChapterConverter(heading_style="ATX", bullets="-", escape_misc=True,
                                 keep_inline_images_in=["a", "td", "th", "h1", "h2", "h3"])
    fragments = {i: BeautifulSoup(block.value, "html.parser") for i, block in enumerate(content.blocks) if block.kind == "html"}
    # A narrative heading can have the same slug as a generated Markdown term.
    used = set(term_targets.values()) | set(sections) | {"cross-reference"}
    targets = {**term_targets, "agents": "metadata"}
    for fragment in fragments.values():
        for heading in fragment.select("h1[id], h2[id], h3[id], h4[id], h5[id], h6[id]"):
            original = heading["id"]
            anchor = original
            while anchor in used:
                anchor = "content-" + anchor
            heading["id"] = targets[original] = anchor
            used.add(anchor)

    def entry(title, anchor, indent=0):
        depth = min(indent, toc[-1][0] + 1) if toc else 0
        toc.append((depth, title, anchor))

    for index, block in enumerate(content.blocks):
        if block.kind == "html":
            fragment = fragments[index]
            for h in fragment.select("h1[id], h2[id], h3[id]"):
                entry(h.get_text(" ", strip=True), h["id"], int(h.name[1]) - 1)
            for tag in fragment.select("a[href], img[src]"):
                attr = "href" if tag.name == "a" else "src"
                url = tag[attr]
                if url.startswith("#") and url[1:] in targets:
                    url = "#" + targets[url[1:]]
                tag[attr] = quote(url, safe="/:#?%&=,;@+!$-._~")
            body.extend([converter.convert_soup(fragment).strip(), ""])
        elif block.value == "cross-reference":
            entry(ui["cross-reference"], "cross-reference")
            body.extend(['<a name="cross-reference"></a>', "", "## " + ui["cross-reference"], ""])
            for group in groups:
                title, anchor, lines = sections[group]
                entry(title, anchor, 1)
                body.extend(lines)
        elif block.value in sections:
            title, anchor, lines = sections[block.value]
            entry(title, anchor)
            body.extend(lines)
    return toc, body
