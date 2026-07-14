import type { WorkflowNode } from "./types";

const LAYER_X: Record<string, number> = {
  L1: 0,
  L2: 1,
  L3: 2,
  Flow: 3
};

export function layoutNodes(nodes: WorkflowNode[]) {
  const groups = new Map<number, WorkflowNode[]>();
  for (const n of nodes) {
    const idx = LAYER_X[n.layer ?? ""] ?? 4;
    const arr = groups.get(idx) ?? [];
    arr.push(n);
    groups.set(idx, arr);
  }

  const out: Array<{ id: string; x: number; y: number; label: string }> = [];
  for (const [xIdx, arr] of [...groups.entries()].sort((a, b) => a[0] - b[0])) {
    arr.sort((a, b) => a.id.localeCompare(b.id));
    arr.forEach((n, i) => {
      out.push({
        id: n.id,
        x: 40 + xIdx * 260,
        y: 40 + i * 110,
        label: n.label ?? n.id
      });
    });
  }
  return out;
}

