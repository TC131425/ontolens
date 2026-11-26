"""Browser imports carry file bytes, not trusted paths on the host."""
from contextlib import contextmanager
from pathlib import Path, PureWindowsPath
import re
import shutil
from tempfile import TemporaryDirectory
from urllib.parse import quote, unquote, urlsplit
from xml.etree import ElementTree

from fastapi import HTTPException, Request
from rdflib import Graph
from starlette.datastructures import UploadFile

from .parser import FORMAT_BY_SUFFIX
from .assets import IMAGE_SUFFIXES
from .source_bundle import map_image_refs


def valid_component(name):
    return (bool(name) and len(name) <= 200 and name not in {'.', '..'} and not name.endswith((' ', '.'))
            and not re.search(r'[\\/:*?"<>|\x00-\x1f]', name) and not PureWindowsPath(name).is_reserved())


def place_images(source, uploads):
    """Reconstruct relative paths using only files explicitly attached to this ontology."""
    root = source.parent
    by_name = {}
    placed = {}
    for upload in uploads:
        name = upload.filename if isinstance(upload, UploadFile) else None
        if not valid_component(name) or Path(name).suffix.lower() not in IMAGE_SUFFIXES:
            raise ValueError('Ungültige Bilddatei.')
        if name.casefold() in by_name:
            raise ValueError(f'Bildname mehrfach ausgewählt: {name}')
        by_name[name.casefold()] = upload

    def place(ref, base):
        # RDF parsers resolve relative IRI objects against the input document.
        prefix = root.as_uri() + '/'
        parsed = urlsplit(ref.removeprefix(prefix))
        if parsed.scheme in {'http', 'https', 'data'} or ref.startswith(('//', '#')):
            return ref
        local = unquote(parsed.path)
        parts = local.split('/')
        if (parsed.scheme or parsed.netloc or not local or local.startswith('/')
                or any(part not in {'.', '..'} and not valid_component(part) for part in parts)):
            raise ValueError(f'Kein relativer Bildpfad: {ref}')
        target = base.joinpath(*parts).resolve()
        if not target.is_relative_to(root):
            raise ValueError(f'Bildpfad außerhalb des Ontologieordners: {ref}')
        key = target.name.casefold()
        upload = by_name.get(key)
        if upload is None:
            raise ValueError(f'Bitte Bild mit auswählen: {ref}')
        if key in placed:
            if placed[key] != target:
                raise ValueError(f'Bildname in mehreren Pfaden nicht eindeutig: {ref}')
            return ref
        placed[key] = target
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('xb') as stream:
            shutil.copyfileobj(upload.file, stream)
        if target.suffix.lower() == '.svg':
            for node in ElementTree.parse(target).iter():
                if node.tag.rsplit('}', 1)[-1] in {'image', 'use'}:
                    for attr in ('href', '{http://www.w3.org/1999/xlink}href'):
                        if node.get(attr):
                            place(node.get(attr), target.parent)
        return ref

    fmt = FORMAT_BY_SUFFIX[source.suffix.lower()]
    graph = Graph().parse(source, format=fmt)
    map_image_refs(graph, lambda ref: place(ref, root), fmt)
    # Keep supplementary, unreferenced figures too. Visit SVGs first for dependencies.
    for key, upload in sorted(by_name.items(), key=lambda pair: not pair[0].endswith('.svg')):
        if key not in placed:
            place('figures/' + quote(upload.filename), root)


async def upload_form(request: Request):
    if request.headers.get('X-Ontolens-Write') != '1':
        raise HTTPException(403, 'Missing write header')
    length = request.headers.get('Content-Length', '')
    if not length.isdecimal():
        raise HTTPException(411, 'Content-Length required')
    if int(length) > 64 * 1024 * 1024:
        raise HTTPException(413, 'Maximal 64 MiB pro Upload.')
    async with request.form(max_files=32, max_fields=64) as form:
        yield form


@contextmanager
def staged_ontologies(form):
    files = form.getlist('files')
    if not files:
        raise HTTPException(422, 'Bitte mindestens eine Ontologiedatei auswählen.')
    image_fields = {key for key in form if key.startswith('images')}
    if image_fields - {f'images:{i}' for i in range(len(files))}:
        raise HTTPException(422, 'Bild ohne zugehörige Ontologie.')
    with TemporaryDirectory(prefix='ontolens-import-') as temporary:
        sources = []
        for i, file in enumerate(files):
            name = file.filename if isinstance(file, UploadFile) else None
            if not valid_component(name) or Path(name).suffix.lower() not in FORMAT_BY_SUFFIX:
                raise HTTPException(422, 'Ungültiger Dateiname oder nicht unterstütztes RDF-Format.')
            path = Path(temporary) / str(i) / name
            path.parent.mkdir()
            with path.open('xb') as stream:
                shutil.copyfileobj(file.file, stream)
            if images := form.getlist(f'images:{i}'):
                try:
                    place_images(path.resolve(), images)
                except Exception as error:
                    raise HTTPException(422, f'{name}: {error}') from error
            sources.append(path.resolve())
        yield sources


def project_source(source: Path, destination: Path, *, uploaded: bool, copy_local: bool):
    if uploaded:
        shutil.copytree(source.parent, destination)
        return destination / source.name
    if copy_local:
        from .source_bundle import copy_ontology
        return copy_ontology(source, destination)
    return source
