# Mock Task Tracker (Test Project)

This is a tiny full-stack mock project for testing:

- **Backend**: FastAPI app with in-memory tasks.
- **Frontend**: Plain HTML + JavaScript that calls the backend.
- **Project declaration**: `project_context.json` following `app/context/context_type.py`.

## Run backend

```bash
cd test_project/backend
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

## Run frontend

Open `test_project/frontend/index.html` in a browser (or serve it with any static file server).
