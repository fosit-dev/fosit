export type WorkerRequest =
  | { type: "init"; id: number; root: string }
  | { type: "call"; id: number; fn: string; args: Record<string, unknown>; withProgress?: boolean };

export type WorkerResponse =
  | { type: "status"; message: string }
  | { type: "progress"; id: number; value: Progress }
  | { type: "result"; id: number; value: unknown }
  | { type: "error"; id: number; message: string };

/** The engine file on the site is not the one this page was built with: the site was updated while the page was open. */
export const UPDATED = "FOSIT was updated. Reload the page.";
/** The worker's own script did not load or start. After a site update its file is gone. */
export const NOT_STARTED = "FOSIT's engine could not start. The site may have been updated: reload the page.";

export type Progress = { stage: string; done: number; total: number; design?: number; designs?: number };
