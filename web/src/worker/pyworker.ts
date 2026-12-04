/// <reference lib="webworker" />
// Runs FOSIT's Python core (core/fosit) inside Pyodide, off the main thread so the UI stays responsive.
// Everything is loaded from this site's own origin (public/pyodide, public/fosit-core.zip):
// no third-party request is ever made, and user data never leaves this worker except back to the page.

import { UPDATED, type WorkerRequest, type WorkerResponse } from "./protocol";

declare const self: DedicatedWorkerGlobalScope;

type Pyodide = {
  loadPackage: (names: string[], options?: { messageCallback?: (m: string) => void }) => Promise<unknown>;
  unpackArchive: (buffer: ArrayBuffer, format: string, options?: { extractDir?: string }) => void;
  runPython: (code: string) => unknown;
  globals: { get: (name: string) => (...args: unknown[]) => string };
};

let ready: Promise<Pyodide> | null = null;

const post = (msg: WorkerResponse) => self.postMessage(msg);

const BRIDGE = `
import json, sys
sys.path.insert(0, "/home/pyodide/fosit_core")
from fosit import api

def fosit_call(name, args_json, progress=None):
    args = json.loads(args_json)
    fn = getattr(api, name)
    if progress is not None:
        result = fn(**args, progress=lambda p: progress(json.dumps(api._clean(p))))
    else:
        result = fn(**args)
    return json.dumps(result)
`;

const sha256Hex = async (bytes: ArrayBuffer) =>
  [...new Uint8Array(await crypto.subtle.digest("SHA-256", bytes))].map((b) => b.toString(16).padStart(2, "0")).join("");

async function boot(root: string): Promise<Pyodide> {
  post({ type: "status", message: "Loading the Python engine (one-time, about 30 MB, cached afterwards)…" });
  const { loadPyodide } = await import(/* @vite-ignore */ `${root}pyodide/pyodide.mjs`);
  const pyodide: Pyodide = await loadPyodide({ indexURL: `${root}pyodide/` });
  post({ type: "status", message: "Loading numpy, scipy and pandas…" });
  await pyodide.loadPackage(["numpy", "scipy", "pandas"]);
  post({ type: "status", message: "Loading FOSIT's statistics code…" });
  // "no-cache": ask the site whether its engine file changed, and never take an old copy from the browser's cache.
  const bundle = await fetch(`${root}fosit-core.zip`, { cache: "no-cache" }).then((r) => {
    if (!r.ok) throw new Error(`fosit-core.zip: HTTP ${r.status}`);
    return r.arrayBuffer();
  });
  // The engine must be the one this page was built with. A page left open while the site was updated would
  // otherwise run a newer engine with older page code, and lock or read a plan in a way neither build intends.
  // (crypto.subtle exists on https and on localhost; without it the file cannot be checked.)
  if (__FOSIT_CORE_SHA256__ && globalThis.crypto?.subtle && (await sha256Hex(bundle)) !== __FOSIT_CORE_SHA256__)
    throw new Error(UPDATED);
  pyodide.unpackArchive(bundle, "zip", { extractDir: "/home/pyodide/fosit_core" });
  pyodide.runPython(BRIDGE);
  post({ type: "status", message: "Ready" });
  return pyodide;
}

self.onmessage = async (event: MessageEvent<WorkerRequest>) => {
  const msg = event.data;
  try {
    if (msg.type === "init") {
      ready ??= boot(msg.root);
      await ready;
      post({ type: "result", id: msg.id, value: "ready" });
      return;
    }
    if (!ready) throw new Error("Worker not initialised");
    const py = await ready;
    const call = py.globals.get("fosit_call");
    const onProgress = (json: string) => post({ type: "progress", id: msg.id, value: JSON.parse(json) });
    const out = msg.withProgress ? call(msg.fn, JSON.stringify(msg.args), onProgress) : call(msg.fn, JSON.stringify(msg.args));
    post({ type: "result", id: msg.id, value: JSON.parse(out) });
  } catch (err) {
    post({ type: "error", id: msg.id, message: err instanceof Error ? err.message : String(err) });
  }
};
