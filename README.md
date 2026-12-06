# DocuMind AI

Contract and document intelligence workspace with page-grounded Q&A, automated clause summaries, risk screening, and audit exports.

## Run locally

### Backend

```powershell
cd Backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload
```

Set `GEMINI_API_KEY` in `Backend/.env` to enable Gemini-generated answers. Without a key, local pure-Python BM25 retrieval and deterministic answer generation remain available.

### Frontend

```powershell
cd Frontend
npm install
Copy-Item .env.example .env
npm run dev
```

During development, the frontend defaults to `http://localhost:8000`. In production, it uses same-origin `/api` routes unless `VITE_API_BASE_URL` is set to an explicit API origin.

## API

- `GET /api/health` — service health
- `GET /api/documents/sample` — analyze the bundled sample agreement
- `POST /api/documents` — upload a text-based PDF (`multipart/form-data`, field `file`; 20 MB and 500 pages max)
- `POST /api/documents/{id}/ask` — ask a question and receive page citations
- `GET /api/documents/{id}/export?format=json|xlsx` — download the risk audit

Uploaded documents are held in a bounded in-memory store and are not persisted across server restarts. Deployments that need durable document workflows should replace this store with an access-controlled persistence layer and configure TLS, authentication, and retention policies.

Risk scores are preliminary automated screening signals, not legal advice. Scanned/image-only PDFs need OCR before upload.
