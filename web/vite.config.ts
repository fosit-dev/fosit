import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import type { Plugin } from "vite";
import { coreSha256, manifestPath } from "./scripts/core-manifest.mjs";

// VITE_ROBOTS (optional, build time): a robots rule for the app's own page. A site that embeds the app in a page
// of its own sets "noindex, indexifembedded": search engines then index the tool as part of that page, and not
// as a second, thinner page at the app's own address. Unset (the default): no robots tag at all.
const robots = (): Plugin => {
  let content = "";
  return {
    name: "fosit-robots",
    configResolved(config) {
      content = String(config.env.VITE_ROBOTS ?? "").trim();
    },
    transformIndexHtml() {
      return content ? [{ tag: "meta", attrs: { name: "robots", content }, injectTo: "head" }] : [];
    },
  };
};

// The page carries the fingerprint of the engine it was built with (__FOSIT_CORE_SHA256__), and its worker refuses
// an engine file with another fingerprint. A page left open while the site is updated then asks for a reload; it
// never runs a newer engine with older page code. In dev, a rebuilt engine bundle restarts the server, so that the
// fingerprint in the page follows it.
const engineFingerprint = (): Plugin => ({
  name: "fosit-engine-fingerprint",
  configureServer(server) {
    server.watcher.add(manifestPath);
    server.watcher.on("change", (file) => {
      if (file === manifestPath) void server.restart();
    });
  },
});

// Static, relative-path build so the app can be hosted anywhere or embedded via iframe.
export default defineConfig({
  base: "./",
  define: { __FOSIT_CORE_SHA256__: JSON.stringify(coreSha256()) },
  plugins: [react(), robots(), engineFingerprint()],
  worker: { format: "es" },
  build: { target: "es2022", sourcemap: true },
  test: { include: ["tests/**/*.test.ts"], environment: "node" },
});
