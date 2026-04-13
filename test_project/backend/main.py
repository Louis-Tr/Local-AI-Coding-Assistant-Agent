from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="Mock Task Tracker API")


class TaskCreate(BaseModel):
    title: str


class Task(TaskCreate):
    id: int
    completed: bool = False


TASKS: list[Task] = []


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/tasks")
def list_tasks() -> list[Task]:
    return TASKS


@app.post("/tasks")
def create_task(payload: TaskCreate) -> Task:
    task = Task(id=len(TASKS) + 1, title=payload.title)
    TASKS.append(task)
    return task
