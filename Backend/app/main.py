from __future__ import annotations

import io
import json
import logging
import math
import os
import re
import uuid
from collections import Counter, OrderedDict
from datetime import datetime, timezone
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from pypdf import PdfReader

load_dotenv()
logger = logging.getLogger("documind")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_PDF_PAGES = 500
MAX_DOCUMENTS = 100
CHUNK_WORDS = 180
CHUNK_OVERLAP = 35

app = FastAPI(
    title="DocuMind AI",
    description="Contract intelligence and citation-grounded document Q&A.",
    version="1.0.0",
)

configured_origins = os.getenv("CORS_ORIGINS", "http://localhost:5173")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in configured_origins.split(",") if origin.strip()],
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


@app.middleware("http")
async def normalize_root_api_paths(request: Request, call_next):
    path = request.scope["path"]
    if path == "/health" or path == "/documents" or path.startswith("/documents/"):
        normalized_path = f"/api{path}"
        request.scope["path"] = normalized_path
        request.scope["raw_path"] = normalized_path.encode("utf-8")
    return await call_next(request)


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=2000)


class Chunk(BaseModel):
    text: str
    page: int


class DocumentRecord(BaseModel):
    id: str
    name: str
    counterparty: str
    contract_type: str
    uploaded_at: str
    page_count: int
    risk_score: int
    risk_level: str
    clauses: list[dict[str, str]]
    chunks: list[Chunk]


documents: OrderedDict[str, DocumentRecord] = OrderedDict()

SAMPLE_PAGES = [
    """MASTER SERVICES AGREEMENT
Effective date: January 15, 2025
Parties: Northstar Analytics, Inc. ("Provider") and Meridian Health Group, LLC ("Customer")
Agreement term: This Agreement begins on the Effective Date and continues for an initial term of two (2) years. It renews automatically for successive one-year periods unless either party gives written notice of non-renewal at least ninety (90) days before the end of the then-current term.

1. SERVICES. Provider will perform the data analytics and reporting services described in each mutually executed Statement of Work ("Services"). Provider will maintain suitably trained personnel and comply with applicable laws while performing the Services.

2. FEES AND PAYMENT. Customer will pay the fees set out in the applicable Statement of Work. Provider will invoice monthly in arrears. Undisputed invoices are due within thirty (30) days of receipt. Customer must notify Provider in writing of any disputed amount within fifteen (15) days; the parties will work in good faith to resolve a dispute. Late undisputed balances accrue interest at 1.5% per month or the maximum rate permitted by law, whichever is lower.

3. SERVICE LEVELS. Provider will maintain 99.5% monthly availability, excluding scheduled maintenance notified at least forty-eight (48) hours in advance. If availability falls below the target, Customer may receive a service credit equal to 5% of the monthly service fee for each 0.5% below target, capped at 25% of that fee. Credits are Customer's sole and exclusive remedy for availability failures.""",
    """4. CONFIDENTIALITY. Each party will protect the other party's non-public business, technical, and financial information using at least reasonable care, use it only to perform or receive Services, and disclose it only to personnel with a need to know who are bound by confidentiality obligations. These duties do not apply to information that is public without breach, independently developed, or rightfully received from a third party. Confidentiality obligations continue for five (5) years after disclosure; trade secrets remain protected for so long as they qualify as trade secrets.

5. DATA PROTECTION. Provider will process Customer Data only on Customer's documented instructions and will maintain commercially reasonable administrative, technical, and physical safeguards. Provider will notify Customer without undue delay, and in any event within seventy-two (72) hours, after confirming a security incident affecting Customer Data. Provider will not sell Customer Data or use it to train models for other customers.

6. INTELLECTUAL PROPERTY. Each party retains ownership of its pre-existing materials. Upon full payment, Customer owns deliverables specifically created for Customer under a Statement of Work, excluding Provider tools, templates, and know-how. Provider grants Customer a perpetual, worldwide, non-exclusive license to use Provider materials embedded in those deliverables.

7. INDEMNIFICATION. Each party will defend the other against third-party claims arising from its infringement of intellectual property rights or its gross negligence or willful misconduct. The indemnifying party controls the defense, provided it may not settle a claim admitting fault or imposing obligations on the other party without written consent.""",
    """8. LIMITATION OF LIABILITY. Except for excluded claims, each party's aggregate liability will not exceed the fees paid or payable in the twelve (12) months preceding the event giving rise to the claim. Neither party will be liable for indirect, incidental, special, consequential, or punitive damages, or for lost profits, even if advised of their possibility. The cap does not apply to a party's confidentiality or data protection obligations, indemnification obligations, or willful misconduct; liability for these matters is capped at three times the fees paid or payable during that same twelve-month period.

9. TERMINATION. Either party may terminate this Agreement for material breach if the breach remains uncured thirty (30) days after written notice. Customer may terminate for convenience after the first contract year on sixty (60) days' written notice, subject to payment of fees for Services performed through the effective termination date and any non-cancellable commitments approved in a Statement of Work. Either party may terminate immediately if the other becomes insolvent or ceases business. On termination, Provider will make Customer Data available for export for thirty (30) days and then securely delete it, subject to legal retention requirements.

10. GOVERNING LAW. This Agreement is governed by the laws of the State of New York, without regard to conflict-of-law principles. The parties consent to exclusive jurisdiction in the state and federal courts located in New York County.

11. GENERAL. This Agreement and its Statements of Work constitute the entire agreement and supersede prior discussions. Amendments must be in writing and signed by both parties. Neither party may assign this Agreement without the other's consent, except to an affiliate or in connection with a merger or sale of substantially all assets.""",
]

