// The engine manifest that scripts/build_core_bundle.py writes (public/fosit-core.json), read at build time.
// vite.config.ts puts the engine's fingerprint into the page, so the page can check that the engine file it
// loads is the one it was built with. Plain JavaScript, so the config needs no Node type package.
import { existsSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

export const manifestPath = fileURLToPath(new URL("../public/fosit-core.json", import.meta.url));

/** SHA-256 of the engine zip this build ships, or "" when the bundle has not been built yet. */
export function coreSha256() {
  if (!existsSync(manifestPath)) return "";
  try {
    return String(JSON.parse(readFileSync(manifestPath, "utf8")).sha256 ?? "");
  } catch {
    return "";
  }
}
