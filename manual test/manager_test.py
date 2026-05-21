import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from pprint import pprint
from uuid import uuid4

from controller import BuildController
from project_manager.contracts import RequestRecord, TaskLevel

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

logger = logging.getLogger(__name__)


ONLY_CASE_IDS = {
    "feature_03_favourite_animal_backend_only",
}

REQUEST_CASES = [
    # -------------------------
    # UNIT expected
    # -------------------------
    {
        "case_id": "unit_01_modify_existing_symbol",
        "expected_level": "unit",
        "raw_user_request": "Update getSumRoute in backend/routes.ts to return a 400-style error when inputs are not numbers.",
    },
    {
        "case_id": "unit_02_add_service_function",
        "expected_level": "unit",
        "raw_user_request": "Add a multiply(a, b) function to backend/math.service.ts.",
    },
    {
        "case_id": "unit_03_change_log_message",
        "expected_level": "unit",
        "raw_user_request": "Change the console message in backend/server.ts from 'sum:' to 'result:'.",
    },
    # -------------------------
    # FEATURE expected
    # -------------------------
    {
        "case_id": "feature_01_average_route",
        "expected_level": "feature",
        "raw_user_request": "Add a backend route-style function that validates two numbers, calls a service function, and returns their average.",
    },
    {
        "case_id": "feature_02_bmi_route",
        "expected_level": "feature",
        "raw_user_request": "Add a backend route-style function to calculate BMI from height and weight. Follow getSumRoute and math.service.ts pattern.",
    },
    {
        "case_id": "feature_03_favourite_animal_backend_only",
        "expected_level": "feature",
        "raw_user_request": "Add a backend route-style function that saves a user's favourite animal using MongoDB. DB configuration will be added later. Follow getSumRoute and math.service.ts.",
    },
    # -------------------------
    # SYSTEM expected
    # -------------------------
    {
        "case_id": "system_01_full_favourite_animal",
        "expected_level": "system",
        "raw_user_request": "Add a complete favourite animal feature with backend persistence, frontend UI, API client, validation, and tests.",
    },
    {
        "case_id": "system_02_http_migration",
        "expected_level": "system",
        "raw_user_request": "Refactor the app so the frontend calls backend HTTP endpoints instead of direct local functions.",
    },
    {
        "case_id": "system_03_auth_protected_feature",
        "expected_level": "system",
        "raw_user_request": "Add user authentication and require login before saving favourite animal.",
    },
]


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


def get_manager(controller):
    if hasattr(controller, "manager_agent"):
        return controller.manager_agent
    if hasattr(controller, "_manager_agent"):
        return controller._manager_agent
    raise AttributeError("Controller does not expose manager_agent or _manager_agent.")


def build_global_context(manager, request_record: RequestRecord):
    if hasattr(manager, "_build_global_context"):
        return manager._build_global_context(request_record=request_record)

    if hasattr(manager, "_get_global_context"):
        return manager._get_global_context(request_record=request_record)

    if hasattr(manager, "context_agent"):
        context_agent = manager.context_agent

        if hasattr(context_agent, "build_global_context"):
            return context_agent.build_global_context(request_record=request_record)

        if hasattr(context_agent, "get_global_context"):
            return context_agent.get_global_context()

    raise AttributeError(
        "Could not find global context builder. Use the same context call used inside ManagerAgent.execute_request."
    )


def summarize_analysis(payload: dict) -> dict:
    feature_instruction = payload.get("feature_decompose_instruction")
    system_instruction = payload.get("system_decompose_instruction")

    return {
        "optimized_request": payload.get("optimized_request"),
        "inferred_task_level": payload.get("inferred_task_level"),
        "next_artifact": payload.get("next_artifact"),
        "affected_layers": payload.get("affected_layers"),
        "affected_target_types": payload.get("affected_target_types"),
        "likely_operations": payload.get("likely_operations"),
        "initial_target": payload.get("initial_target"),
        "feature_unit_count": (
            len(feature_instruction.get("required_unit_tasks", []))
            if isinstance(feature_instruction, dict)
            else None
        ),
        "system_feature_count": (
            len(system_instruction.get("required_feature_tasks", []))
            if isinstance(system_instruction, dict)
            else None
        ),
        "confidence": payload.get("confidence"),
        "missing_information": payload.get("missing_information"),
        "reasoning_summary": payload.get("reasoning_summary"),
    }


