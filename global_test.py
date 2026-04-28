import json
import logging
from pathlib import Path
from pprint import pprint

from controller.build_controller import BuildController
from controller.config_controller import ConfigController

logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
for noisy_logger in ("httpx", "openai"):
    logging.getLogger(noisy_logger).setLevel(logging.DEBUG)

logger = logging.getLogger(__name__)


def pretty_print_result(result: object) -> None:
    try:
        print(json.dumps(result, indent=2, ensure_ascii=False, default=str))
    except TypeError:
        pprint(result, sort_dicts=False, width=120)


def main() -> None:
    repo_root = Path(__file__).resolve().parent
    project_root = repo_root / "simple_project"
    config_path = repo_root / "config.json"

    config_controller = ConfigController()
    config = config_controller.load_from_file(config_path)
    config["project_root"] = str(project_root)
    config["repo_root"] = str(project_root)
    config["provider_name"] = "mock"
    config["project_manager"]["default_model"] = "mock-model"
    config["project_manager"]["model"] = "mock-model"

    logger.info("Starting global end-to-end test run.")
    logger.debug("Using config file: %s", config_path)
    logger.debug("Using project root: %s", project_root)

    build_controller = BuildController()
    project_manager_controller = build_controller.build_project_manager_controller(
        config=config
    )
    logger.info("Project manager controller built successfully.")

    result = project_manager_controller.manager_agent.execute_request(
        raw_user_request="Adding cognito authentication to the API routes by implement validation access token with cognito public keys.",
        user_selected_scope="module",
    )
    logger.info("Manager request execution completed.")

    print("\n=== RESULT ===")
    pretty_print_result(result)

    if not isinstance(result, dict):
        raise AssertionError("Expected result to be a dictionary.")
    if "optimized_request" not in result:
        raise AssertionError("Expected key 'optimized_request' in result.")
    if "workflow" not in result:
        raise AssertionError("Expected key 'workflow' in result.")
    logger.info("Global end-to-end test assertions passed.")


if __name__ == "__main__":
    main()
