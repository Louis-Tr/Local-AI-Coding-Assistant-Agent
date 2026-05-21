import json
import logging
from pathlib import Path
from pprint import pprint
from unittest import skip

from controller import BuildController

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

logger = logging.getLogger(__name__)


def to_jsonable(value):
    if hasattr(value, "to_payload"):
        return value.to_payload()
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if hasattr(value, "to_dict"):
        return value.to_dict()
    return value


def pretty_print_result(title: str, result: object) -> None:
    print(f"\n=== {title} ===")
    try:
        print(
            json.dumps(to_jsonable(result), indent=2, ensure_ascii=False, default=str)
        )
    except TypeError:
        pprint(result, sort_dicts=False, width=160)


def print_task_tree(payload: dict) -> None:
    print("\n=== DECOMPOSITION TREE SUMMARY ===")
    for task in payload.get("decomposition_tree", []):
        indent = "  " * int(task.get("depth", 0))
        print(
            f"{indent}- [{task.get('status')}] "
            f"{task.get('task_level')} | "
            f"{task.get('layer')} | "
            f"{task.get('target_type')} | "
            f"{task.get('operation')}"
        )
        print(
            f"{indent}  instruction: {task.get('optimized_description') or task.get('task_description')}"
        )
        if task.get("files_to_edit"):
            print(f"{indent}  edit: {task.get('files_to_edit')}")
        if task.get("files_to_create"):
            print(f"{indent}  create: {task.get('files_to_create')}")


def print_context_summary(payload: dict) -> None:
    print("\n=== CONTEXT SUMMARY ===")
    for ctx in payload.get("context_used", []):
        print(
            f"- task_id={ctx.get('task_id')} "
            f"level={ctx.get('task_level')} "
            f"sufficient={ctx.get('sufficient')} "
            f"confidence={ctx.get('confidence')}"
        )

        plan = ctx.get("retrieval_plan", {})
        print(f"  paths={plan.get('target_paths', [])}")
        print(f"  symbols={plan.get('target_symbols', [])}")
        print(f"  routes={plan.get('target_routes', [])}")
        print(f"  tables={plan.get('target_tables', [])}")

        missing = ctx.get("missing_context", [])
        if missing:
            print(f"  missing={missing}")


def print_atomic_tasks(payload: dict) -> None:
    print("\n=== FINAL ATOMIC TASKS SUMMARY ===")
    for task in payload.get("final_atomic_tasks", []):
        print(
            f"- {task.get('task_id')} | "
            f"{task.get('layer')} | "
            f"{task.get('target_type')} | "
            f"{task.get('operation')}"
        )
        print(f"  instruction: {task.get('instruction')}")
        print(f"  edit: {task.get('files_to_edit')}")
        print(f"  create: {task.get('files_to_create')}")
        print(f"  checks: {task.get('completion_checks')}")


def main() -> None:
    pipeline = BuildController.build_pipeline_from_file(
        config_path="sample_config.json",
        metadata={"source": "global_test"},
    )

    controller = pipeline["project_manager_controller"]

    index_result = controller.run_indexing()
    pretty_print_result("INDEX RESULT", index_result)

    index_status = controller.get_index_status()
    pretty_print_result("INDEX STATUS", index_status)

    result = controller.execute_request(
        raw_user_request="Create a new route that allow modify an item",
        extra_context={},
        generate_code=True,
    )

    pretty_print_result("FULL MANAGER RESULT", result)

    payload = to_jsonable(result)
    try:
        output_path = "./output.json"
        output_path = Path(output_path)
        with output_path.open("w", encoding="utf-8") as f:
            json.dump(result, f, indent=2, ensure_ascii=False, default=str)
    except TypeError:
        print("Fail to save")

    print_task_tree(payload)
    print_atomic_tasks(payload)
    print_context_summary(payload)

    pretty_print_result("FINAL ATOMIC TASKS", payload.get("final_atomic_tasks", []))
    pretty_print_result("BLOCKED TASKS", payload.get("blocked_tasks", []))
    pretty_print_result(
        "GENERATED CODE RESULTS", payload.get("generated_code_results", [])
    )
    pretty_print_result("CONTEXT USED", payload.get("context_used", []))
    pretty_print_result("READINESS REVIEWS", payload.get("readiness_reviews", []))
    pretty_print_result("TASK MANAGEMENT RESULT", payload.get("task_management_result"))


if __name__ == "__main__":
    main()
