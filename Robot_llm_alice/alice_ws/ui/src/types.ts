export type EventLogItem = {
  seq: number;
  type: string;
  timestamp: number;
  session_id: string;
  task_id: string | null;
  data: Record<string, unknown>;
};

export type WorkflowNode = {
  id: string;
  label?: string;
  layer?: string;
};

export type WorkflowEdge = {
  id: string;
  source: string;
  target: string;
  label?: string;
};

