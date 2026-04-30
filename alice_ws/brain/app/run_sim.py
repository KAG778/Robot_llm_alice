import os
import time
import json
from pathlib import Path
from brain.flows.main_flow import create_main_flow
from brain.store.shared_store import SharedStore
from brain.schemas.instruction import Instruction
from brain.schemas.state import BrainState, BrainStatus
from brain.observability.event_log import InMemoryEventLog
from brain.observability.http_server import start_observability_server_in_thread
from brain.observability.emit import emit_workflow_snapshot
from brain.interfaces.ros2_sim.clock import SimClock
from brain.interfaces.ros2_sim.scheduler import SimScheduler
from brain.interfaces.ros2_sim.actions import ActionBus
from brain.interfaces.ros2_sim.topics import TopicBus
from brain.interfaces.controller_ports import Ros2SimControllerPort
from brain.knowledge.rag_stub import create_default_stub_rags
from brain.llm.qwen_client import QwenChatClient
from brain.schemas.actions import ControllerFeedback
from brain.config.env import load_dotenv


def run_basic_scenario():
    """Run basic fetch_object scenario"""

    # Setup
    load_dotenv()
    clock = SimClock()
    scheduler = SimScheduler(clock)
    topic_bus = TopicBus(scheduler)
    action_bus = ActionBus(scheduler, topic_bus=topic_bus)
    controller_port = Ros2SimControllerPort(action_bus)

    # Register fake controller
    def fake_controller(goal_id, goal, send_feedback, set_result):
        print(f"[Controller] Received goal {goal_id}: {goal}")
        task_id = goal.get("task_id") if isinstance(goal, dict) else None
        if task_id:
            send_feedback({"task_id": task_id, "goal_id": goal_id,
                           "status": "RUNNING", "progress": 0.1})
            send_feedback({"task_id": task_id, "goal_id": goal_id,
                           "status": "SUCCEEDED", "progress": 1.0})
            set_result({"task_id": task_id, "goal_id": goal_id,
                        "status": "SUCCEEDED"})
            # 发布 SkillDAG 完成信号
            topic_bus.publish("/controller/skill_dag_complete", {
                "header": {"stamp": clock.now(), "frame_id": ""},
                "task_id": task_id,
                "status": "completed",
            })

    action_bus.register_server("/controller/execute_action_sequence", fake_controller)

    # Initialize shared store
    store = SharedStore()
    shared = store.get_dict()

    rags = create_default_stub_rags()
    llm = None
    try:
        llm = QwenChatClient.from_env()
    except Exception:
        llm = None

    shared["ports"] = {
        "controller": controller_port,
        "topic_bus": topic_bus,
        "scheduler": scheduler,
        "safety_rag": rags["safety_rag"],
        "sop_rag": rags["sop_rag"],
        "llm": llm,
    }

    # Observability (event stream for UI)
    persist_path = os.getenv("OBS_PERSIST_PATH")
    if not persist_path:
        persist_path = "docs/obs-events.jsonl"
    event_log = InMemoryEventLog(persist_path=persist_path)
    shared["ports"]["event_log"] = event_log

    # Setup initial state
    shared["Global_State"] = {
        "brain_state": BrainState(status=BrainStatus.IDLE)
    }
    shared["current_instruction"] = Instruction(
        type="text",
        content=os.getenv("SCENARIO_INSTRUCTION", "拿那个蓝色盒子给我"),
        timestamp=clock.now(),
        session_id="scenario_001"
    )
    topic_bus.publish("/brain/input/instruction", shared["current_instruction"])
    event_log.append(
        type="input",
        session_id=shared["current_instruction"].session_id,
        timestamp=shared["current_instruction"].timestamp,
        data={"instruction": shared["current_instruction"].model_dump()},
    )

    # Optional local HTTP server for polling/SSE (React UI can connect to it)
    if os.getenv("OBS_HTTP_ENABLE", "0") == "1":
        host = os.getenv("OBS_HTTP_HOST", "127.0.0.1")
        port = int(os.getenv("OBS_HTTP_PORT", "8000"))
        try:
            start_observability_server_in_thread(event_log=event_log, host=host, port=port)
        except PermissionError as e:
            print(f"[OBS] Failed to start HTTP/SSE server: {e}")
            print("[OBS] Falling back to file persistence only. UI can read `docs/obs-events.jsonl` via Vite proxy.")
        except OSError as e:
            print(f"[OBS] Failed to start HTTP/SSE server: {e}")
            print("[OBS] Falling back to file persistence only. UI can read `docs/obs-events.jsonl` via Vite proxy.")

    # Publish a starter workflow snapshot (static graph for MVP)
    session_id = shared["current_instruction"].session_id
    nodes = [
        {"id": "L1_EntityLinker", "label": "L1 EntityLinker", "layer": "L1"},
        {"id": "L1_IntentRefiner", "label": "L1 IntentRefiner", "layer": "L1"},
        {"id": "L2_ConflictAnalyzer", "label": "L2 ConflictAnalyzer", "layer": "L2"},
        {"id": "L2_SafetyValidator", "label": "L2 SafetyValidator", "layer": "L2"},
        {"id": "L3_SkillScheduler", "label": "L3 SkillScheduler", "layer": "L3"},
        {"id": "L3_SkillExecutor", "label": "L3 SkillExecutor", "layer": "L3"},
        {"id": "L3_Listener", "label": "L3 DAG Listener", "layer": "L3"},
        {"id": "L3_FeedbackHandler", "label": "L3 FeedbackHandler", "layer": "L3"},
        {"id": "L3_Replanner", "label": "L3 Replanner", "layer": "L3"},
        {"id": "Flow_Clarification", "label": "Flow Clarification", "layer": "Flow"},
        {"id": "Flow_Safety", "label": "Flow Safety", "layer": "Flow"},
        {"id": "Flow_Replan", "label": "Flow Replan", "layer": "Flow"},
    ]
    edges = [
        {"id": "e1", "source": "L1_EntityLinker", "target": "L1_IntentRefiner"},
        {"id": "e2", "source": "L1_IntentRefiner", "target": "L2_ConflictAnalyzer"},
        {"id": "e3", "source": "L2_ConflictAnalyzer", "target": "Flow_Clarification", "label": "clarify"},
        {"id": "e4", "source": "L2_ConflictAnalyzer", "target": "Flow_Replan", "label": "override"},
        {"id": "e5", "source": "L2_ConflictAnalyzer", "target": "L2_SafetyValidator"},
        {"id": "e6", "source": "L2_SafetyValidator", "target": "Flow_Clarification", "label": "clarify"},
        {"id": "e7", "source": "L2_SafetyValidator", "target": "Flow_Safety", "label": "invalid"},
        {"id": "e8", "source": "L2_SafetyValidator", "target": "L3_SkillScheduler"},
        {"id": "e9", "source": "L3_SkillScheduler", "target": "L3_SkillExecutor", "label": "execute"},
        {"id": "e10", "source": "L3_SkillScheduler", "target": "L3_Listener", "label": "wait"},
        {"id": "e11", "source": "L3_SkillExecutor", "target": "L3_Listener"},
        {"id": "e12", "source": "L3_Listener", "target": "L3_FeedbackHandler", "label": "feedback"},
        {"id": "e13", "source": "L3_Listener", "target": "L3_SkillScheduler", "label": "dag_complete"},
        {"id": "e14", "source": "L3_FeedbackHandler", "target": "L3_SkillScheduler", "label": "continue/task_completed"},
        {"id": "e15", "source": "L3_FeedbackHandler", "target": "L3_Replanner", "label": "replan"},
        {"id": "e16", "source": "L3_Replanner", "target": "L3_SkillExecutor", "label": "retry/substitute"},
        {"id": "e17", "source": "L3_Replanner", "target": "L3_SkillScheduler", "label": "skip"},
        {"id": "e18", "source": "Flow_Replan", "target": "L3_SkillExecutor", "label": "execute"},
    ]
    emit_workflow_snapshot(shared, nodes=nodes, edges=edges, session_id=session_id)
    snapshot_path = Path(os.getenv("OBS_SNAPSHOT_PATH") or "docs/workflow_snapshot.json")
    snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    snapshot_path.write_text(
        json.dumps({"workflow_id": "main_flow", "nodes": nodes, "edges": edges}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    def _on_feedback(msg):
        try:
            shared["latest_controller_feedback"] = ControllerFeedback.model_validate(msg)
        except Exception:
            shared["latest_controller_feedback"] = None

    action_bus.subscribe_feedback("/controller/execute_action_sequence", _on_feedback)

    # Create and run flow (L3 循环由 flow 内部的 listener 节点驱动)
    flow = create_main_flow()
    flow.run(shared)

    # Print results
    print(f"\n=== Scenario Results ===")
    print(f"Final state: {shared['Global_State']['brain_state'].status}")
    print(f"Intent: {shared.get('current_intent')}")
    print(f"Action sequence: {shared.get('current_action_sequence')}")
    print(f"Audit log entries: {len(shared.get('audit_log', []))}")

    obs_http_enabled = os.getenv("OBS_HTTP_ENABLE", "0") == "1"
    obs_block_env = os.getenv("OBS_BLOCK")
    should_block = (obs_block_env == "1") or (obs_http_enabled and obs_block_env is None)
    if should_block:
        print("[OBS] Blocking enabled (OBS_BLOCK=1). Press Ctrl+C to exit.")
        try:
            while True:
                time.sleep(1.0)
        except KeyboardInterrupt:
            return


if __name__ == "__main__":
    run_basic_scenario()
  