def make_request_record(raw_user_request: str) -> RequestRecord:
    now = datetime.now(timezone.utc)
    return RequestRecord(
        request_id=f"req_{now.strftime('%Y%m%dT%H%M%S')}_{uuid4().hex[:8]}",
        created_at=now.isoformat(),
        raw_user_request=raw_user_request,
        extra_context={},
        root_task_level=TaskLevel.SYSTEM,
    )


def main() -> None:
    run_started_at = datetime.now(timezone.utc).isoformat()
    output_dir = Path(__file__).parent / "manager_analysis_runs"
    output_dir.mkdir(parents=True, exist_ok=True)

    output_path = output_dir / "output.json"

    pipeline = BuildController.build_pipeline_from_file(
        config_path=r"/Users/louistran/PycharmProjects/Local-AI-Coding-Assistant-Agent/sample_config.json",
        metadata={"source": "manager_analyze_batch_test"},
    )

    controller = pipeline["project_manager_controller"]
    manager = get_manager(controller)

    index_result = controller.run_indexing()
    index_status = controller.get_index_status()

    pretty_print_result("INDEX RESULT", index_result)
    pretty_print_result("INDEX STATUS", index_status)

    run_results = {
        "run_started_at": run_started_at,
        "run_finished_at": None,
        "config_path": r"D:\Local-AI-Coding-Assistant-Agent\sample_config.json",
        "index_result": to_jsonable(index_result),
        "index_status": to_jsonable(index_status),
        "cases": [],
    }

    cases_to_run = [
        case
        for case in REQUEST_CASES
        if not ONLY_CASE_IDS or case["case_id"] in ONLY_CASE_IDS
    ]

    for idx, case in enumerate(cases_to_run, start=1):
        print(f"\n\n=== RUNNING CASE {idx}/{len(REQUEST_CASES)}: {case['case_id']} ===")
        print(f"expected_level: {case['expected_level']}")
        print(f"raw_user_request: {case['raw_user_request']}")

        request_record = make_request_record(case["raw_user_request"])

        case_result = {
            "case_id": case["case_id"],
            "expected_level": case["expected_level"],
            "raw_user_request": case["raw_user_request"],
            "request_record": to_jsonable(request_record),
            "global_context": None,
            "analysis": None,
            "summary": None,
            "matched_expected_level": None,
            "error": None,
        }

        try:
            global_context = build_global_context(manager, request_record)
            analysis = manager._analyze_request(
                request_record=request_record,
                global_context=global_context,
            )

            analysis_payload = to_jsonable(analysis)
            summary = summarize_analysis(analysis_payload)

            case_result["global_context"] = to_jsonable(global_context)
            case_result["analysis"] = analysis_payload
            case_result["summary"] = summary
            case_result["matched_expected_level"] = (
                summary.get("inferred_task_level") == case["expected_level"]
            )

            pretty_print_result(f"CASE RESULT: {case['case_id']}", summary)

        except Exception as exc:
            logger.exception("Case failed: %s", case["case_id"])
            case_result["error"] = {
                "type": type(exc).__name__,
                "message": str(exc),
            }

        run_results["cases"].append(case_result)

    run_results["run_finished_at"] = datetime.now(timezone.utc).isoformat()

    with output_path.open("w", encoding="utf-8") as f:
        json.dump(run_results, f, indent=2, ensure_ascii=False, default=str)

    print("\n=== BATCH TEST COMPLETE ===")
    print(f"Saved result file: {output_path}")

    print("\n=== SUMMARY ===")
    for case in run_results["cases"]:
        summary = case.get("summary") or {}
        print(
            f"- {case['case_id']} | "
            f"expected={case['expected_level']} | "
            f"actual={summary.get('inferred_task_level')} | "
            f"next={summary.get('next_artifact')} | "
            f"match={case.get('matched_expected_level')} | "
            f"error={case.get('error') is not None}"
        )


if __name__ == "__main__":
    main()
