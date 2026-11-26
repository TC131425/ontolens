from pathlib import Path

import pytest
pytest.importorskip('fastapi')
from fastapi.testclient import TestClient

from ontolens.project import load_project
from ontolens.web import create_app
from test_project import fixture


HEADERS = {'X-Ontolens-Write': '1'}


def test_import_with_images_export_after_move(tmp_path):
    from bs4 import BeautifulSoup
    from ontolens.render import generate

    config, _ = fixture(tmp_path)
    client = TestClient(create_app(config))
    rdf = b'''@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix foaf: <http://xmlns.com/foaf/0.1/> .
<https://example.org/demo> a owl:Ontology; foaf:logo <assets/logo.png>;
    <http://www.w3.org/2000/01/rdf-schema#comment> "![Diagram](figures/overview%20v1.svg)" .'''
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><image href="../assets/diagram.png"/></svg>'
    def files(idx):
        return [('files', ('demo.ttl', rdf)),
                (f'images:{idx}', ('overview v1.svg', svg)), (f'images:{idx}', ('diagram.png', str(idx).encode())),
                (f'images:{idx}', ('logo.png', b'logo')), (f'images:{idx}', ('extra.jpg', b'extra'))]
    response = client.post('/api/projects/import', headers=HEADERS, data={'name': 'Figures', 'directory': str(tmp_path)},
                           files=files(0) + files(1))
    assert response.status_code == 200, response.text
    config = Path(response.json()['project']['path'])
    moved = tmp_path / 'moved'
    config.parent.rename(moved)
    for i, item in enumerate(load_project(moved / config.name).ontologies):
        assert item.input.read_bytes() == rdf
        assert (item.input.parent / 'figures/extra.jpg').is_file()
        page = generate(item.input, moved / f'doc-{i}.html')
        soup = BeautifulSoup(page.read_text(encoding='utf-8'), 'html.parser')
        assert soup.find('img', src='img/overview%20v1.svg') and (page.parent / 'img/overview v1.svg').is_file()
        assert 'href="diagram.png"' in (page.parent / 'img/overview v1.svg').read_text()
        assert (page.parent / 'img/diagram.png').read_bytes() == str(i).encode()
        assert soup.find('a', href='img/logo.png') and (page.parent / 'img/logo.png').is_file()
        assert not (page.parent / 'img/extra.jpg').exists()


def test_image_import_is_scoped_and_retryable(tmp_path):
    config, _ = fixture(tmp_path)
    client = TestClient(create_app(config))
    revision = client.get('/api/project').json()['revision']
    rdf = (tmp_path / 'ontology.ttl').read_bytes() + b'\n<urn:test> <http://xmlns.com/foaf/0.1/depiction> "figures/test.svg" .'
    good = b'<svg xmlns="http://www.w3.org/2000/svg"/>'
    def post(images):
        return client.post('/api/ontologies/import', headers=HEADERS, data={'revision': revision},
                           files=[('files', ('source.ttl', rdf)), *images])
    for bad in [[('images:1', ('test.svg', good))], [('images:0', ('other.svg', good))],
                [('images:0', ('test.svg', good))] * 2, [('images:0', ('test.svg', b'<svg><use href="../../outside.svg"/></svg>'))]]:
        assert post(bad).status_code == 422
        assert not (tmp_path / 'sources').exists()
    assert post([('images:0', ('test.svg', good))]).status_code == 200


def test_mixed_import_link_reopen_and_add(tmp_path, monkeypatch):
    config, _ = fixture(tmp_path)
    monkeypatch.setenv('ONTOLENS_DATA_ROOT', str(tmp_path))
    original = tmp_path / 'ontology.ttl'
    source = original.read_bytes()
    client = TestClient(create_app(config))
    response = client.post('/api/projects/import', headers=HEADERS,
                           data={'name': 'Mixed', 'directory': str(tmp_path), 'links': str(original)},
                           files=[('files', ('same.ttl', source)), ('files', ('same.ttl', source + b'\n# second'))])
    assert response.status_code == 200, response.text
    entry = response.json()['project']
    path = Path(entry['path'])
    linked, first, second = load_project(path).ontologies
    assert linked.input == original
    assert first.input.parent != second.input.parent
    assert first.input.read_bytes() == source and second.input.read_bytes() == source + b'\n# second'
    assert path.read_text().count('input: sources/') == 2
    reopened = TestClient(create_app(config))
    api = entry['base'] + '/api'
    revision = reopened.get(api + '/project').json()['revision']
    added = reopened.post(api + '/ontologies/import', headers=HEADERS, data={'revision': revision},
                          files={'files': ('same.ttl', source + b'\n# third')})
    assert added.status_code == 200, added.text
    new = load_project(path).ontologies[-1]
    assert new.input.is_relative_to(path.parent / 'sources') and new.id != second.id
    result = reopened.post(api + f'/ontologies/{new.id}/export', headers=HEADERS,
                           json={'revision': added.json()['revision'], 'kind': 'reference'})
    assert result.status_code == 200, result.text
    assert original.read_bytes() == source
    assert reopened.post(api + '/ontologies/import', headers=HEADERS, data={'revision': revision},
                         files={'files': ('again.ttl', source)}).status_code == 409


def test_upload_refusals_leave_no_project_or_copies(tmp_path):
    config, _ = fixture(tmp_path)
    client = TestClient(create_app(config))
    source = (tmp_path / 'ontology.ttl').read_bytes()
    data = {'name': 'Bad', 'directory': str(tmp_path)}
    assert client.post('/api/projects/import', data=data, files={'files': ('ok.ttl', source)}).status_code == 403
    revision = client.get('/api/project').json()['revision']
    before = config.read_bytes()
    for bad in [('../bad.ttl', source), ('script.html', source), ('bad.ttl', b'invalid turtle .')]:
        files = [('files', ('good.ttl', source)), ('files', bad)]
        assert client.post('/api/projects/import', headers=HEADERS, data=data, files=files).status_code == 422
        assert client.post('/api/ontologies/import', headers=HEADERS, data={'revision': revision}, files=files).status_code == 422
    assert config.read_bytes() == before
    assert not (tmp_path / 'bad-project').exists() and not (tmp_path / 'sources').exists()
