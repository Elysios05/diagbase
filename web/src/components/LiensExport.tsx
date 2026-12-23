import type { FormatExport } from "../api/client";

type Props = {
  /** Address of the file for a format (the filters of the screen are already in it). */
  url: (format: FormatExport) => string;
};

/** "Exporter en CSV" / "Exporter en Excel" as plain links: the browser downloads the file with
 *  the session cookie, and the server checks the role and applies the filters. */
export function LiensExport({ url }: Props) {
  return (
    <span className="liens-export">
      <a className="btn btn-small" href={url("csv")} download>
        Exporter en CSV
      </a>
      <a className="btn btn-small" href={url("xlsx")} download>
        Exporter en Excel
      </a>
    </span>
  );
}
