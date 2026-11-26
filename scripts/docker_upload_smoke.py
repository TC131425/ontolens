"""Exercise both file pickers against the built Docker UI without touching /data."""
import os
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from threading import Thread
from time import sleep

from playwright.sync_api import sync_playwright
import uvicorn

from ontolens.deployment import create_container_app
from ontolens.project import load_project


def run(root: Path):
    os.environ.update(ONTOLENS_DATA_ROOT=str(root), ONTOLENS_HOST_DIRECTORY=str(root),
                      ONTOLENS_HOST_SOURCE=str(root))
    rdf = b'<https://example.org/demo> a <http://www.w3.org/2002/07/owl#Ontology> .'
    rdf += b'\n<https://example.org/demo> <http://www.w3.org/2000/01/rdf-schema#comment> "![Overview](figures/demo.svg)" .'
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"/>'
    (root / 'original.ttl').write_bytes(rdf)
    server = uvicorn.Server(uvicorn.Config(create_container_app(), log_level='warning'))
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
        thread = Thread(target=server.run, kwargs={'sockets': [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                sleep(.05)
            assert server.started
            with sync_playwright() as pw:
                browser = pw.chromium.launch()
                page = browser.new_page(locale='en-US')
                page.goto(f'http://127.0.0.1:{port}')
                button = lambda label: page.get_by_role('button', name=label, exact=True)

                def pick(name):
                    with page.expect_file_chooser() as chooser:
                        button('Add files').click()
                    chooser.value.set_files({'name': name, 'mimeType': 'text/turtle', 'buffer': rdf})
                    with page.expect_file_chooser() as images:
                        button(f'Select images for {name}').click()
                    images.value.set_files({'name': 'demo.svg', 'mimeType': 'image/svg+xml', 'buffer': svg})

                button('New project').click()
                page.get_by_label('Project name', exact=True).fill('Import test')
                button('Choose project folder').click()
                button('Use this folder').click()
                pick('copied.ttl')
                button('Link existing file').click()
                page.get_by_label('original.ttl', exact=True).check()
                button('Select').click()
                button('Create project').click()
                page.locator('main.workspace').wait_for()
                button('Project settings').click()
                pick('another.ttl')
                button('Import selection').click()
                page.locator('[aria-labelledby="membership-heading"] .project-inputs').get_by_text('ontology-another', exact=True).wait_for()
                project = load_project(root / 'import-test-project/ontolens.project.yaml')
                assert [o.input.name for o in project.ontologies] == ['original.ttl', 'copied.ttl', 'another.ttl']
                assert project.ontologies[0].input == root / 'original.ttl'
                assert all(o.input.is_relative_to(root / 'import-test-project/sources') and o.input.read_bytes() == rdf
                           for o in project.ontologies[1:])
                assert all((o.input.parent / 'figures/demo.svg').read_bytes() == svg for o in project.ontologies[1:])
                browser.close()
        finally:
            server.should_exit = True
            thread.join(5)


if __name__ == '__main__':
    with TemporaryDirectory() as temp:
        run(Path(temp))
    print('Native multi-file import and mounted-file linking passed.')
