interface CacheEntry<T> {
  value: T;
  expiresAt: number;
}

const DEFAULT_TTL_MS = 3 * 60 * 1000;
const responseCache = new Map<string, CacheEntry<unknown>>();
const inflightRequests = new Map<string, Promise<unknown>>();

export function buildCacheKey(
  namespace: string,
  params: Record<string, string | number | boolean | undefined | null>
): string {
  const sorted = Object.keys(params)
    .sort()
    .filter((k) => params[k] !== undefined && params[k] !== null && params[k] !== '')
    .map((k) => `${k}=${encodeURIComponent(String(params[k]))}`)
    .join('&');
  return sorted ? `${namespace}?${sorted}` : namespace;
}

export function getCachedValue<T>(key: string): T | undefined {
  const entry = responseCache.get(key);
  if (!entry) return undefined;
  if (Date.now() > entry.expiresAt) {
    responseCache.delete(key);
    return undefined;
  }
  return entry.value as T;
}

export function setCachedValue<T>(key: string, value: T, ttlMs = DEFAULT_TTL_MS): void {
  responseCache.set(key, {
    value,
    expiresAt: Date.now() + ttlMs,
  });
}

export function invalidateCache(prefix?: string): void {
  if (!prefix) {
    responseCache.clear();
    return;
  }
  for (const key of responseCache.keys()) {
    if (key.startsWith(prefix)) {
      responseCache.delete(key);
    }
  }
}

export interface CachedFetchOptions {
  ttlMs?: number;
  force?: boolean;
}

export async function cachedFetch<T>(
  key: string,
  fetcher: () => Promise<T>,
  options: CachedFetchOptions = {}
): Promise<T> {
  const { ttlMs = DEFAULT_TTL_MS, force = false } = options;

  if (!force) {
    const cached = getCachedValue<T>(key);
    if (cached !== undefined) {
      return cached;
    }
  }

  const existing = inflightRequests.get(key) as Promise<T> | undefined;
  if (existing && !force) {
    return existing;
  }

  const promise = fetcher()
    .then((res) => {
      setCachedValue(key, res, ttlMs);
      return res;
    })
    .finally(() => {
      inflightRequests.delete(key);
    });

  inflightRequests.set(key, promise);
  return promise;
}
