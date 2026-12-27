import { pagePlatforms } from "./catalog";
import type { PageAction, PagePlatform } from "./types";

export function currentPagePlatform(hostname = location.hostname): PagePlatform | undefined {
  return pagePlatforms.find((p) => p.hosts.some((h) => (h.startsWith(".") ? hostname === h.slice(1) || hostname.endsWith(h) : hostname === h)));
}

export function platformAction(platformId: string, action: string): PageAction | undefined {
  return pagePlatforms.find((p) => p.id === platformId)?.actions[action];
}

export { pagePlatformActions } from "./catalog";
export type { PageAction, PageActionContext, PagePlatform } from "./types";
