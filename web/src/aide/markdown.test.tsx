// Small Markdown renderer of the guide (issue #156).
import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import cas from "./ancres-cas.json";
import { decouper, imageUrl, Markdown } from "./markdown";

function rendre(md: string) {
  return render(<Markdown blocs={decouper(md)} />);
}

describe("Markdown du guide", () => {
  it("donne aux titres ## et ### les mêmes ancres que le serveur (cas partagés avec pytest)", () => {
    const ancres = decouper(cas.guide).flatMap((b) =>
      b.genre === "titre" && b.ancre !== null ? [b.ancre] : [],
    );
    expect(ancres).toEqual(cas.ancres);
  });

  it("titres, gras, italique, code, <kbd> et liens", () => {
    const { container } = rendre(
      [
        "## Exporter le *tableau*",
        "",
        "Cliquez sur **Exporter** puis `CSV`, ou <kbd>Entrée</kbd>. Voir [Historique](#historique)",
        "et [le site](https://exemple.invalid/page) ou [un fichier](guide-developpeur.md).",
      ].join("\n"),
    );
    const titre = screen.getByRole("heading", { level: 2, name: "Exporter le tableau" });
    expect(titre).toHaveAttribute("id", "exporter-le-tableau");
    expect(titre.querySelector("em")).toHaveTextContent("tableau");
    expect(container.querySelector("strong")).toHaveTextContent("Exporter");
    expect(container.querySelector("code")).toHaveTextContent("CSV");
    expect(container.querySelector("kbd")).toHaveTextContent("Entrée");
    expect(screen.getByRole("link", { name: "Historique" })).toHaveAttribute("href", "#historique");
    const externe = screen.getByRole("link", { name: "le site" });
    expect(externe).toHaveAttribute("target", "_blank");
    // A file of the repository cannot be opened from the application: text only.
    expect(screen.queryByRole("link", { name: "un fichier" })).not.toBeInTheDocument();
    expect(screen.getByText(/un fichier/)).toBeInTheDocument();
  });

  it("tableau, listes (avec ligne de suite), code, citation, séparateur", () => {
    const { container } = rendre(
      [
        "| Rôle | Droits |",
        "|---|---|",
        "| Lecteur | **consulter** |",
        "| Relecteur | déposer |",
        "",
        "- premier point",
        "  qui continue",
        "- second point",
        "",
        "3. trois",
        "4. quatre",
        "",
        "```",
        "## pas un titre <b>",
        "```",
        "",
        "> Une citation",
        "",
        "---",
      ].join("\n"),
    );
    const tableau = screen.getByRole("table");
    expect(within(tableau).getAllByRole("columnheader").map((c) => c.textContent)).toEqual([
      "Rôle",
      "Droits",
    ]);
    expect(within(tableau).getAllByRole("row")).toHaveLength(3);
    const [puces, numeros] = screen.getAllByRole("list");
    expect(within(puces!).getAllByRole("listitem")[0]).toHaveTextContent("premier point qui continue");
    expect(numeros).toHaveAttribute("start", "3");
    expect(container.querySelector("pre")).toHaveTextContent("## pas un titre <b>");
    expect(screen.queryByRole("heading")).not.toBeInTheDocument();
    expect(container.querySelector("blockquote")).toHaveTextContent("Une citation");
    expect(container.querySelector("hr")).not.toBeNull();
  });

  it("les captures sont servies par l'API ; rien n'est injecté comme HTML", () => {
    const { container } = rendre(
      "![Écran de revue](captures/react/revue-bureau.png)\n\n<script>alert(1)</script> <b>x</b>",
    );
    expect(screen.getByRole("img", { name: "Écran de revue" })).toHaveAttribute(
      "src",
      "/api/aide/images/react/revue-bureau.png",
    );
    expect(container.querySelector("script, b")).toBeNull();
    expect(screen.getByText("<script>alert(1)</script> <b>x</b>")).toBeInTheDocument();
    expect(imageUrl("https://exemple.invalid/a.png")).toBe("https://exemple.invalid/a.png");
  });
});