CLAUSE_DEFINITIONS: list[tuple[str, tuple[str, ...]]] = [
    ("Payment Terms", ("payment", "invoice", "fees", "late", "due")),
    ("Termination", ("termination", "terminate", "non-renewal", "notice")),
    ("Confidentiality", ("confidential", "non-public", "trade secrets")),
    ("SLA Penalties", ("availability", "service credit", "service level", "penalty")),
]

_STOP_WORDS = frozenset(
    "a an and are as at be been being but by can could did do does for from had has "
    "have he her hers him his how i if in into is it its may me might more most must "
    "my no not of on or our ours she should so than that the their theirs them then "
    "there these they this those through to too under up us was we were what when "
    "where which who whom why will with would you your yours".split()
)


def _chunks_from_pages(pages: list[tuple[int, str]]) -> list[Chunk]:
    result: list[Chunk] = []
    for page_number, text in pages:
        words = text.split()
        if not words:
            continue
        start = 0
        while start < len(words):
            part = words[start : start + CHUNK_WORDS]
            result.append(Chunk(text=" ".join(part), page=page_number))
            if start + CHUNK_WORDS >= len(words):
                break
            start += CHUNK_WORDS - CHUNK_OVERLAP
    return result


def _keyword_clause(chunks: list[Chunk], terms: tuple[str, ...]) -> str:
    matched = [
        chunk.text
        for chunk in chunks
        if any(term in chunk.text.lower() for term in terms)
    ]
    if not matched:
        return "No clause detected in the document."
    text = " ".join(matched)
    sentences = re.split(r"(?<=[.!?])\s+", text)
    selected = [sentence.strip() for sentence in sentences if any(term in sentence.lower() for term in terms)]
    return " ".join(selected[:2])[:420] or text[:420]


def _gemini_clauses(chunks: list[Chunk]) -> list[dict[str, str]] | None:
    if not GEMINI_API_KEY or not chunks:
        return None
    try:
        from google import genai

        client = genai.Client(api_key=GEMINI_API_KEY)
        contract_text = "\n\n".join(
            f"[Page {chunk.page}]\n{chunk.text}" for chunk in chunks[:30]
        )
        response = client.models.generate_content(
            model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
            contents=(
                "Extract the contract's key clauses. Return a JSON array with exactly "
                "these four objects, using keys name and summary: Payment Terms, "
                "Termination, Confidentiality, SLA Penalties. Summaries must be "
                "grounded only in the contract; if absent, say Not found. Keep each "
                "summary concise.\n\nContract:\n" + contract_text
            ),
            config={"response_mime_type": "application/json"},
        )
        parsed = json.loads(response.text or "")
        by_name = {
            item.get("name"): item.get("summary")
            for item in parsed
            if isinstance(item, dict)
            and isinstance(item.get("name"), str)
            and isinstance(item.get("summary"), str)
        }
        if all(name in by_name for name, _ in CLAUSE_DEFINITIONS):
            return [{"name": name, "summary": by_name[name][:420]} for name, _ in CLAUSE_DEFINITIONS]
        logger.warning("Gemini returned an incomplete clause extraction; using local extraction.")
    except Exception:
        logger.warning("Gemini clause extraction failed; using local extraction.", exc_info=True)
    return None


