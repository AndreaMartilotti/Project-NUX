import { File, FileText, Film, Image, ScanText, X } from "lucide-react";
import type { FileKind, SentFile } from "../core";
import type { Attachment } from "../state";
import { bytes } from "../ui";

const ICONS: Record<FileKind, typeof File> = { text: FileText, image: Image, video: Film, scan: ScanText };

type Props = { file: SentFile; draft?: Attachment; blocked?: boolean; remove?: () => void };

/** Un file allegato. draft c'è solo prima dell'invio: porta lettura in corso ed errori. */
export function FileCard({ file, draft, blocked, remove }: Props) {
  const reading = draft && !draft.ready;
  const Icon = reading || draft?.error ? File : ICONS[file.kind];
  const extension = file.name.match(/\.(\w{1,5})$/)?.[1].toUpperCase();
  const detail = [extension, bytes(file.size)].filter(Boolean).join(", ");
  return (
    <li className={draft?.error ? "file failed" : blocked ? "file blocked" : "file"}>
      {file.preview ? <img src={file.preview} alt="" /> : <span className="file-icon"><Icon size={18} /></span>}
      <div>
        <strong title={file.name}>{file.name}</strong>
        {draft?.error ? <small role="alert">{draft.error}</small>
          : <small role={draft && "status"}>{reading ? (draft.progress ?? "Leggo il file…") : detail}</small>}
        {file.note && !draft?.error && <small className="file-note">{file.note}</small>}
      </div>
      {remove && <button onClick={remove} aria-label={`Togli ${file.name}`} title="Togli"><X size={14} /></button>}
    </li>
  );
}
