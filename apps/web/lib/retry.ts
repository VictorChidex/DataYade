/** Seconds between tries when the server can't be reached at all: about 15 s in all, enough for a restart. */
export const UNREACHABLE_DELAYS_MS = [500, 1000, 2000, 4000, 8000];

/**
 * Run `attempt` again while it fails with a network error (the server is restarting or briefly down), waiting the
 * given delays between tries. Any answer from the server, even a refusal, ends it at once: a "not signed in" answer
 * means that, but "couldn't reach the server" must not be read as signed out.
 */
export async function whileUnreachable<T>(attempt: () => Promise<T>, delays: number[] = UNREACHABLE_DELAYS_MS,
                                          sleep: (ms: number) => Promise<void> = ms => new Promise(r => setTimeout(r, ms))): Promise<T> {
  for (let i = 0; ; i++) {
    try {
      return await attempt();
    } catch (e) {
      if (i >= delays.length) throw e;
      await sleep(delays[i]);
    }
  }
}
