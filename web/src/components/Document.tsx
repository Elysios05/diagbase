// The original document of a report: a PDF is shown by the browser itself; a Word document
// (.docx) cannot be, so its extracted text is shown instead, with a download link (#52).
import { useQuery } from "@tanstack/react-query";
import { api, documentUrl, type FormatDocument } from "../api/client";

type Props = { rapportId: number; format: FormatDocument };

/** Link to the original file: "Ouvrir le PDF" in a new tab, or download the Word document. */
export function LienDocument({ rapportId, format }: Props) {
  if (format === "docx") {
    return (
      <a href={documentUrl(rapportId)} download>
        Télécharger le document Word
      </a>
    );
  }
  return (
    <a href={documentUrl(rapportId)} target="_blank" rel="noopener">
      Ouvrir le PDF dans un nouvel onglet
    </a>
  );
}

/** Preview next to the review: the PDF viewer, or the text read from a Word document. */
export function ApercuDocument({ rapportId, format, fichier }: Props & { fichier: string }) {
  if (format === "docx") return <TexteExtrait rapportId={rapportId} />;
  return (
    // No sandbox: a sandboxed iframe cannot show the browser's PDF viewer. The PDF comes
    // from our own server (same origin).
    // oxlint-disable-next-line react/iframe-missing-sandbox
    <iframe src={`${documentUrl(rapportId)}#view=FitH`} title={`PDF du rapport ${fichier}`} />
  );
}

/** Text read from a Word document, as DiagBase extracted it. */
export function TexteExtrait({ rapportId }: { rapportId: number }) {
  const texte = useQuery({
    queryKey: ["rapport", rapportId, "texte"],
    queryFn: () => api.texteRapport(rapportId),
  });
  return (
    <div className="texte-document">
      <h2>Texte du document Word</h2>
      <p className="hint">
        Un document Word ne s'affiche pas dans le navigateur : voici le texte lu par DiagBase.
        Pour voir la mise en page, téléchargez le document.
      </p>
      {texte.isPending && <p>Chargement…</p>}
      {texte.isError && (
        <p role="alert" className="alert">
          {texte.error.message}
        </p>
      )}
      {texte.data &&
        (texte.data.texte ? (
          <pre className="texte-extrait">{texte.data.texte}</pre>
        ) : (
          <p className="muted">Aucun texte lu pour l'instant : le document n'a pas encore été traité.</p>
        ))}
    </div>
  );
}
