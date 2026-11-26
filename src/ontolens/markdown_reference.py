"""Render reusable ontology sections and assemble a publishable Markdown document."""

from collections import Counter, defaultdict
from hashlib import sha256
from html import escape
import re
from urllib.parse import quote, urlsplit

from .content import EditorialContent, UI_TEXT
from .model import OntologyDoc, Value


GROUPS = (
    ("classes", "Classes"), ("object_properties", "Object properties"),
    ("datatype_properties", "Datatype properties"), ("annotation_properties", "Annotation properties"),
    ("rdf_properties", "RDF properties"),
)


def _text(value: str) -> str:
    # A literal must remain text even inside a GFM table or link caption.
    value = escape(" ".join(value.split()), quote=False)
    return re.sub(r"[\\`*\[\]|~]|(?<!\w)_|_(?!\w)", lambda m: f"&#{ord(m[0])};", value)


def _link(label: str, href: str | None, *, local: bool = False) -> str:
    label = _text(label)
    if not href:
        return label
    try:
        scheme = urlsplit(href).scheme.lower()
    except ValueError:
        return label
    if scheme not in {"https", "http", "mailto", "urn"} and not (
        local and not scheme and href.startswith(("#", "downloads/", "img/"))
    ):
        return label
    return f"[{label}]({quote(href, safe='/:?#%&=,;@+!$-._~')})"


SLOTS = {"namespaces": "prefixes", "used": "used-ontologies", "graph": "visualization", "quality": "quality-report"}


