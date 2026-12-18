# Self-improving agent skills

Upload a skill (agentskills.io format). Three Google ADK agents (Executor, Analyst, Mutator) test it, diagnose failures, and apply one change per round, keeping only changes that raise the pass rate.

## Run

Backend (port 8891):

    cd backend && python -m venv venv && source venv/bin/activate
    pip install -r requirements.txt
    python app.py

Frontend (port 3000):

    cd frontend && npm install && npm run dev

Open http://localhost:3000, paste a Gemini API key, upload a skill zip or pick an example.

## Test the backend (no API key needed)

    cd backend && pip install pytest httpx && pytest

## Notes

- Default model is `gemini-3.8-flash` (override with `GEMINI_MODEL` or the UI field). Check it against the model ids your key can access.
- Frontend API URL: set `NEXT_PUBLIC_API_URL` if the backend is not on localhost:8891.
