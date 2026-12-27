import type { LinkProblem } from "../shared/messages";

interface Status {
  backend_version: string;
  extension: { online: boolean; warnings?: { conn?: string; code?: string }[] };
  queues: Record<string, { paused_for_s?: number }>;
  platforms: object;
}

type Inspection = { port: number | null; problem: LinkProblem | null; data?: Status };

// The manifest allows HTTP on 127.0.0.1. Never turn an advanced WebSocket setting
// into a new cross-origin request, and never copy it into a prompt.
export function inspectAddress(value: string): { port: number | null; problem: LinkProblem | null } {
  try {
    const u = new URL(value);
    if (u.protocol !== "ws:" && u.protocol !== "wss:") return { port: null, problem: "address" };
    if (u.username || u.password || u.hash || u.search || u.pathname !== "/ws/extension" ||
        u.hostname !== "127.0.0.1" || u.protocol !== "ws:") return { port: null, problem: "custom" };
    const port = Number(u.port || 80);
    return port > 0 ? { port, problem: null } : { port: null, problem: "address" };
  } catch {
    return { port: null, problem: "address" };
  }
}

export async function inspectBackend(address: string, fetcher = fetch): Promise<Inspection> {
  const { port, problem } = inspectAddress(address);
  if (!port) return { port, problem };
  try {
    const res = await fetcher(`http://127.0.0.1:${port}/api/v1/status`, {
      credentials: "omit", redirect: "error", cache: "no-store", signal: AbortSignal.timeout(1400),
    });
    if ([401, 403].includes(res.status)) return { port, problem: "auth" };
    if (!res.ok) return { port, problem: "unexpected" };
    const body = await res.json();
    const data = body?.data;
    if (body?.success !== true || typeof data?.backend_version !== "string" ||
        typeof data.extension?.online !== "boolean" || !data.queues || !data.platforms) {
      return { port, problem: "unexpected" };
    }
    return { port, problem: null, data };
  } catch (err) {
    if (err instanceof SyntaxError) return { port, problem: "unexpected" };
    const timedOut = err instanceof Error && ["TimeoutError", "AbortError"].includes(err.name);
    return { port, problem: timedOut ? "timeout" : "offline" };
  }
}
