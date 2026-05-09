from app.main import bootstrap_app
from project_manager.task_decomposition_agent import TaskScopeSize
import logging

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)

app = bootstrap_app(".super_agent.config.json")
manager = app["manager"]
print("Manager initialized. Running test request...")
result = manager.execute_project_request(
    request="create new route that take two int and return their sum",
    scope_size=TaskScopeSize.SMALL,
)

print(result)
