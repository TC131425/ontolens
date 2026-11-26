# Generate a Markdown reference

Use this export to publish a technical ontology reference in a Git repository.
It reads the ontology directly: no existing HTML, narrative chapters, project YAML
or running web app is required.

```sh
uv run ontolens markdown ontology.ttl
uv run ontolens markdown ontology.ttl -o build/library/README.md --language en --quality-report
```

The first command prints the path to `build/ontology/<timestamp>_README/README.md`.
Publish the file alongside its `downloads/` folder (original RDF source) and any
`img/` assets it references. Remote images remain remote. No JavaScript is needed.

The README contains the available ontology metadata, creators, contributors,
figures, a linked term index and entries for declared classes, object properties,
datatype properties, annotation properties and generic RDF properties. Entries
preserve language tags, domains, ranges, restrictions and enumerations. A class
also links back to properties declaring it in a domain or range, including as a
member of a union. External terms keep their IRIs. Empty term groups are omitted.

| Option | Effect |
| --- | --- |
| `--language de` | Prefer German RDF labels and comments; retain other available languages. Section titles are in English. |
| `--format xml` | Override the RDF input parser, not the output format. |
| `--quality-report` | Append quality findings. |
| `--recommendations` | Include placeholders for missing metadata. |
| `--custom-annotations` | Include custom term annotations. |
| `--skip-missing-images` | Skip missing ontology figures with a warning. |
| `--graph` | Include a static PNG. For a local install, use `uv sync --extra pdf`, `uv run --extra pdf playwright install chromium`, then `uv run --extra pdf ontolens markdown ontology.ttl --graph`. Plain Markdown export needs no browser. |

The graph also supports `--show-missing-endpoints` and `--include-external-classes`.
Instead of installing a separate Chromium, a local install with Playwright and
Microsoft Edge can set `ONTOLENS_BROWSER_CHANNEL=msedge` for the PNG export.

In the workspace, open **Ontologies > Ontology documentation**. Select **Markdown
(README.md)** and optionally **HTML** or **Include graph PNG in README**, then
**Generate documentation**. If HTML is already linked, deselect HTML to export
only the README. Preview the result, download the README alone, or download the ZIP
to include assets. Selecting both formats produces a shared bundle; with both HTML
themes selected, the README sits beside the light HTML and uses its assets.

The generated README is a snapshot. Regenerating creates another bundle and
updates the preview to the latest README. It does not change the working file in
**Text chapters**. To include saved chapters in the README:

```sh
uv run ontolens markdown ontology.ttl --content guide.md -o build/guide/README.md
```

In the GUI, use **Combined documentation** instead of **Ontology documentation**
and select **Markdown (README.md)**. The combined README, the technical README
and the editable chapter file are separate. Both export tabs can also build
HTML and Markdown together. See [chapter slots and default placement](markdown-content.md#generated-section-slots).
