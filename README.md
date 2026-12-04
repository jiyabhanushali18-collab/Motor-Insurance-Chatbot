# MotorCare AI – Your Intelligent Motor Insurance Assistant

MotorCare AI is a policy-grounded AI motor insurance chatbot built with Python, FastAPI, BM25 + legal-section-aware retrieval, the Google GenAI SDK (Gemini 2.5 Flash), and a modern responsive web interface.

## Project Structure

```text
Motor-Insurance-Chatbot/
├── backend/
│   ├── api.py                # FastAPI REST API (/api/health, /api/config, /api/chat, /api/history)
│   ├── ai_engine.py          # Follow-up resolution, prompt rules, Gemini SDK integration & error handling
│   ├── knowledge_base.py     # BM25 + legal-section/subsection indexing & typo-tolerant retrieval
│   ├── pdf_reader.py         # PDF text extraction from policy.pdf
│   ├── text_cleaner.py       # Extracted text normalization
│   ├── chunker.py            # Legal-section-aware document chunking
│   ├── list_models.py        # Helper script to inspect available Gemini models
│   ├── policy.pdf            # Source motor insurance legal document (Motor Vehicles Act, 1988)
│   ├── policy_text.txt       # Extracted text
│   ├── cleaned_policy.txt    # Cleaned text
│   ├── policy_chunks.json    # Indexed document chunks
│   ├── .env.example          # Environment variable template
│   └── .env                  # Local secret config (ignored by git)
├── frontend/
│   ├── index.html            # MotorCare AI web UI
│   ├── styles.css            # Responsive dark-slate ChatGPT/Copilot-inspired styles
│   ├── markdown.js           # Safe Markdown + legal subsection formatter
│   └── app.js                # Chat state, history, API integration, copy & source drawers
├── tests/
│   └── test_motorcare.py     # Retrieval, API validation, mocked error & live end-to-end tests
├── app.py                    # Original Streamlit UI (preserved)
├── requirements.txt
├── .env.example
└── README.md
```

## Setup (Windows PowerShell)

1. **Install dependencies:**
   ```powershell
   python -m pip install -r requirements.txt
   ```

2. **Configure environment variables:**
   Copy `backend/.env.example` to `backend/.env` and set your real Gemini API key:
   ```env
   GEMINI_API_KEY=your_actual_key_here
   GEMINI_MODEL=gemini-2.5-flash
   GEMINI_MAX_OUTPUT_TOKENS=2500
   GEMINI_TEMPERATURE=0.2
   ```

## Running the Application (Windows PowerShell)

### Option 1: Run Backend + Frontend Separately (Recommended)

Open **Terminal 1** (Backend API on port `8000`):
```powershell
python -m uvicorn backend.api:app --host 127.0.0.1 --port 8000
```

Open **Terminal 2** (Frontend web server on port `3000`):
```powershell
python -m http.server 3000 -d frontend
```

Then open your browser at:
`http://127.0.0.1:3000`

### Option 2: Unified Single-Server Mode

FastAPI also serves the `frontend/` UI directly:
```powershell
python -m uvicorn backend.api:app --host 127.0.0.1 --port 8000
```
Then open: `http://127.0.0.1:8000`

### Legacy Streamlit Prototype (Optional)
```powershell
python -m streamlit run app.py
```

## API Endpoints

- `GET /api/health` – Backend & Gemini configuration status and knowledge base metrics
- `GET /api/config` – Non-secret model/token configuration and available models
- `POST /api/chat` – Ask a question with optional `history`, `session_id`, `model`, and `max_output_tokens`
- `GET /api/history/{session_id}` – Retrieve stored session messages
- `DELETE /api/history/{session_id}` – Clear stored session messages

## Running Tests

Run automated retrieval, validation, and API error-handling tests (no API quota used):
```powershell
python -m unittest tests.test_motorcare -v
```

Run full end-to-end tests including live Gemini API calls (Sections 146, 147, 149, 150, 151, follow-ups, missing info, etc.):
```powershell
$env:RUN_LIVE_GEMINI_TESTS = "1"
python -m unittest tests.test_motorcare -v
```
