import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import fs from "node:fs";
import path from "node:path";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    middlewareMode: false,
    proxy: (() => {
      const target = process.env.OBS_TARGET ?? "http://127.0.0.1:8000";
      return {
        "/health": { target, changeOrigin: true },
        "/events": { target, changeOrigin: true },
        "/events/stream": { target, changeOrigin: true }
      };
    })()
  },
  configureServer(server) {
    const repoRoot = path.resolve(__dirname, "..");
    const eventsPath = path.join(repoRoot, "docs", "obs-events.jsonl");
    const snapshotPath = path.join(repoRoot, "docs", "workflow_snapshot.json");

    server.middlewares.use("/__obs/snapshot", (req, res) => {
      try {
        const raw = fs.readFileSync(snapshotPath, "utf-8");
        res.setHeader("Content-Type", "application/json; charset=utf-8");
        res.end(raw);
      } catch {
        res.statusCode = 404;
        res.setHeader("Content-Type", "application/json; charset=utf-8");
        res.end(JSON.stringify({ error: "snapshot_not_found", path: snapshotPath }));
      }
    });

    server.middlewares.use("/__obs/events", (req, res) => {
      const url = new URL(req.url ?? "", "http://localhost");
      const since = Number(url.searchParams.get("since") ?? "0");
      const limit = Number(url.searchParams.get("limit") ?? "500");

      let lines: string[] = [];
      try {
        const raw = fs.readFileSync(eventsPath, "utf-8");
        lines = raw.split("\n").filter(Boolean);
      } catch {
        res.statusCode = 200;
        res.setHeader("Content-Type", "application/json; charset=utf-8");
        res.end(JSON.stringify({ events: [], next_since: since, path: eventsPath }));
        return;
      }

      const events: any[] = [];
      let nextSince = since;
      for (const line of lines) {
        try {
          const ev = JSON.parse(line);
          if (typeof ev?.seq === "number" && ev.seq > since) {
            events.push(ev);
            nextSince = ev.seq;
            if (events.length >= limit) break;
          }
        } catch {
          // ignore bad lines
        }
      }

      res.setHeader("Content-Type", "application/json; charset=utf-8");
      res.end(JSON.stringify({ events, next_since: nextSince }));
    });
  }
});
