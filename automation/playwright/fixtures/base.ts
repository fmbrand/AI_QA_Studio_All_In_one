// Owned by AI QA Studio. Generated tests import { test, expect } from "@studio/base" (enforced when scripts
// are saved): it keeps the browser and API requests on the environment's allowed hosts.
import { test as base, expect, type APIRequestContext } from "@playwright/test";

const allowed = new Set(
  (process.env.E2E_ALLOWED_HOSTS ?? "").split(",").map((h) => h.trim().toLowerCase()).filter(Boolean),
);

export function isAllowed(url: string): boolean {
  try {
    const { protocol, hostname } = new URL(url);
    if (protocol === "data:" || protocol === "blob:" || protocol === "about:") return true;
    return (protocol === "http:" || protocol === "https:") && allowed.has(hostname.toLowerCase());
  } catch {
    return false;
  }
}

const API_METHODS = new Set(["fetch", "get", "post", "put", "patch", "delete", "head"]);

export const test = base.extend({
  context: async ({ context }, use) => {
    await context.route("**/*", (route) => (isAllowed(route.request().url()) ? route.continue() : route.abort("blockedbyclient")));
    await use(context);
  },
  request: async ({ request, baseURL }, use) => {
    const guarded = new Proxy(request, {
      get(target, prop, receiver) {
        const value = Reflect.get(target, prop, receiver);
        if (typeof prop !== "string" || !API_METHODS.has(prop) || typeof value !== "function") return value;
        return (url: string | { url(): string }, ...rest: unknown[]) => {
          const full = new URL(typeof url === "string" ? url : url.url(), baseURL).toString();
          if (!isAllowed(full)) return Promise.reject(new Error(`Blocked request to ${full}: not an allowed host for this environment`));
          return (value as (...a: unknown[]) => unknown).call(target, url, ...rest);
        };
      },
    }) as APIRequestContext;
    await use(guarded);
  },
});

export { expect };
