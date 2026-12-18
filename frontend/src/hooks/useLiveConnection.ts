import { useEffect } from 'react';
import { api, loadSnapshot } from '../api/client';
import { runtimeStore } from '../state/runtimeStore';
import { replayEventsAfter } from '../state/eventReplay.js';
import { reconnectDelay } from '../state/connectionPolicy.js';
import type { RuntimeEvent } from '../types';
import { operatorProtocols } from '../api/operatorSession.js';

async function resynchronize() {
  const previousSequence = runtimeStore.getSnapshot().lastSequence;
  const snapshot = await loadSnapshot();
  runtimeStore.replaceSnapshot(snapshot);
  if (previousSequence === null) return;
  await replayEventsAfter(runtimeStore, api.eventsAfter, previousSequence, { pageSize: 500, maxPages: 5 });
}

export function useLiveConnection() {
  useEffect(() => {
    let stopped = false;
    let socket: WebSocket | null = null;
    let retryTimer: number | undefined;
    let stableTimer: number | undefined;
    let attempts = 0;
    let syncing: Promise<void> | null = null;
    const safeResynchronize = () => {
      if (!syncing) syncing = resynchronize().finally(() => { syncing = null; });
      return syncing;
    };

    const connect = () => {
      if (stopped) return;
      runtimeStore.setStatus(attempts === 0 ? 'connecting' : 'reconnecting');
      socket = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/v1/colony`, operatorProtocols());
      socket.onopen = () => {
        runtimeStore.setStatus('live');
        runtimeStore.setError(null);
        stableTimer = window.setTimeout(() => { attempts = 0; }, 15_000);
        void safeResynchronize().catch((error: Error) => runtimeStore.setError(error.message));
      };
      socket.onmessage = (message) => {
        try {
          const data = JSON.parse(message.data) as RuntimeEvent | { type: 'resync'; events: RuntimeEvent[] };
          if (data.type === 'resync' && 'events' in data) {
            for (const event of data.events) runtimeStore.ingestEvent(event);
            void safeResynchronize().catch((error: Error) => runtimeStore.setError(error.message));
            return;
          }
          const event = data as RuntimeEvent;
          const result = runtimeStore.ingestEvent(event, { animate: true });
          if (result.gap) {
            void safeResynchronize().catch((error: Error) => runtimeStore.setError(error.message));
          }
          if (event.type.startsWith('task.')) {
            if (event.task_id) void api.task(event.task_id).then((task) => runtimeStore.upsert('tasks', task));
            void api.tasks().then((tasks) => runtimeStore.setResource('tasks', tasks));
          }
          if (['task.completed', 'task.failed', 'task.cancelled'].includes(event.type)) {
            void Promise.all([api.agents(), api.world()]).then(([agents, world]) => {
              runtimeStore.setResource('agents', agents);
              runtimeStore.setResource('world', world, 'agent_id');
            });
          }
          if (event.type === 'task.completed') void api.memories().then((items) => runtimeStore.setResource('memories', items));
        } catch {
          runtimeStore.setError('The live runtime sent an unreadable event. REST resynchronization is available.');
        }
      };
      socket.onerror = () => socket?.close();
      socket.onclose = () => {
        if (stableTimer) window.clearTimeout(stableTimer);
        if (stopped) return;
        runtimeStore.setStatus('reconnecting');
        attempts += 1;
        const delay = reconnectDelay(attempts);
        retryTimer = window.setTimeout(connect, delay);
      };
    };

    connect();
    return () => {
      stopped = true;
      if (retryTimer) window.clearTimeout(retryTimer);
      if (stableTimer) window.clearTimeout(stableTimer);
      socket?.close(1000, 'View closed');
      runtimeStore.setStatus('disconnected');
    };
  }, []);
}
