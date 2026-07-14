from __future__ import annotations

import os
import signal
import subprocess
import threading
from typing import Any, Dict, List, Optional, Tuple

from brain.scheduler.scripts.result import ScriptResult

_SCRIPT_DIR = "/home/user/juliet_control_522/src/robot_controller/scripts"
_OBJECT_SCRIPT_MAP = {
    "篮子": (f"{_SCRIPT_DIR}/nav_basket_lift_return.py",
            "帮您把篮子搬回来"),
    "水": (f"{_SCRIPT_DIR}/nav_fridge_grasp_return.py",
          "去冰箱帮您把水取过来"),
    "水杯": (f"{_SCRIPT_DIR}/nav_fridge_grasp_return.py",
            "去冰箱帮您把水杯拿过来"),
    "杯子": (f"{_SCRIPT_DIR}/nav_fridge_grasp_return.py",
            "去冰箱帮您把杯子拿过来"),
    "饮料": (f"{_SCRIPT_DIR}/nav_fridge_grasp_return.py",
            "去冰箱帮您取饮料"),
    "瓶子": (f"{_SCRIPT_DIR}/nav_fridge_grasp_return.py",
            "去冰箱帮您把瓶子拿过来"),
    "衣服": (f"{_SCRIPT_DIR}/nav_sofa_replay_basket.py",
            "去沙发那边帮您把衣服收到篮子里"),
    "衣物": (f"{_SCRIPT_DIR}/nav_sofa_replay_basket.py",
            "去沙发那边帮您把衣物收到篮子里"),
    "衣裳": (f"{_SCRIPT_DIR}/nav_sofa_replay_basket.py",
            "去沙发那边帮您把衣服收到篮子里"),
}

_ROS2_SETUP = (
    "conda deactivate 2>/dev/null; "
    "source /opt/ros/humble/setup.bash; "
    "source ~/juliet_control_522/install/setup.bash"
)

_queue_lock = threading.Lock()
_task_queue: List[Tuple[str, str]] = []  # [(script_path, object_name), ...]
_active_proc: Optional[subprocess.Popen] = None
_active_task: str = ""
_worker_running = False


def _kill_active():
    global _active_proc, _active_task
    if _active_proc is None:
        return
    try:
        if _active_proc.poll() is None:
            os.killpg(os.getpgid(_active_proc.pid), signal.SIGTERM)
            _active_proc.wait(timeout=3)
    except (ProcessLookupError, OSError):
        pass
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(_active_proc.pid), signal.SIGKILL)
        except (ProcessLookupError, OSError):
            pass
    _active_proc = None
    _active_task = ""


def _run_script(script_path: str):
    cmd = f"{_ROS2_SETUP}; /usr/bin/python3 {script_path}"
    return subprocess.Popen(
        ["bash", "-c", cmd],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def _worker():
    global _active_proc, _active_task, _worker_running
    while True:
        with _queue_lock:
            if not _task_queue:
                _worker_running = False
                return
            script_path, obj_name = _task_queue.pop(0)

        _active_task = obj_name
        _active_proc = _run_script(script_path)
        _active_proc.wait()

    _active_proc = None
    _active_task = ""
    _worker_running = False


def _start_queue(tasks: List[Tuple[str, str]]):
    global _worker_running
    with _queue_lock:
        _task_queue.clear()
        _task_queue.extend(tasks)
    _kill_active()
    if not _worker_running:
        _worker_running = True
        threading.Thread(target=_worker, daemon=True).start()


def _match_script(object_name: str):
    obj = object_name.lower().strip()
    for key, val in _OBJECT_SCRIPT_MAP.items():
        if key in obj or obj in key:
            return val
    return None


def auto_fetch_deliver(object_name: str, ctx=None) -> ScriptResult:
    if not object_name or not object_name.strip():
        return ScriptResult(ok=False, name="fetch_deliver",
                            speak_text="没有听清要拿什么，请再说一次。")

    match = _match_script(object_name)
    if match is None:
        return ScriptResult(
            ok=False, name="fetch_deliver",
            speak_text=f"抱歉，我暂时不知道怎么帮您拿「{object_name}」。",
        )

    script_path, desc = match
    _start_queue([(script_path, object_name)])
    speak_text = f"收到，我这就{desc}。"
    return ScriptResult(ok=True, name="fetch_deliver", speak_text=speak_text)