def _deterministic_score(chunks: list[Chunk]) -> tuple[int, str]:
    text = " ".join(chunk.text for chunk in chunks).lower()
    score = 88
    risk_signals = [
        (("unlimited liability", "uncapped liability"), 17),
        (("automatic renewal", "automatically renew"), 8),
        (("sole and exclusive remedy", "exclusive remedy"), 6),
        (("unilateral", "at its sole discretion"), 9),
        (("waive", "waiver of"), 5),
        (("indemnify", "indemnification"), 3),
    ]
    for terms, weight in risk_signals:
        if any(term in text for term in terms):
            score -= weight
    if not any(term in text for term in ("limitation of liability", "liability cap", "cap on liability")):
        score -= 15
    if not any(term in text for term in ("data protection", "security", "safeguards")):
        score -= 8
    score = max(0, min(100, score))
    level = "Low" if score >= 75 else "Moderate" if score >= 50 else "High"
    return score, level


def _build_document(
    name: str, pages: list[tuple[int, str]], counterparty: str, contract_type: str
) -> DocumentRecord:
    chunks = _chunks_from_pages(pages)
    score, level = _deterministic_score(chunks)
    clauses = [
        {"name": title, "summary": _keyword_clause(chunks, terms)}
        for title, terms in CLAUSE_DEFINITIONS
    ]
    clauses = _gemini_clauses(chunks) or clauses
    return DocumentRecord(
        id=str(uuid.uuid4()),
        name=name,
        counterparty=counterparty,
        contract_type=contract_type,
        uploaded_at=datetime.now(timezone.utc).isoformat(),
        page_count=len(pages),
        risk_score=score,
        risk_level=level,
        clauses=clauses,
        chunks=chunks,
    )


def _save_document(document: DocumentRecord) -> DocumentRecord:
    documents[document.id] = document
    documents.move_to_end(document.id)
    while len(documents) > MAX_DOCUMENTS:
        documents.popitem(last=False)
    return document


def _public_document(document: DocumentRecord) -> dict[str, Any]:
    return document.model_dump(exclude={"chunks"})