def render_markdown(doc: OntologyDoc, *, quality_report: bool = False, graph: str | None = None,
                    content: EditorialContent | None = None, language: str = "en") -> str:
    groups = [(key, title, getattr(doc, key)) for key, title in GROUPS if getattr(doc, key)]
    # Unlike translated titles, identifiers must not change with the label language.
    anchors = {}
    by_uri = {}
    properties = {}
    reverse = defaultdict(list)

    def endpoints(value):
        if value.href:
            yield value.href
        for member in value.union_members:
            yield from endpoints(member)

    for key, _, terms in groups:
        candidates = {term.uri: re.sub(r"[^a-z0-9_-]+", "-", term.uri.rstrip("/").rsplit("#", 1)[-1].rsplit("/", 1)[-1].lower()).strip("-") or "term" for term in terms}
        counts = Counter(candidates.values())
        for term in terms:
            slug = candidates[term.uri]
            if counts[slug] > 1:
                slug += "-" + sha256(term.uri.encode()).hexdigest()[:12]
            target = f"term-{key.replace('_', '-')}-{slug}"
            anchors[key, term.uri] = target
            by_uri.setdefault(term.uri, target)
            if key != "classes":
                properties.setdefault(term.uri, target)
                for field in ("domains", "ranges"):
                    for value in getattr(term, field):
                        for uri in endpoints(value):
                            reverse[uri, field].append((term.curie, target))

    def value_md(value: Value, lookup=None) -> str:
        if value.union_members:
            return "unionOf (" + ", ".join(value_md(v) for v in value.union_members) + ")"
        target = (by_uri if lookup is None else lookup).get(value.href)
        text = _link(value.text, "#" + target if target else value.href, local=bool(target))
        return text + (f" ({_text(value.lang)})" if value.lang else "")

    ui = UI_TEXT.get(((content.language if content else None) or language).split("-")[0].lower(), UI_TEXT["en"])
    sections = {}
    lines = []

    def section(key, title, *, term_group=False):
        nonlocal lines
        slot = SLOTS.get(key, key)
        anchor = slot if content else f"ref-{key}"
        title = ui[slot] if content else title
        level = 3 if content and term_group else 2
        lines = [f'<a name="{anchor}"></a>', "", "#" * level + " " + title, ""]
        sections[slot] = (title, anchor, lines)

    def table(rows):
        lines.extend(["| Field | Value |", "| --- | --- |", *(f"| {label} | {value} |" for label, value in rows if value), ""])

    section("metadata", "Ontology metadata")
    rows = [("Ontology IRI", _link(doc.uri, doc.uri))] if doc.uri else []
    for label, agents in (("Creator", doc.creators), ("Contributor", doc.contributors)):
        for agent in agents:
            fields = [_link(agent.name, agent.identifier), _text(agent.affiliation or "")]
            if agent.email:
                email = agent.email.removeprefix("mailto:")
                fields.append(_link(email, "mailto:" + email))
            rows.append((label, ", ".join(filter(None, fields))))
    rows.extend((_text(item.label), "<br>".join(value_md(v) for v in item.values)) for item in doc.metadata)
    if rows:
        table(rows)
    else:
        lines.extend(["No ontology metadata declared.", ""])
    if doc.hero_figures:
        section("figures", "Figures")
        for figure in doc.hero_figures:
            src = quote(figure.src, safe="/") if figure.src.startswith("img/") else figure.src
            lines.extend(["!" + _link(figure.alt or figure.title, src, local=True), "", _text(figure.title), ""])
    if graph:
        section("graph", "Ontology graph")
        lines.extend(["!" + _link("Ontology graph", graph, local=True), ""])
    if groups:
        section("overview", "Overview")
        for key, title, terms in groups:
            lines.extend([f"**{title} ({len(terms)})**", "", ", ".join(_link(term.curie, "#" + anchors[key, term.uri], local=True) for term in terms), ""])

    for key, title, terms in groups:
        section(key.replace("_", "-"), title, term_group=True)
        for term in terms:
            lines.extend([f'<a name="{anchors[key, term.uri]}"></a>', "", ("#### " if content else "### ") + _text(term.title), ""])
            rows = [("Identifier", _text(term.curie)), ("IRI", _link(term.uri, term.uri)),
                    ("Types", ", ".join(map(_text, term.types)))]
            enumerations = []
            for field, label in (("labels", "Labels"), ("parents", "Subclass of"), ("subproperties", "Subproperty of"),
                                 ("domains", "Domain"), ("ranges", "Range"), ("equivalents", "Equivalent to"),
                                 ("inverses", "Inverse of"), ("instances", "Instances")):
                values = []
                for value in getattr(term, field):
                    if value.one_of_values:
                        enumerations.append((label, value.one_of_values))
                        values.append(f"oneOf ({len(value.one_of_values)} values, listed below)")
                    else:
                        lookup = properties if field in ("inverses", "subproperties") or (field == "equivalents" and key != "classes") else None
                        values.append(value_md(value, lookup))
                rows.append((label, "<br>".join(values)))
            if key == "classes":
                for field, label in (("domains", "Domain of"), ("ranges", "Range of")):
                    rows.append((label, ", ".join(_link(name, "#" + target, local=True) for name, target in dict.fromkeys(reverse[term.uri, field]))))
            rows.extend((_text(a.label), "<br>".join(value_md(v) for v in a.values)) for a in term.other_annotations)
            table(rows)
            for comment in term.comments:
                lines.extend([value_md(comment), ""])
            if term.restrictions:
                lines.extend(["**Restrictions**", ""])
                for r in term.restrictions:
                    parts = [value_md(r.property, properties), _text(r.constraint), _text(r.value or ""), value_md(r.filler) if r.filler else ""]
                    lines.append("- " + " ".join(filter(None, parts)))
                lines.append("")
            for label, items in enumerations:
                lines.extend([f"**{label}: oneOf**", "", *["- " + _text(item) for item in items], ""])
    if doc.prefixes:
        section("namespaces", "Namespace prefixes")
        lines.extend(["| Prefix | Namespace |", "| --- | --- |", *(f"| {_text(p)} | {_link(uri, uri)} |" for p, uri in doc.prefixes), ""])
    if doc.used_ontologies:
        section("used", "Used ontologies")
        lines.extend([f"- {_link(o.label, o.uri)}: {_text(o.relation)}" for o in doc.used_ontologies] + [""])
    if doc.downloads:
        section("downloads", "Downloads")
        lines.extend(["- " + _link(d.label, d.href, local=True) for d in doc.downloads] + [""])
    if quality_report:
        section("quality", "Quality report")
        lines.extend([f"{doc.quality.issue_count} notices.", ""])
        for group in doc.quality.sections:
            if group.issues:
                lines.extend(["### " + _text(group.title), "", *["- " + value_md(Value(i.message, href=i.href)) for i in group.issues], ""])
    header = ["# " + _text(content.title if content and content.title else doc.title), ""]
    description = content.description if content and content.description else doc.description
    if description:
        header.extend([_text(description), ""])
    if content:
        from .markdown_chapters import compose_chapters
        targets = {term.anchor: anchors[key, term.uri] for key, _, terms in groups for term in terms}
        entries, body = compose_chapters(content, sections, [key.replace("_", "-") for key, _, _ in groups], targets, ui)
    else:
        entries = [(0, title, anchor) for title, anchor, _ in sections.values()]
        body = [line for _, _, section_lines in sections.values() for line in section_lines]
    toc = ["## " + (ui["toc"] if content else "Contents"), ""]
    toc.extend("    " * depth + "- " + _link(title, "#" + anchor, local=True) for depth, title, anchor in entries)
    return "\n".join(header + toc + [""] + body).rstrip() + "\n"
