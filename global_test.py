import json
import logging
from pprint import pprint

from controller.build_controller import BuildController
from controller.config_controller import ConfigController

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)


def pretty_print_result(result: object) -> None:
    try:
        print(json.dumps(result, indent=2, ensure_ascii=False, default=str))
    except TypeError:
        pprint(result, sort_dicts=False, width=120)


def main() -> None:
    config_controller = ConfigController()
    config = config_controller.load_from_file("sample_config.json")

    build_controller = BuildController()
    project_manager_controller = build_controller.build_project_manager_controller(
        config=config
    )

    result = project_manager_controller.manager_agent.execute_request(
        raw_user_request="Adding cognito authentication to the API routes by implement validation access token with cognito public keys.",
        user_selected_scope="module",
    )

    print("\n=== RESULT ===")
    pretty_print_result(result)


if __name__ == "__main__":
    main()
