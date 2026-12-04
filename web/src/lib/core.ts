// The engine manifest of this site (public/fosit-core.json), checked against the engine this page was built with.
import { UPDATED } from "../worker/protocol";

export type CoreManifest = { version: string; sha256: string; geo_mapping_sha256: string };

/** Fingerprint of the engine this page was built with ("" in a build made before the engine bundle existed). */
export const BUILT_CORE_SHA256: string = __FOSIT_CORE_SHA256__;

/** The site's engine manifest. Refuses a manifest of another build: a plan must record the engine that planned it,
 *  and a page left open while the site was updated would otherwise record the newer one. */
export async function coreManifest(): Promise<CoreManifest> {
  const m: CoreManifest = await fetch(new URL("./fosit-core.json", document.baseURI), { cache: "no-cache" }).then((r) => r.json());
  if (BUILT_CORE_SHA256 && m.sha256 !== BUILT_CORE_SHA256) throw new Error(UPDATED);
  return m;
}