def _find_document(document_id: str) -> DocumentRecord:
    document = documents.get(document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found. Upload it again to continue.")
    return document


def _tokenize(text: str) -> list[str]:
    tokens = []
    for token in re.findall(r"[a-z0-9]+", text.lower()):
        if token in _STOP_WORDS:
            continue
        if len(token) > 4 and token.endswith("ies"):
            token = token[:-3] + "y"
        elif len(token) > 4 and token.endswith("s") and not token.endswith("ss"):
            token = token[:-1]
        tokens.append(token)
    return tokens


def _bm25_scores(query: str, texts: list[str]) -> list[float]:
    """Score each text against a query using BM25 with no third-party dependencies."""
    query_terms = Counter(_tokenize(query))
    if not query_terms or not texts:
        return [0.0] * len(texts)

    documents_tokens = [_tokenize(text) for text in texts]
    document_frequencies: Counter[str] = Counter()
    term_frequencies: list[Counter[str]] = []
    for tokens in documents_tokens:
        frequencies = Counter(tokens)
        term_frequencies.append(frequencies)
        document_frequencies.update(frequencies.keys())

    average_length = sum(map(len, documents_tokens)) / len(documents_tokens) or 1.0
    document_count = len(documents_tokens)
    k1 = 1.5
    b = 0.75
    scores: list[float] = []
    for tokens, frequencies in zip(documents_tokens, term_frequencies):
        length_normalizer = k1 * (1 - b + b * len(tokens) / average_length)
        score = 0.0
        for term, query_frequency in query_terms.items():
            frequency = frequencies.get(term, 0)
            if not frequency:
                continue
            doc_frequency = document_frequencies[term]
            inverse_frequency = math.log(
                1 + (document_count - doc_frequency + 0.5) / (doc_frequency + 0.5)
            )
            score += (
                query_frequency
                * inverse_frequency
                * frequency
                * (k1 + 1)
                / (frequency + length_normalizer)
            )
        scores.append(score)
    return scores


def _retrieve(document: DocumentRecord, question: str, limit: int = 4) -> list[Chunk]:
    if not document.chunks:
        return []
    scores = _bm25_scores(question, [chunk.text for chunk in document.chunks])
    ranked = sorted(range(len(scores)), key=lambda index: scores[index], reverse=True)
    relevant = [index for index in ranked if scores[index] > 0][:limit]
    return [document.chunks[index] for index in relevant]


def _fallback_answer(question: str, chunks: list[Chunk]) -> str:
    if not chunks:
        return "I couldn't find relevant information in this document. Try asking about a specific clause or topic."
    candidates: list[tuple[str, int]] = []
    for chunk in chunks:
        for sentence in re.split(r"(?<=[.!?])\s+", chunk.text):
            sentence = sentence.strip()
            if len(sentence) < 30:
                continue
            candidates.append((sentence, chunk.page))
    if not candidates:
        return "I couldn't find a direct answer in the retrieved passages. Try a more specific question about a clause or obligation."
    scores = _bm25_scores(question, [sentence for sentence, _ in candidates])
    normalized_question = question.lower()
    asks_payment_timing = (
        any(term in normalized_question for term in ("pay", "payment", "invoice", "fee"))
        and any(term in normalized_question for term in ("how long", "when", "due", "days", "deadline"))
    )
    if asks_payment_timing:
        for index, (sentence, _) in enumerate(candidates):
            if re.search(r"\b(due|within|days?)\b", sentence, re.IGNORECASE):
                scores[index] += 1.0
    ranked = sorted(range(len(scores)), key=lambda index: scores[index], reverse=True)
    relevant = [index for index in ranked if scores[index] > 0][:3]
    if not relevant:
        return "I couldn't find a direct answer in the retrieved passages. Try a more specific question about a clause or obligation."
    return " ".join(
        f"{candidates[index][0]} [Page {candidates[index][1]}]" for index in relevant
    )


def _gemini_answer(question: str, chunks: list[Chunk]) -> str | None:
    if not GEMINI_API_KEY or not chunks:
        return None
    try:
        from google import genai

        client = genai.Client(api_key=GEMINI_API_KEY)
        context = "\n\n".join(f"[Page {chunk.page}]\n{chunk.text}" for chunk in chunks)
        response = client.models.generate_content(
            model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
            contents=(
                "Answer the user's question using only the supplied contract excerpts. "
                "Cite every factual statement with the exact source marker [Page N]. "
                "If the answer is not present, say so. Do not invent terms.\n\n"
                f"Contract excerpts:\n{context}\n\nQuestion: {question}"
            ),
        )
        answer = getattr(response, "text", None)
        return answer.strip() if answer else None
    except Exception:
        logger.warning("Gemini Q&A failed; using local answer generation.", exc_info=True)
        return None


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "DocuMind AI"}


@app.get("/api/documents/sample")
def load_sample() -> dict[str, Any]:
    document = _build_document(
        "Northstar Analytics — Master Services Agreement.pdf",
        [(index, text) for index, text in enumerate(SAMPLE_PAGES, start=1)],
        "Northstar Analytics, Inc.",
        "Master Services Agreement",
    )
    _save_document(document)
    return _public_document(document)


