import { useSyncExternalStore } from 'react';
import { createRuntimeStore } from './eventStore.js';

export const runtimeStore = createRuntimeStore();
export function useRuntimeState() {
  return useSyncExternalStore(runtimeStore.subscribe, runtimeStore.getSnapshot, runtimeStore.getSnapshot);
}
