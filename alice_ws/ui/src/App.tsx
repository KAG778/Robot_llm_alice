import { useEffect, useMemo, useRef, useState } from "react";
import ReactFlow, { Background, Controls, type Edge, type Node } from "reactflow";
import "reactflow/dist/style.css";

import type { EventLogItem, WorkflowEdge, WorkflowNode } from "./types";
import { layoutNodes } from "./layout";

const DEFAULT_SSE_URL = "http://127.0.0.1:8000/events/stream";

type SourceMode = "sse" | "file";

function toFlow(
  workflowNodes: WorkflowNode[],
  workflowEdges: WorkflowEdge[]
): { nodes: Node[]; edges: Edge[] } {
  const positioned = layoutNodes(workflowNodes);
  const nodes: Node[] = positioned.map((n) => ({
    id: n.id,
    position: { x: n.x, y: n.y },
    data: { label: n.label },
    style: {
      border: "1px solid #d1d5db",
      borderRadius: 10,
      padding: 10,
      background: "#ffffff",
      width: 190
    }
  }));
  const edges: Edge[] = workflowEdges.map((e) => ({
    id: e.id,
    source: e.source,
    target: e.target,
    label: e.label,
    animated: false
  }));
  return { nodes, edges };
}

export default function App() {
  const [mode, setMode] = useState<SourceMode>("sse");
  const [sseUrl, setSseUrl] = useState("/events/stream");
  const [connected, setConnected] = useState(false);
  const [lastSeq, setLastSeq] = useState<number | null>(null);
  const [events, setEvents] = useState<EventLogItem[]>([]);
  const [workflow, setWorkflow] = useState<{ nodes: WorkflowNode[]; edges: WorkflowEdge[] }>({
    nodes: [],
    edges: []
  });

  const esRef = useRef<EventSource | null>(null);

  useEffect(() => {
    setConnected(false);
    if (esRef.current) esRef.current.close();
    esRef.current = null;

    if (mode !== "sse") return;

    const es = new EventSource(sseUrl);
    esRef.current = es;

    es.onopen = () => setConnected(true);
    es.onerror = () => setConnected(false);
    es.onmessage = (msg) => {
      try {
        const item = JSON.parse(msg.data) as EventLogItem;
        handleIncoming(item);
      } catch {
        // ignore
      }
    };

    return () => {
      es.close();
      esRef.current = null;
    };
  }, [mode, sseUrl]);

  useEffect(() => {
    if (mode !== "file") return;

    let canceled = false;
    let since = lastSeq ?? 0;

    async function loadSnapshot() {
      try {
        const res = await fetch("/__obs/snapshot");
        if (!res.ok) return;
        const data = (await res.json()) as { nodes?: WorkflowNode[]; edges?: WorkflowEdge[] };
        if (!canceled) {
          setWorkflow({ nodes: data.nodes ?? [], edges: data.edges ?? [] });
        }
      } catch {
        // ignore
      }
    }

    async function poll() {
      try {
        const res = await fetch(`/__obs/events?since=${since}&limit=500`);
        if (!res.ok) return;
        const payload = (await res.json()) as { events?: EventLogItem[]; next_since?: number };
        const incoming = payload.events ?? [];
        for (const item of incoming) {
          handleIncoming(item);
          since = item.seq;
        }
        if (typeof payload.next_since === "number") since = payload.next_since;
        if (!canceled) setConnected(true);
      } catch {
        if (!canceled) setConnected(false);
      }
    }

    void loadSnapshot();
    void poll();
    const id = window.setInterval(() => void poll(), 500);

    return () => {
      canceled = true;
      window.clearInterval(id);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode]);

  function handleIncoming(item: EventLogItem) {
    setLastSeq(item.seq);
    setEvents((prev) => [item, ...prev].slice(0, 200));
    if (item.type === "workflow_snapshot") {
      const data = item.data as unknown as {
        nodes?: WorkflowNode[];
        edges?: WorkflowEdge[];
      };
      setWorkflow({
        nodes: data.nodes ?? [],
        edges: data.edges ?? []
      });
    }
  }

  const flow = useMemo(() => toFlow(workflow.nodes, workflow.edges), [workflow]);

  return (
    <div className="app">
      <ReactFlow nodes={flow.nodes} edges={flow.edges} fitView>
        <Background />
        <Controls />
      </ReactFlow>

      <div className="panel">
        <h2>连接</h2>
        <div className="kv">
          <div className="k">模式</div>
          <div>
            <select
              value={mode}
              onChange={(e) => setMode(e.target.value as SourceMode)}
              style={{
                width: "100%",
                fontSize: 12,
                padding: "6px 8px",
                borderRadius: 8,
                border: "1px solid #d1d5db"
              }}
            >
              <option value="sse">SSE（后端 8000）</option>
              <option value="file">文件轮询（Vite 5173）</option>
            </select>
          </div>
          <div className="k">SSE URL</div>
          <input
            value={sseUrl}
            onChange={(e) => setSseUrl(e.target.value)}
            disabled={mode !== "sse"}
            style={{
              width: "100%",
              fontSize: 12,
              padding: "6px 8px",
              borderRadius: 8,
              border: "1px solid #d1d5db"
            }}
          />
          <div className="k">状态</div>
          <div>
            <span className="badge">{connected ? "CONNECTED" : "DISCONNECTED"}</span>
          </div>
          <div className="k">Last seq</div>
          <div>{lastSeq ?? "-"}</div>
        </div>

        <h2>事件（最近 200）</h2>
        <div className="events">
          {events.map((e) => (
            <div key={e.seq}>
              {e.seq} {new Date(e.timestamp * 1000).toLocaleTimeString()} [{e.type}]
              {"\n"}
              {JSON.stringify(e.data)}
              {"\n"}
              {"\n"}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
