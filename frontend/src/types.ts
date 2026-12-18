export type RuntimeStatus = 'connecting' | 'live' | 'reconnecting' | 'disconnected' | 'error';

export interface Agent {
  id: string;
  name: string;
  role: string;
  lifecycle_state: string;
  permission_profile: string;
  personality: { voice: string; traits: string[]; visual_accent: string };
  workstation: string;
  current_task: { id: string; title: string } | null;
}

export interface WorldState {
  agent_id: string;
  state: string;
  activity: string;
  workstation: string;
  position: { x: number; y: number; z: number };
  updated_at: string;
}

export interface Mission {
  id: string;
  title: string;
  status: string;
  created_at: string;
  updated_at: string;
  started_at?: string | null;
  completed_at?: string | null;
  execution_duration_seconds?: number | null;
  input: Record<string, unknown>;
  result: Record<string, unknown> | null;
}

export interface HealthStatus {
  status: string;
  mode: string;
  provider: string;
  model: string;
}

export interface ColonyMessage {
  sequence: number;
  id: string;
  type: string;
  sender_id: string;
  recipient_id: string;
  correlation_id: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface RuntimeEvent {
  sequence: number;
  id: string;
  type: string;
  task_id: string | null;
  agent_id: string | null;
  payload: Record<string, unknown>;
  occurred_at: string;
}

export interface MemoryRecord {
  id: string;
  agent_id: string;
  author_agent_id?: string;
  scope?: 'private' | 'collective';
  kind: string;
  content: Record<string, unknown>;
  source_ref: string | null;
  confidence: number | null;
  confidence_value?: number | null;
  confidence_label?: 'low' | 'medium' | 'high' | null;
  confidence_basis?: string | null;
  owner_agent_id?: string;
  source_mission_id?: string | null;
  evidence_references?: string[];
  uncertainty?: string[];
  review_status?: string;
  governance_status?: 'active' | 'quarantined' | 'revoked' | 'deleted';
  retrieval_status?: 'active' | 'revoked' | 'deleted';
  legacy_confidence_value?: number | null;
  created_at: string;
  expires_at: string | null;
}

export interface ActivityRecord {
  id: string;
  task_id: string | null;
  task_title: string | null;
  type: string;
  details: Record<string, unknown>;
  created_at: string;
}
