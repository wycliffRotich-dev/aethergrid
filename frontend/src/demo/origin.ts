// The one rule for the origin the demo reads (ADR 0115, ADR 0125). The
// client applies it before any request, and the build applies it before
// it makes a page, so the two cannot disagree.

const LOCAL_HOSTS = new Set(["127.0.0.1", "localhost"]);

// The base must be an origin and nothing more: https, or http only on this
// machine, with no credentials, path, query or fragment.
export function originOf(baseUrl: string): string | null {
  if (baseUrl.includes("?") || baseUrl.includes("#")) return null;
  let url: URL;
  try {
    url = new URL(baseUrl);
  } catch {
    return null;
  }
  const secure = url.protocol === "https:";
  const local = url.protocol === "http:" && LOCAL_HOSTS.has(url.hostname);
  if (!secure && !local) return null;
  if (url.username !== "" || url.password !== "") return null;
  if (url.pathname !== "/") return null;
  return url.origin;
}
