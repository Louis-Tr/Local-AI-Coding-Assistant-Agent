from __future__ import annotations

import json
import traceback
from typing import Any

import streamlit as st


import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = APP_DIR.parent

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.main import bootstrap_app
from project_manager.task_decomposition_agent import TaskScopeSize

st.set_page_config(
    page_title="Project Manager Live UI",
    page_icon="🧠",
    layout="wide",
)


def to_pretty_json(data: Any) -> str:
    try:
        return json.dumps(data, indent=2, ensure_ascii=False, default=str)
    except Exception:
        return str(data)


@st.cache_resource
def load_app_state(config_path: str) -> dict[str, Any]:
    return bootstrap_app(config_path)


def clear_result_state() -> None:
    st.session_state.pop("run_result", None)
    st.session_state.pop("run_error", None)


st.title("Project Manager Live UI")
st.caption("Run the real manager workflow against your configured project.")

with st.sidebar:
    st.header("Configuration")

    config_path = st.text_input(
        "Config path",
        value="app/.super_agent.config.json",
        help="Path to the main config file.",
    )

    scope_value = st.selectbox(
        "Scope size",
        options=["small", "medium", "large"],
        index=1,
    )

    show_raw_json = st.checkbox("Show raw JSON", value=True)

    reload_app = st.button("Reload App", use_container_width=True)
    if reload_app:
        load_app_state.clear()
        clear_result_state()
        st.rerun()

try:
    app_state = load_app_state(config_path)
    manager = app_state["manager"]
except Exception as exc:
    st.error(f"Failed to bootstrap app: {exc}")
    st.code(traceback.format_exc(), language="python")
    st.stop()

repo_root = app_state.get("repo_root", "")
manager_model = getattr(manager, "model_name", None)

with st.expander("Bootstrapped App Info", expanded=False):
    st.write("Config path:", app_state.get("config_path"))
    st.write("Repo root:", repo_root)
    st.write("Manager model:", manager_model)
    st.write("Index engine config:")
    st.json(app_state.get("index_engine_config", {}))
    st.write("Project manager config:")
    st.json(app_state.get("project_manager_config", {}))

request = st.text_area(
    "User request",
    height=220,
    placeholder=(
        "Example:\n"
        "Wire our manager to the context management agent and implement the top-down workflow."
    ),
)

col1, col2 = st.columns(2)

with col1:
    run = st.button("Run Manager", use_container_width=True)

with col2:
    clear = st.button("Clear Result", use_container_width=True)

if clear:
    clear_result_state()
    st.rerun()

if run:
    if not request.strip():
        st.warning("Please enter a request.")
    else:
        try:
            scope_map = {
                "small": TaskScopeSize.SMALL,
                "medium": TaskScopeSize.MEDIUM,
                "large": TaskScopeSize.LARGE,
            }

            result = manager.execute_project_request(
                request=request,
                scope_size=scope_map[scope_value],
            )

            st.session_state["run_result"] = result
            st.session_state.pop("run_error", None)

        except Exception as exc:
            st.session_state.pop("run_result", None)
            st.session_state["run_error"] = {
                "error": str(exc),
                "traceback": traceback.format_exc(),
            }

if "run_error" in st.session_state:
    error_payload = st.session_state["run_error"]
    st.error(error_payload["error"])
    st.code(error_payload["traceback"], language="python")

if "run_result" in st.session_state:
    result = st.session_state["run_result"]

    st.success("Manager executed successfully.")

    st.subheader("1. Request")
    st.write(result.get("request", ""))

    st.subheader("2. Request-Level Context")
    st.json(result.get("request_context", {}))

    st.subheader("3. High-Level Plan")
    high_level_plan = result.get("high_level_plan", {})
    st.json(high_level_plan)

    steps = high_level_plan.get("steps", [])
    if steps:
        st.markdown("### Plan Steps")
        for step in steps:
            with st.container(border=True):
                st.markdown(f"**{step.get('id', '')} — {step.get('title', '')}**")
                st.write(step.get("goal", ""))
                depends_on = step.get("depends_on", [])
                if depends_on:
                    st.caption(f"Depends on: {', '.join(depends_on)}")

    st.subheader("4. Decomposed Steps")
    decomposed_steps = result.get("decomposed_steps", [])
    if decomposed_steps:
        for step in decomposed_steps:
            with st.expander(
                f"{step.get('step_id', '')} — {step.get('title', '')}",
                expanded=False,
            ):
                st.write("Goal:", step.get("goal", ""))
                st.write("Source:", step.get("source", ""))
                for task in step.get("tasks", []):
                    with st.container(border=True):
                        st.markdown(
                            f"**{task.get('id', '')} — {task.get('title', '')}**"
                        )
                        st.write("Description:", task.get("description", ""))
                        st.write("Requirement:", task.get("requirement", []))
                        st.write("Input:", task.get("input", []))
                        st.write("Output:", task.get("output", []))
                        st.write(
                            "Target Department:",
                            task.get("target_department", ""),
                        )
    else:
        st.info("No decomposed steps returned.")

    st.subheader("5. Task Contexts")
    task_contexts = result.get("task_contexts", [])
    if task_contexts:
        for item in task_contexts:
            task = item.get("task", {})
            title = task.get("title", task.get("id", "task"))
            with st.expander(f"{task.get('id', '')} — {title}", expanded=False):
                st.write("Step ID:", item.get("step_id", ""))
                st.write("Step Title:", item.get("step_title", ""))
                st.markdown("**Task**")
                st.json(task)
                st.markdown("**Context**")
                st.json(item.get("context", {}))
    else:
        st.info("No task contexts returned.")

    st.subheader("6. Assignments")
    assignments = result.get("assignments", [])
    if assignments:
        for assignment in assignments:
            with st.container(border=True):
                st.json(assignment)
    else:
        st.info("No assignments returned.")

    if show_raw_json:
        st.subheader("Raw Result")
        st.code(to_pretty_json(result), language="json")
