// Generates src/api/schema.d.ts from the FastAPI OpenAPI schema.
// 1. ask Python for the schema (no server needed: the app is built in memory);
// 2. hand it to openapi-typescript.
// Run it after any change to an API route: `npm run gen:api` (the result is committed).
import { execFileSync } from "node:child_process";
import { existsSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const repo = new URL("../..", import.meta.url).pathname;
const venvPython = join(repo, ".venv", "bin", "python");
const python = process.env.PYTHON ?? (existsSync(venvPython) ? venvPython : "python3");

const schema = execFileSync(
  python,
  ["-c", "import json; from diagbase.main import create_app; print(json.dumps(create_app().openapi()))"],
  { cwd: repo, encoding: "utf8" },
);

const file = join(mkdtempSync(join(tmpdir(), "diagbase-openapi-")), "openapi.json");
writeFileSync(file, schema);
execFileSync("npx", ["openapi-typescript", file, "-o", "src/api/schema.d.ts"], {
  stdio: "inherit",
});
