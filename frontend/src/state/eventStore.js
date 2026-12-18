const LIMITS = { agents: 8, world: 8, tasks: 200, messages: 500, events: 500, memories: 200 };

export function mergeEvents(existing, incoming, limit = LIMITS.events) {
  const bySequence = new Map();
  for (const event of [...existing, ...incoming]) {
    if (Number.isInteger(event?.sequence)) bySequence.set(event.sequence, event);
  }
  return [...bySequence.values()].sort((a, b) => a.sequence - b.sequence).slice(-limit);
}

export function detectSequenceGap(previousSequence, nextSequence) {
  if (!Number.isInteger(nextSequence) || previousSequence == null || nextSequence <= previousSequence + 1) {
    return null;
  }
  return { from: previousSequence + 1, to: nextSequence - 1 };
}

function mergeRecords(existing, incoming, key, limit) {
  const byKey = new Map();
  for (const item of [...existing, ...incoming]) if (item?.[key] != null) byKey.set(item[key], item);
  return [...byKey.values()].slice(-limit);
}

function unresolvedGaps(gaps, events) {
  const sequences = new Set(events.map((event) => event.sequence));
  const unresolved = [];
  for (const gap of gaps) {
    if (gap.to < gap.from) continue;
    if (gap.to - gap.from + 1 > 10_000) { unresolved.push(gap); continue; }
    let missingStart = null;
    for (let sequence = gap.from; sequence <= gap.to + 1; sequence += 1) {
      const missing = sequence <= gap.to && !sequences.has(sequence);
      if (missing && missingStart === null) missingStart = sequence;
      if (!missing && missingStart !== null) {
        unresolved.push({ from: missingStart, to: sequence - 1 });
        missingStart = null;
      }
    }
  }
  const merged = [];
  for (const gap of unresolved.sort((left, right) => left.from - right.from)) {
    const previous = merged.at(-1);
    if (previous && gap.from <= previous.to + 1) previous.to = Math.max(previous.to, gap.to);
    else merged.push({ ...gap });
  }
  return merged.slice(-20);
}

function applyAgentState(agents, world, event) {
  const agentId = event.agent_id;
  const nextState = event.payload?.state;
  if (!agentId || typeof nextState !== 'string') return { agents, world };
  const nextAgents = agents.map((agent) => agent.id === agentId ? {
    ...agent,
    lifecycle_state: nextState,
    ...(nextState === 'IDLE' || nextState === 'PAUSED' ? { current_task: null } : {}),
  } : agent);
  const nextWorld = world.map((item) => item.agent_id === agentId ? {
    ...item,
    state: nextState,
    activity: typeof event.payload.activity === 'string' ? event.payload.activity : item.activity,
    updated_at: event.occurred_at,
  } : item);
  return { agents: nextAgents, world: nextWorld };
}

