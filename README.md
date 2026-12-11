# The Invoice That Almost Got Paid: <Korivi Varshitha>

## The problem, in my words
A city council's accounts payable team manually retypes hundreds of PDF and scanned supplier invoices every week. Under high volume, typos happen and duplicate invoices can slip through and get paid twice. The council needs a lightweight web tool that extracts structured invoice data using AI while clearly separating invoices that are **Safe to Approve** from those that **Need a Human Look**—so clerks stay in control and catch errors before money leaves the bank.

## Questions I asked (and the answers), and questions I'd still ask
*(No live Q&A answers were received before building, so I documented the questions I would ask the council and built sensible defaults around them—full details in `QUESTIONS_AND_ASSUMPTIONS.md`.)*
- **Duplicate matching rules:** Should duplicates be flagged only on `(Vendor + Invoice Number)`, or also on `(Vendor + Same Total)` within a date window?
- **Historical ledger access:** Can we connect to the council's ERP/payment system so previously paid invoices are checked across all clerks?
- **PO & approval thresholds:** Above what pound amount is a Purchase Order number mandatory regardless of OCR quality?
- **Rounding tolerance:** Is a £0.01–£0.05 variance acceptable for line-item tax rounding?

## Assumptions I made
- **AI assists, clerks decide:** The tool never auto-pays; it flags `Safe to Approve` only when all core fields are present above confidence thresholds, arithmetic reconciles, and no duplicate exists.
- **Persistent local ledger:** Without an external council database, processed invoices are stored in SQLite (`invoices.db`) so duplicate checks persist across sessions and reloads.
- **Strict null-over-guessing:** Unreadable fields on poor scans must return `null` with low confidence rather than being guessed by the model.
- **Scope:** Single-invoice PDFs and standard image scans (`PNG`, `JPG`, `JPEG`) in English.

## What I built and how to run it
I built a **Streamlit + Python + Gemini Structured Output + SQLite** web application (`app.py`) featuring:
1. **Multimodal Invoice Extraction:** Accepts PDFs (combining native PDF bytes + embedded text cross-check) and scanned images, returning validated Pydantic JSON with per-field confidence scores.
2. **Deterministic Verification Engine:**
   - Checks presence and confidence (`>= 0.75` for vendor/invoice #/date, `>= 0.80` for total).
   - Verifies line-item math (`qty × unit_price = line_total`), line-item sum vs. subtotal, and `subtotal + tax = total` (within `0.05` tolerance).
   - Checks SQLite history for exact duplicates (`vendor + invoice #`) and soft duplicates (`vendor + total`).
3. **Clerk Review Queue & Audit Log:** Lets clerks approve, hold, or reject invoices with audit notes.

### Run Locally
```bash
git clone <your-repo-url>
cd invoice-trust-checker
pip install -r requirements.txt
export GEMINI_API_KEY="your_api_key_here"
python generate_test_invoices.py   # Optional: creates 6 test invoices
streamlit run app.py
```

Structure:

```
invoice-trust-checker/
├── app.py
├── generate_test_invoices.py
├── requirements.txt
├── README.md
├── QUESTIONS_AND_ASSUMPTIONS.md
└── VERIFICATION_LOG.md
```