@app.post("/api/documents")
async def upload_document(file: UploadFile = File(...)) -> dict[str, Any]:
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=415, detail="Please upload a PDF document.")
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="The PDF exceeds the 20 MB upload limit.")
    if not content.startswith(b"%PDF"):
        raise HTTPException(status_code=400, detail="The uploaded file is not a valid PDF.")
    try:
        reader = PdfReader(io.BytesIO(content), strict=False)
        if reader.is_encrypted:
            raise HTTPException(status_code=422, detail="Password-protected PDFs are not supported.")
        if len(reader.pages) > MAX_PDF_PAGES:
            raise HTTPException(
                status_code=413,
                detail=f"PDFs are limited to {MAX_PDF_PAGES} pages.",
            )
        pages = [
            (index, page.extract_text() or "")
            for index, page in enumerate(reader.pages, start=1)
        ]
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=422, detail="Could not read this PDF. Please try another file.") from exc
    if not any(text.strip() for _, text in pages):
        raise HTTPException(
            status_code=422,
            detail="No selectable text was found. Scanned PDFs require OCR before analysis.",
        )
    filename = os.path.basename(file.filename)
    document = _build_document(filename, pages, "Not identified", "Contract")
    return _public_document(_save_document(document))


@app.post("/api/documents/{document_id}/ask")
def ask_question(document_id: str, request: AskRequest) -> dict[str, Any]:
    document = _find_document(document_id)
    chunks = _retrieve(document, request.question)
    gemini_answer = _gemini_answer(request.question, chunks)
    answer = gemini_answer or _fallback_answer(request.question, chunks)
    citations = [
        {"page": chunk.page, "excerpt": chunk.text[:360]}
        for chunk in chunks
        if f"[Page {chunk.page}]" in answer or len(chunks) == 1
    ]
    if not citations and chunks:
        citations = [{"page": chunk.page, "excerpt": chunk.text[:360]} for chunk in chunks[:2]]
    return {
        "answer": answer,
        "citations": citations,
        "engine": "gemini" if gemini_answer else "local",
    }


def _audit_payload(document: DocumentRecord) -> dict[str, Any]:
    return {
        "report": "DocuMind AI Risk Audit",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "document": _public_document(document),
        "risk_assessment": {
            "score": document.risk_score,
            "level": document.risk_level,
            "method": "Automated screening; review by qualified counsel is recommended.",
        },
        "key_clauses": document.clauses,
    }


@app.get("/api/documents/{document_id}/export")
def export_report(document_id: str, format: str = "json") -> StreamingResponse:
    document = _find_document(document_id)
    report = _audit_payload(document)
    if format.lower() == "json":
        content = json.dumps(report, indent=2, ensure_ascii=False).encode("utf-8")
        return StreamingResponse(
            io.BytesIO(content),
            media_type="application/json",
            headers={"Content-Disposition": 'attachment; filename="documind-risk-audit.json"'},
        )
    if format.lower() == "xlsx":
        try:
            from openpyxl import Workbook
        except ImportError as exc:
            raise HTTPException(status_code=503, detail="Excel export is unavailable on this server.") from exc
        workbook = Workbook()
        summary = workbook.active
        summary.title = "Risk Summary"
        summary.append(["DocuMind AI — Risk Audit"])
        summary.append(["Document", document.name])
        summary.append(["Counterparty", document.counterparty])
        summary.append(["Contract type", document.contract_type])
        summary.append(["Pages", document.page_count])
        summary.append(["Risk score", f"{document.risk_score}/100"])
        summary.append(["Risk level", document.risk_level])
        summary.append(["Generated at", report["generated_at"]])
        summary.append(["Review note", report["risk_assessment"]["method"]])
        clauses = workbook.create_sheet("Key Clauses")
        clauses.append(["Clause", "Extracted summary"])
        for clause in document.clauses:
            clauses.append([clause["name"], clause["summary"]])
        for sheet in workbook.worksheets:
            sheet.freeze_panes = "A2"
            sheet.column_dimensions["A"].width = 28
            sheet.column_dimensions["B"].width = 100
            for row in sheet.iter_rows():
                for cell in row:
                    cell.alignment = cell.alignment.copy(wrap_text=True, vertical="top")
        output = io.BytesIO()
        workbook.save(output)
        output.seek(0)
        return StreamingResponse(
            output,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": 'attachment; filename="documind-risk-audit.xlsx"'},
        )
    raise HTTPException(status_code=400, detail="Export format must be json or xlsx.")
