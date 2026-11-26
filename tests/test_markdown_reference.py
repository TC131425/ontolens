import re
import os
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile

from bs4 import BeautifulSoup
from markdown import markdown
import pytest

from ontolens.cli import main
from ontolens.render import generate
from test_content import ONTOLOGY


SOURCE = ONTOLOGY + '''
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
<https://example.org/ontology> rdfs:comment "![Model](diagram.svg)" .
ex:Thing rdfs:label "Ding"@de ;
    rdfs:comment "A | B <script> *literally*"@en ;
    ex:code "ABC-123" ;
    rdfs:subClassOf [ a owl:Restriction ; owl:onProperty ex:relatedTo ;
        owl:minQualifiedCardinality 0 ; owl:onClass ex:Other ] .
ex:Other a owl:Class .
ex:mode a rdf:Property ;
    rdfs:domain [ owl:unionOf (ex:Thing ex:Other) ] ;
    rdfs:range [ a rdfs:Datatype ; owl:oneOf ("one" "two" "three" "four") ] .
ex:data a owl:DatatypeProperty ; rdfs:range xsd:string .
'''


def readme_html(path):
    return BeautifulSoup(markdown(path.read_text(encoding='utf-8'), extensions=['tables']), 'html.parser')


def test_cli_technical_markdown(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path('demo.ttl').write_text(SOURCE, encoding='utf-8')
    Path('diagram.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg"/>')
    assert main(['markdown', 'demo.ttl', '--language', 'de']) == 0
    page, = Path('build/demo').glob('*_README/README.md')
    soup = readme_html(page)
    assert 'Ding' in [h.text for h in soup.select('h3')]
    assert 'A | B <script> *literally* (en)' in soup.get_text()
    assert not soup.script
    names = [a['name'] for a in soup.select('a[name]')]
    assert len(names) == len(set(names))
    for a in soup.select('a[href^="#"]'):
        assert a['href'][1:] in names
    assert set(soup.select_one('a[name="term-classes-thing"]').find_next('table').stripped_strings) >= {'Domain of', 'ex:mode'}
    assert 'at least 0' in soup.get_text()
    assert len(soup.find('strong', string='Range: oneOf').find_next('ul').find_all('li')) == 4
    assert soup.select_one('a[href="http://www.w3.org/2001/XMLSchema#string"]')
    for item in soup.select('img[src], a[href^="downloads/"]'):
        assert (page.parent / unquote(item.get('href') or item['src'])).is_file()
    assert 'Quality report' not in soup.get_text() and 'ABC-123' not in soup.get_text()
    assert not list(page.parent.glob('*.html'))
    assert main(['markdown', 'demo.ttl', '-o', 'docs/ref.md', '--language', 'en',
                 '--recommendations', '--custom-annotations', '--quality-report']) == 0
    full = readme_html(next(Path('docs').glob('*_ref/ref.md')))
    assert set(a['name'] for a in full.select('a[name^="term-"]')) == {n for n in names if n.startswith('term-')}
    assert all(s in full.get_text() for s in ('ABC-123', 'Quality report', 'To be defined'))


def test_repeated_markdown_exports_preserve_earlier_file(tmp_path):
    source = tmp_path / 'data.ttl'
    source.write_text(ONTOLOGY, encoding='utf-8')
    options = {'output_formats': ('markdown',), 'generated_at': datetime(2026, 1, 1)}
    first = generate(source, tmp_path / 'README.md', **options)
    source.write_text(ONTOLOGY.replace('Example ontology', 'Second revision'), encoding='utf-8')
    second = generate(source, tmp_path / 'README.md', **options)
    assert first != second
    assert readme_html(first).h1.text == 'Example ontology'
    assert readme_html(second).h1.text == 'Second revision'


@pytest.mark.parametrize('formats,theme', [(['markdown'], 'dark'), (['html', 'markdown'], 'both')])
def test_workspace_reference_formats(tmp_path, formats, theme):
    import json
    import yaml
    pytest.importorskip('fastapi')
    from ontolens.web import create_app, ExportRequest
    from ontolens.project_archive import create_project_archive
    from test_project import fixture
    from test_web import endpoint

    config, raw = fixture(tmp_path)
    raw['defaults']['theme'] = theme
    config.write_text(yaml.safe_dump(raw), encoding='utf-8')
    app = create_app(config)
    get = endpoint(app, '/api/project')
    rev = get()['revision']
    export = endpoint(app, '/api/ontologies/{ontology_id}/export')
    old = None
    if formats == ['markdown']:
        old = export('first', ExportRequest(revision=rev, kind='reference'), '1')
    result = export('first', ExportRequest(revision=rev, kind='reference', formats=formats), '1')
    readme = result['outputs']['reference-markdown']
    project = endpoint(create_app(config), '/api/project')()['ontologies'][0]
    assert project['markdown_reference'] == readme and project['content'] is None
    assert project['html']['reference'] == (old or result['outputs']['reference'])
    token = re.search(r'/exports/([^/]+)/', readme['preview'])[1]
    files = endpoint(app, '/api/exports/{token}/files/{filename:path}')
    assert b'<h1>Example ontology</h1>' in files(token, 'README.md').body
    assert files(token, 'README.md', True).path == Path(readme['path'])
    assert Path(files(token, 'downloads/ontology.ttl').path).read_text(encoding='utf-8') == ONTOLOGY
    with ZipFile(endpoint(app, '/api/exports/{token}/download')(token).path) as zip_file:
        assert ('light/README.md' if theme == 'both' else 'README.md') in zip_file.namelist()
        assert ('dark/first-reference.html' in zip_file.namelist()) == ('html' in formats)
    state = json.loads(config.with_suffix('.outputs.json').read_text(encoding='utf-8'))
    (tmp_path / 'portable').mkdir()
    archive, _ = create_project_archive(config, tmp_path / 'portable', include_outputs=True, assignments=state)
    with ZipFile(archive) as portable:
        name, = [n for n in portable.namelist() if n.endswith('/README.md')]
        assert name.removesuffix('README.md') + 'downloads/ontology.ttl' in portable.namelist()


@pytest.mark.skipif(not os.getenv("ONTOLENS_GUI_URL"), reason="Requires the local GUI server")
def test_gui_downloads_technical_readme_without_chapters(tmp_path):
    from fastapi.testclient import TestClient
    from playwright.sync_api import expect, sync_playwright
    from ontolens.web import create_app
    from test_project import fixture

    config, _ = fixture(tmp_path)
    with TestClient(create_app(config)) as api, sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.getenv('ONTOLENS_BROWSER_CHANNEL'))
        page = browser.new_page(locale='en-US')

        def project_request(route):
            request = route.request
            url = urlsplit(request.url)
            response = api.request(request.method, url.path + ('?' + url.query if url.query else ''),
                                   content=request.post_data_buffer, headers=request.headers)
            route.fulfill(status=response.status_code, headers=dict(response.headers), body=response.content)

        page.route('**/api/**', project_request)
        page.goto(os.environ['ONTOLENS_GUI_URL'])
        page.get_by_role('button', name='Open test-project', exact=True).click()
        page.get_by_role('checkbox', name='Markdown (README.md)', exact=True).check()
        page.get_by_role('checkbox', name='HTML', exact=True).uncheck()
        page.get_by_role('button', name='Generate documentation', exact=True).click()
        preview = page.frame_locator('iframe[title="Generated Markdown documentation"]')
        expect(preview.get_by_role('heading', name='Example ontology', exact=True)).to_be_visible()
        expect(page.get_by_role('link', name='README.md', exact=True)).to_have_attribute('href', re.compile(r'raw=true$'))
        page.get_by_role('tab', name='Text chapters', exact=True).click()
        expect(page.get_by_role('button', name='Generate and link Markdown')).to_be_enabled()
        assert not list(tmp_path.glob('*.md'))
        page.get_by_role('tab', name='Combined documentation', exact=True).click()
        generate = page.get_by_role('button', name='Generate combined documentation', exact=True)
        expect(generate).to_be_disabled()
        page.get_by_role('tab', name='Text chapters', exact=True).click()
        page.get_by_role('button', name='Generate and link Markdown').click()
        expect(page.get_by_role('button', name='Unlink Markdown', exact=True)).to_be_enabled()
        page.get_by_role('tab', name='Combined documentation', exact=True).click()
        page.get_by_role('checkbox', name='Markdown (README.md)', exact=True).check()
        generate.click()
        page.get_by_role('button', name='README.md', exact=True).click()
        expect(preview.get_by_role('heading', name='Technical Reference', exact=True)).to_be_visible()
        expect(preview.get_by_role('heading', name='Introduction', exact=True)).to_be_visible()
        page.get_by_role('tab', name='Ontology documentation', exact=True).click()
        expect(page.get_by_role('checkbox', name='HTML', exact=True)).not_to_be_checked()
        expect(preview.get_by_role('heading', name='Introduction', exact=True)).to_have_count(0)
        browser.close()
