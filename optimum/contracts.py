class TaskLevel:
    REQUEST = "request"              # raw user ask
    FEATURE = "feature"              # user-visible capability
    CHANGE_SET = "change_set"        # grouped technical area
    ATOMIC_CHANGE = "atomic_change"  # executable coding task

class AppLayer:
    FRONTEND = "frontend"
    BACKEND = "backend"
    DATABASE = "database"
    INFRA = "infra"
    TEST = "test"
    SHARED = "shared"
    CONFIG = "config"
    UNKNOWN = "unknown"

class TargetType:
    ROUTE = "route"
    HANDLER = "handler"
    SERVICE = "service"
    REPOSITORY = "repository"
    MODEL = "model"
    SCHEMA = "schema"
    DTO = "dto"
    COMPONENT = "component"
    SCREEN = "screen"
    HOOK = "hook"
    STATE = "state"
    API_CLIENT = "api_client"
    MIGRATION = "migration"
    TABLE = "table"
    TEST_CASE = "test_case"
    CONFIG = "config"
    REGISTRATION = "registration"
    FILE = "file"
    SYMBOL = "symbol"

class Operation:
    CREATE = "create"
    MODIFY = "modify"
    DELETE = "delete"
    REGISTER = "register"
    VALIDATE = "validate"
    TEST = "test"
    INSPECT = "inspect"