import { useRef, type Dispatch, type SetStateAction } from 'react';
import { ImagePlus, Link2, Plus, X } from 'lucide-react';
import { useText } from './uiLanguage';
import { apiFetch, appFetch } from './api';

export type SourceUpload = {file: File; images: File[]};

function ImagePicker({name, busy, onPick}: {name: string; busy: boolean; onPick: (images: File[]) => void}) {
  const t = useText();
  const picker = useRef<HTMLInputElement>(null);
  return <><input type="file" multiple hidden ref={picker} accept=".svg,.png,.jpg,.jpeg,.gif,.webp,.avif,.bmp,.tif,.tiff,.ico" onChange={e => {
    onPick(Array.from(e.currentTarget.files || [])); e.currentTarget.value = '';
  }}/><button type="button" disabled={busy} aria-label={t("Bilder für {name} auswählen", {name})} onClick={() => picker.current?.click()}><ImagePlus size={16}/>{t("Bilder auswählen")}</button></>;
}

export function PendingSources({uploads, setUploads, busy}: {
  uploads: SourceUpload[]; setUploads: Dispatch<SetStateAction<SourceUpload[]>>; busy: boolean;
}) {
  const t = useText();
  function updateImages(i: number, update: (images: File[]) => File[]) {
    setUploads(prev => prev.map((entry, n) => n === i ? {...entry, images: update(entry.images)} : entry));
  }
  return <ul className="project-inputs pending-sources">{uploads.map(({file, images}, i) =>
    <li key={i}><div className="pending-source">
      <div className="pending-source-heading"><strong>{file.name}</strong>
        <ImagePicker name={file.name} busy={busy} onPick={chosen => updateImages(i, old => [...old, ...chosen])}/>
        <button type="button" className="icon" title={t("Aus Auswahl entfernen")} aria-label={t("{name} entfernen", {name: file.name})} disabled={busy} onClick={() => setUploads(prev => prev.filter((_, n) => n !== i))}><X size={16}/></button>
      </div>
      {images.length > 0 && <ul className="attached-images">{images.map((img, j) => <li key={j}><span>{img.name}</span>
        <button type="button" className="icon" title={t("Aus Auswahl entfernen")} aria-label={t("{name} entfernen", {name: img.name})} disabled={busy} onClick={() => updateImages(i, old => old.filter((_, n) => n !== j))}><X size={14}/></button>
      </li>)}</ul>}
    </div></li>)}</ul>;
}

export function OntologySourceActions({busy, onFiles, onLink, linkDisabled = false}: {
  busy: boolean; onFiles: (files: SourceUpload[]) => void; onLink: () => void; linkDisabled?: boolean;
}) {
  const t = useText();
  const picker = useRef<HTMLInputElement>(null);
  return <div className="projects-actions">
    <input ref={picker} type="file" multiple hidden accept=".ttl,.rdf,.owl,.xml,.nt,.jsonld,.json" onChange={e => {
      const files = Array.from(e.currentTarget.files || []);
      e.currentTarget.value = '';
      if (files.length) onFiles(files.map(file => ({file, images: []})));
    }}/>
    <button type="button" className="primary-action" disabled={busy} onClick={() => picker.current?.click()}><Plus size={17}/>{t("Dateien hinzufügen")}</button>
    <button type="button" disabled={busy || linkDisabled} onClick={onLink}><Link2 size={17}/>{t("Vorhandene Datei verknüpfen")}</button>
  </div>;
}

export async function importSources(target: 'new' | 'existing', files: SourceUpload[], fields: Record<string, string>, links: string[] = []) {
  const body = new FormData();
  files.forEach(({file, images}, i) => {
    body.append('files', file);
    images.forEach(image => body.append('images:' + i, image));
  });
  for (const [key, value] of Object.entries(fields)) body.append(key, value);
  for (const path of links) body.append('links', path);
  const send = target === 'new' ? appFetch : apiFetch;
  const response = await send(target === 'new' ? '/api/projects/import' : '/api/ontologies/import',
    {method: 'POST', headers: {'X-Ontolens-Write': '1'}, body});
  const result = await response.json();
  if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : 'Hinzufügen fehlgeschlagen');
  return result;
}
