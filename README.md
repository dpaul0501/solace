# Solace Web (Local)

Private, offline-first CBT journaling web app (FastAPI + HTML). Runs with a small local LLM (Ollama or OpenAI-compatible) and offline STT (faster-whisper).

## Setup
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# optional: ollama pull mistral:instruct
uvicorn backend.app:app --reload
