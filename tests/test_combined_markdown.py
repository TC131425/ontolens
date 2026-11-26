from pathlib import Path
from zipfile import ZipFile

from bs4 import BeautifulSoup
from markdown import markdown
import pytest
import yaml

from ontolens.cli import main
from ontolens.render import generate
from test_content import _write_fixture


CHAPTERS = """---
title: A working guide
description: Reader's edition
language: de
---
<!-- ontolens:chapter usage -->
# Using the model

Read [[ex:Thing|this class]], [the reference](#cross-reference) and [usage](#chapter-usage).

![My diagram](figure.svg)

| Field | Example |
| --- | --- |
| Class | `ex:Thing` |

<!-- ontolens:namespaces -->
<!-- ontolens:cross-reference -->

# After the terms

````markdown
<!-- ontolens:unknown -->
```
[[ex:not-a-term]]
````

<!-- ontolens:metadata -->
<!-- ontolens:quality -->
"""


def test_cli_combined_markdown_places_slots_and_preserves_source(tmp_path):
    source, chapters, output = _write_fixture(tmp_path, CHAPTERS)
    assert main(['markdown', str(source), '--content', str(chapters), '--quality-report',
                 '--check-content', '-o', str(output.with_suffix('.md'))]) == 0
    page, = output.parent.glob('*/index.md')
    text = page.read_text(encoding='utf-8')
    soup = BeautifulSoup(markdown(text, extensions=['extra']), 'html.parser')
    assert soup.h1.text == 'A working guide'
    assert 'Reader\'s edition' in text and 'language: de' not in text
    headings = [h.get_text() for h in soup.find_all('h2')]
    assert headings == ['Inhaltsverzeichnis', 'Using the model', 'Namensraum-Präfixe',
                        'Verwendete Ontologien', 'Downloads', 'Übersicht', 'Technische Referenz',
                        'After the terms', 'Ontologie-Metadaten', 'Qualitätsbericht']
    anchors = [a['name'] for a in soup.select('a[name]')]
    assert len(anchors) == len(set(anchors))
    assert {a['href'][1:] for a in soup.select('a[href^="#"]')} <= set(anchors)
    assert soup.find('a', string='this class')['href'] == '#term-classes-thing'
    assert soup.select_one('pre code.language-markdown').text.splitlines() == [
        '<!-- ontolens:unknown -->', '```', '[[ex:not-a-term]]']
    assert soup.select_one('table td code').text == 'ex:Thing'
    assert (page.parent / soup.img['src']).is_file()
    assert chapters.read_text(encoding='utf-8') == CHAPTERS
    assert not list(page.parent.glob('*.html'))


@pytest.mark.parametrize('body,match', [
    ('<!-- ontolens:other -->', 'Unknown OntoLens slot'),
    ('<!-- ontolens:prefixes -->\n<!-- ontolens:namespaces -->', 'occurs more than once'),
    ('[[ex:Missing]]', 'unknown ontology term'),
    ('![Missing](not-here.svg)', 'not-here.svg'),
    ('---\ntitle: [\n---\n# Example', 'Invalid YAML frontmatter'),
])
def test_combined_markdown_rejects_invalid_chapters(tmp_path, body, match):
    source, chapters, output = _write_fixture(tmp_path, body)
    with pytest.raises((ValueError, OSError), match=match):
        generate(source, output.with_suffix('.md'), content_path=chapters, output_formats=('markdown',))
    assert not list(output.parent.rglob('*.md'))


def test_static_graph_only_with_opt_in(tmp_path, monkeypatch):
    source, chapters, output = _write_fixture(tmp_path, '# Before\n\n<!-- ontolens:visualization -->\n\n# After')
    def graph_png(graph, path):
        assert graph['nodes']
        path.parent.mkdir(parents=True)
        path.write_bytes(b'png')
    monkeypatch.setattr('ontolens.pdf_export.write_graph_png', graph_png)
    for enabled in (True, False):
        page = generate(source, output.with_suffix('.md'), content_path=chapters,
                        output_formats=('markdown',), markdown_graph=enabled)
        text = page.read_text(encoding='utf-8')
        assert ('img/graph/ontology.png' in text) == enabled
        if enabled:
            assert text.index('## Before') < text.index('## Visualization') < text.index('## After')
        assert text.index('## Ontology Metadata') < text.index('## Before') < text.index('## Technical Reference')


def test_chapter_image_filename_and_fragment_survive_bundling(tmp_path):
    source, chapters, output = _write_fixture(tmp_path, '![Diagram](figure%20%231.svg#detail)')
    (chapters.parent / 'figure.svg').rename(chapters.parent / 'figure #1.svg')
    page = generate(source, output.with_suffix('.md'), content_path=chapters, output_formats=('markdown',))
    assert '![Diagram](img/figure%20%231.svg#detail)' in page.read_text(encoding='utf-8')
    assert (page.parent / 'img/figure #1.svg').is_file()


@pytest.mark.parametrize("formats", [["markdown"], ["html", "markdown"]])
def test_combined_export_is_independent_of_reference_and_working_file(tmp_path, formats):
    pytest.importorskip("fastapi")
    from fastapi import HTTPException
    from ontolens.web import create_app, ExportRequest
    from test_web import endpoint
    from test_project import fixture
    config, raw = fixture(tmp_path)
    app = create_app(config)
    project = endpoint(app, '/api/project')
    export = endpoint(app, '/api/ontologies/{ontology_id}/export')
    def build(kind, fmts):
        return export('first', ExportRequest(kind=kind, formats=fmts, revision=project()['revision']), '1')
    with pytest.raises(HTTPException) as error:
        build('combined', formats)
    assert error.value.status_code == 422
    technical = build('reference', ['markdown'])
    chapters = tmp_path / 'README.md'
    chapters.write_text('# Narrative\n\n[[ex:Thing]]', encoding='utf-8')
    raw['ontologies'][0]['content'] = chapters.name
    config.write_text(yaml.safe_dump(raw), encoding='utf-8')
    result = build('combined', formats)
    outputs = result['outputs']
    combined = outputs['combined-markdown']
    assert set(outputs) == ({'combined', 'combined-markdown'} if 'html' in formats else {'combined-markdown'})
    saved = endpoint(create_app(config), '/api/project')()['ontologies'][0]
    assert saved['markdown_combined'] == combined
    assert saved['markdown_reference']['path'] == technical['path'] != combined['path']
    assert Path(saved['content']) == chapters and chapters.read_text(encoding='utf-8') == '# Narrative\n\n[[ex:Thing]]'
    token = combined['preview'].split('/exports/')[1].split('/')[0]
    preview = endpoint(app, '/api/exports/{token}/files/{filename:path}')(token, 'README.md')
    assert b'<h2>Narrative</h2>' in preview.body
    with ZipFile(endpoint(app, '/api/exports/{token}/download')(token).path) as archive:
        assert {'README.md', 'downloads/ontology.ttl'} <= set(archive.namelist())
        assert ('first-combined.html' in archive.namelist()) == ('html' in formats)
