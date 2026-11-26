from bs4 import BeautifulSoup

from ontolens.parser import load_ontology
from ontolens.pdf_export import PdfOptions, prepare_html
from ontolens.render import _visualization_data, generate


TTL = """
@prefix ex: <https://example.org/library#> .
@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
<https://example.org/library> a owl:Ontology .
ex:Book a rdfs:Class .
ex:Author a rdfs:Class .
ex:Code a rdfs:Datatype .
ex:author a rdf:Property ; rdfs:label "by" ; rdfs:domain ex:Book ; rdfs:range ex:Author .
ex:editor a rdf:Property ; rdfs:label "by" ; rdfs:domain ex:Book ; rdfs:range ex:Author .
ex:title a rdf:Property ; rdfs:domain ex:Book ; rdfs:range xsd:string .
ex:code a rdf:Property ; rdfs:domain ex:Book ; rdfs:range ex:Code .
ex:text a rdf:Property ; rdfs:domain ex:Book ; rdfs:range [ a rdfs:Datatype ; owl:unionOf (xsd:string rdf:langString) ] .
ex:any a rdf:Property ; rdfs:domain ex:Book ; rdfs:range [ owl:unionOf (ex:Author <urn:other:Class> rdfs:Literal ex:Author) ] .
ex:owlObject a rdf:Property, owl:ObjectProperty ; rdfs:domain ex:Book ; rdfs:range ex:Author .
ex:owlData a rdf:Property, owl:DatatypeProperty ; rdfs:domain ex:Book ; rdfs:range xsd:string .
ex:annotation a rdf:Property, owl:AnnotationProperty ; rdfs:domain ex:Book ; rdfs:range xsd:string .
ex:noDomain a rdf:Property ; rdfs:range xsd:string .
ex:noRange a rdf:Property ; rdfs:domain ex:Book .
ex:noEndpoints a rdf:Property .
ex:book1 a ex:Book ; ex:instanceOnly ex:person ; ex:literalOnly "a" ; ex:noEndpoints ex:person .
ex:person a ex:Author .
"""


def test_declared_rdf_properties_use_range_and_owl_precedence(tmp_path):
    source = tmp_path / 'library.ttl'
    source.write_text(TTL, encoding='utf-8')
    doc = load_ontology(source)
    for placeholders in (False, True):
        graph = _visualization_data(doc, show_missing_endpoints=placeholders)['elements']
        nodes = {n['data']['id']: n['data'] for n in graph['nodes']}
        edges = [e['data'] for e in graph['edges']]
        rdf = [e for e in edges if e['edgeKind'] == 'rdf-property']
        hrefs = [e['href'] for e in rdf]
        expected = ['#author', '#editor', '#title', '#code', '#text', '#any', '#any', '#any']
        assert sorted(hrefs) == sorted(expected + (['#noRange', '#noDomain'] if placeholders else []))
        assert len({e['id'] for e in edges}) == len(edges)
        for e in rdf:
            assert e['source'] in nodes and e['target'] in nodes
        assert [e['label'] for e in rdf if e['href'] in ('#author', '#editor')] == ['by', 'by']
        targets = {e['href']: nodes[e['target']] for e in rdf}
        assert targets['#author']['kind'] == 'class'
        assert targets['#code']['kind'] == targets['#title']['kind'] == 'literal'
        assert targets['#text']['label'] == 'unionOf (xsd:string, rdf:langString)'
        assert {nodes[e['target']]['kind'] for e in rdf if e['href'] == '#any'} == {'class', 'external-class', 'literal'}
        assert sum(e.get('href') == '#owlObject' for e in edges) == 1
        bundled = [p['href'] for e in edges for p in e.get('properties', [])]
        assert bundled == ['#owlData']
        assert all(e['edgeKind'] == 'rdf-property' or e.get('href') == '#owlObject' or 'properties' in e for e in edges)
        if placeholders:
            assert targets['#noRange']['kind'] == 'missing-endpoint'
            assert targets['#noDomain']['kind'] == 'literal'
            source_id = next(e['source'] for e in rdf if e['href'] == '#noDomain')
            assert nodes[source_id]['kind'] == 'missing-endpoint'


def test_rdf_property_legend_in_html_and_print(tmp_path):
    source = tmp_path / 'library.ttl'
    source.write_text(TTL, encoding='utf-8')
    page = generate(source, tmp_path / 'library.html')
    print_html, _, graph, _ = prepare_html(page, PdfOptions(graph=True))
    assert any(e['data']['edgeKind'] == 'rdf-property' for e in graph['edges'])
    for html in (page.read_text(encoding='utf-8'), print_html):
        key = BeautifulSoup(html, 'html.parser').select_one('#visualization .rdf-property-legend')
        assert key.get_text(strip=True) == 'rdf:Property'
        assert key.select_one('path[stroke-dasharray]')['stroke-dasharray'] == '8 3 2 3'
