import logging

from controller.build_controller import BuildController
from controller.config_controller import ConfigController

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)


def main() -> None:
    config_controller = ConfigController()
    config = config_controller.load_from_file("sample_config.json")

    build_controller = BuildController()
    project_manager_controller = build_controller.build_project_manager_controller(
        config=config
    )

    result = project_manager_controller.manager_agent.execute_request(
        request="Create an login page with AWS Cognito authentication, minimal UI",
        extra_context={},
    )

    print("\n=== RESULT ===")
    print(result)


if __name__ == "__main__":
    main()
