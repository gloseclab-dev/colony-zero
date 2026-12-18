import type { EventStore } from './eventStore.js';
import type { RuntimeEvent } from '../types';
export function replayEventsAfter(
  store: EventStore,
  fetchPage: (after: number) => Promise<RuntimeEvent[]>,
  startingSequence: number,
  options?: { pageSize?: number; maxPages?: number },
): Promise<{ cursor: number; received: number }>;
