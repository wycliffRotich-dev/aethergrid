// The step of the demo build that refuses to make a page without an origin
// the page accepts (ADR 0125). ADR 0117, decision 3, has a page with no
// origin say that the record could not be read; this step keeps such a
// page from being built. The rule is passed in, so the build and the client
// apply the same one.

export const DEMO_ORIGIN_VARIABLE = "AETHERGRID_DEMO_API_ORIGIN";

export type OriginRule = (value: string) => string | null;

export function checkBuildOrigin(value: unknown, rule: OriginRule): string {
  if (typeof value !== "string" || value === "") {
    throw new Error(
      `${DEMO_ORIGIN_VARIABLE} is not set. Build the demo with the origin it is served from (ADR 0119).`,
    );
  }
  const origin = rule(value);
  if (origin === null) {
    throw new Error(
      `${DEMO_ORIGIN_VARIABLE} must be an https origin with no path, query, fragment or credentials, or http on this machine.`,
    );
  }
  return origin;
}

export interface OriginPlugin {
  name: string;
  apply: "build";
  configResolved: (config: { env: Record<string, unknown> }) => void;
}

export function requireOrigin(rule: OriginRule): OriginPlugin {
  return {
    name: "aethergrid-demo-origin",
    apply: "build",
    configResolved(config) {
      checkBuildOrigin(config.env[DEMO_ORIGIN_VARIABLE], rule);
    },
  };
}
