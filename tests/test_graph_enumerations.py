import os

import pytest
from bs4 import BeautifulSoup

from ontolens.pdf_export import PdfOptions, prepare_html
from ontolens.render import generate
from test_content import ONTOLOGY


@pytest.fixture
def enumeration_page(tmp_path):
    source = tmp_path / "enums.ttl"
    source.write_text(ONTOLOGY + """
ex:short a owl:DatatypeProperty ; rdfs:domain ex:Thing ;
    rdfs:range [ owl:oneOf ("A" "B" "C") ] .
ex:choice a rdf:Property ; rdfs:domain ex:Thing ;
    rdfs:range [ a rdfs:Datatype ; owl:oneOf ("A, B" "C" "<tag>" "D") ] .
ex:same a owl:DatatypeProperty ; rdfs:domain ex:Thing ;
    rdfs:range [ owl:oneOf ("A, B" "C" "<tag>" "D") ] .
ex:other a rdf:Property ; rdfs:domain ex:Thing ;
    rdfs:range [ a rdfs:Datatype ; owl:oneOf ("A, B" "C" "<tag>" "E") ] .
""", encoding="utf-8")
    return generate(source, tmp_path / "enums.html")


def test_compact_graph_only_and_distinct_lists(enumeration_page):
    printed, _, graph, _ = prepare_html(enumeration_page, PdfOptions(graph=True))
    literals = [n["data"] for n in graph["nodes"] if n["data"]["kind"] == "literal"]
    assert len(literals) == 3
    short, = [n for n in literals if "oneOfValues" not in n]
    assert short["label"] == "oneOf (A, B, C)"
    long = [n for n in literals if "oneOfValues" in n]
    assert {n["label"] for n in long} == {"oneOf (A, B, C, <tag>, ...)"}
    assert sorted(n["oneOfValues"] for n in long) == [["A, B", "C", "<tag>", end] for end in ("D", "E")]
    shared = next(n for n in long if n["oneOfValues"][-1] == "D")
    assert {e["data"]["edgeKind"] for e in graph["edges"] if e["data"]["target"] == shared["id"]} == {
        "rdf-property", "datatype-property"}
    for html in (enumeration_page.read_text(encoding="utf-8"), printed):
        text = BeautifulSoup(html, "html.parser").get_text()
        assert "oneOf (A, B, C, <tag>, D)" in text and "oneOf (A, B, C, <tag>, E)" in text


@pytest.mark.skipif(os.getenv("ONTOLENS_TEST_BROWSER") != "1", reason="Requires local Chromium/Playwright")
def test_click_opens_full_enumeration(enumeration_page):
    from playwright.sync_api import expect, sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.getenv("ONTOLENS_BROWSER_CHANNEL"))
        page = browser.new_page(viewport={"width": 1400, "height": 950})
        page.goto(enumeration_page.as_uri())
        canvas = page.locator("#ontology-graph")
        canvas.scroll_into_view_if_needed()
        position = canvas.evaluate("""el => {
          const cy = el._cyreg.cy;
          cy.fit(cy.elements(), 30);
          return cy.nodes().find(n => n.data("oneOfValues")?.at(-1) === "D").renderedPosition();
        }""")
        canvas.click(position=position)
        panel = page.locator("#datatype-inspector")
        expect(panel).to_be_visible()
        expect(panel.locator("li")).to_have_text(["A, B", "C", "<tag>", "D"])
        expect(panel.locator("h3")).to_have_text("oneOf · 4 values")
        canvas.evaluate("""el => el._cyreg.cy.edges("[edgeKind='datatype-property']").first().emit("tap")""")
        expect(panel.locator("h3")).to_have_text("1 datatype property")
        expect(panel.locator("li a")).to_have_count(1)
        panel.get_by_role("button", name="Close graph details").click()
        expect(panel).to_be_hidden()
        browser.close()