export function createRuntimeStore() {
  let state = {
    agents: [], world: [], tasks: [], messages: [], events: [], memories: [],
    status: 'connecting', error: null, sequenceGaps: [], lastSequence: null,
    lastLiveMessageId: null, liveMessages: [], mode: 'mock', provider: 'mock', model: 'deterministic-mock-v1',
    agentStateCursors: {},
  };
  const listeners = new Set();
  const notify = () => listeners.forEach((listener) => listener());
  const patch = (values) => { state = { ...state, ...values }; notify(); };

  function setResource(name, items, key = 'id') {
    const limit = LIMITS[name];
    if (!limit || !Array.isArray(items)) return;
    patch({ [name]: mergeRecords([], items, key, limit) });
  }

  function ingestEvent(event, { animate = false } = {}) {
    if (!Number.isInteger(event?.sequence)) return { duplicate: true, gap: null };
    if (state.events.some((item) => item.sequence === event.sequence)) return { duplicate: true, gap: null };
    const gap = detectSequenceGap(state.lastSequence, event.sequence);
    const events = mergeEvents(state.events, [event]);
    const update = { events, lastSequence: Math.max(state.lastSequence ?? 0, event.sequence) };
    if (gap) update.sequenceGaps = [...state.sequenceGaps, gap].slice(-20);
    update.sequenceGaps = unresolvedGaps(update.sequenceGaps ?? state.sequenceGaps, events);
    if (event.type === 'message.created' && event.payload?.id) {
      const message = event.payload;
      const normalized = {
        sequence: event.sequence,
        id: message.id,
        type: message.type,
        sender_id: message.sender,
        recipient_id: message.recipient,
        correlation_id: message.correlation_id,
        payload: message.payload ?? {},
        created_at: message.created_at ?? event.occurred_at,
      };
      update.messages = mergeRecords(state.messages, [normalized], 'id', LIMITS.messages);
      if (animate && event.sequence > (state.lastSequence ?? -1) && !state.messages.some((item) => item.id === normalized.id)) {
        update.lastLiveMessageId = normalized.id;
        update.liveMessages = [...state.liveMessages.filter((item) => item.id !== normalized.id),
          { id: normalized.id, receivedAt: Date.now() }].slice(-12);
      }
    }
    if (event.type === 'agent.state' && event.agent_id) {
      const previous = state.agentStateCursors[event.agent_id] ?? 0;
      if (event.sequence > previous) {
        update.agentStateCursors = { ...state.agentStateCursors, [event.agent_id]: event.sequence };
        const currentWorld = (update.world ?? state.world).find((item) => item.agent_id === event.agent_id);
        const worldTime = Date.parse(currentWorld?.updated_at ?? '');
        const eventTime = Date.parse(event.occurred_at ?? '');
        if (!(Number.isFinite(worldTime) && Number.isFinite(eventTime) && eventTime <= worldTime)) {
          const resources = applyAgentState(update.agents ?? state.agents, update.world ?? state.world, event);
          update.agents = resources.agents;
          update.world = resources.world;
        }
      }
    }
    patch(update);
    return { duplicate: false, gap };
  }

  function replaceSnapshot(snapshot) {
    const nextEvents = mergeEvents(state.events, snapshot.events ?? []);
    const agents = mergeRecords([], snapshot.agents ?? [], 'id', LIMITS.agents);
    const world = mergeRecords([], snapshot.world ?? [], 'agent_id', LIMITS.world);
    const agentStateCursors = { ...state.agentStateCursors };
    const latestStateByAgent = new Map();
    for (const event of nextEvents) {
      if (event.type !== 'agent.state' || !event.agent_id) continue;
      const previous = latestStateByAgent.get(event.agent_id);
      if (!previous || event.sequence > previous.sequence) latestStateByAgent.set(event.agent_id, event);
    }
    for (const [agentId, event] of latestStateByAgent) {
      const snapshotState = world.find((item) => item.agent_id === agentId);
      const snapshotTime = Date.parse(snapshotState?.updated_at ?? '');
      const eventTime = Date.parse(event.occurred_at ?? '');
      // A lifecycle event can only supersede a REST state if it is newer. This
      // prevents older RUNNING events from undoing a persisted IDLE reset after
      // a task fails or is cancelled without an event from an older backend.
      if (Number.isFinite(snapshotTime) && Number.isFinite(eventTime) && eventTime <= snapshotTime) continue;
      agentStateCursors[agentId] = Math.max(agentStateCursors[agentId] ?? 0, event.sequence);
      const resources = applyAgentState(agents, world, event);
      for (let index = 0; index < agents.length; index += 1) agents[index] = resources.agents[index];
      for (let index = 0; index < world.length; index += 1) world[index] = resources.world[index];
    }
    const sequenceGaps = [...state.sequenceGaps];
    for (let i = 1; i < nextEvents.length; i += 1) {
      const gap = detectSequenceGap(nextEvents[i - 1].sequence, nextEvents[i].sequence);
      if (gap && !sequenceGaps.some((item) => item.from === gap.from && item.to === gap.to)) sequenceGaps.push(gap);
    }
    const remainingGaps = unresolvedGaps(sequenceGaps, nextEvents);
    patch({
      agents,
      world,
      agentStateCursors,
      tasks: mergeRecords([], snapshot.tasks ?? [], 'id', LIMITS.tasks),
      messages: mergeRecords(state.messages, snapshot.messages ?? [], 'id', LIMITS.messages),
      events: nextEvents,
      memories: mergeRecords([], snapshot.memories ?? [], 'id', LIMITS.memories),
      lastSequence: nextEvents.length ? Math.max(state.lastSequence ?? 0, nextEvents.at(-1).sequence) : state.lastSequence,
      sequenceGaps: remainingGaps,
      mode: snapshot.mode ?? state.mode,
      provider: snapshot.provider ?? state.provider,
      model: snapshot.model ?? state.model,
      error: null,
    });
  }

  function upsert(name, item, key = 'id') {
    const limit = LIMITS[name];
    if (!limit || !item?.[key]) return;
    patch({ [name]: mergeRecords(state[name], [item], key, limit) });
  }

  return {
    getSnapshot: () => state,
    subscribe(listener) { listeners.add(listener); return () => listeners.delete(listener); },
    setResource,
    setStatus(status) { patch(status === 'live' ? { status } : { status, liveMessages: [], lastLiveMessageId: null }); },
    setError(error) { patch({ error }); },
    replaceSnapshot,
    ingestEvent,
    upsert,
  };
}
