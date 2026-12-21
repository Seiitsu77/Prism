/**
 * Generate a unique identifier for Prism API requests and feedback events.
 * Always uses Web Crypto randomUUID() in browsers and Node 20+.
 */
export function createId(): string {
  return globalThis.crypto.randomUUID();
}
