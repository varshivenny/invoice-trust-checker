# Questions & Assumptions — City Council Invoice Verification Tool

## Questions I Would Ask the City Council
1. **Duplicate Detection Window & Scope:** Should duplicates be checked strictly by `(Vendor + Invoice Number)`, or also flag same-vendor + same-amount invoices within a rolling 30/60-day window (in case a supplier reissues an invoice with a new reference)?
2. **Existing Payment Ledger Integration:** Can the tool query the council's existing ERP/Accounts Payable database or export a CSV/JSON batch with an idempotency key so already-paid invoices are caught across all clerks?
3. **Approval Thresholds & Purchase Orders (POs):** Above what monetary threshold (e.g., £500 or £1,000) must an invoice require a matching Purchase Order number or manager sign-off regardless of OCR confidence?
4. **Tax & Rounding Tolerances:** What rounding variance (e.g., £0.01–£0.05) is acceptable on line-item VAT calculations, and do you receive multi-currency or VAT-exempt invoices?
5. **Retention & Audit Compliance:** How long must extracted JSON records, confidence flags, and clerk approval logs be retained for public-sector financial audits?

## Assumptions Made Where Answers Were Missing
1. **Human-in-the-Loop Safety First:** The AI never auto-pays an invoice. It classifies invoices into **Safe to Approve** (all core fields present with ≥75–80% confidence, math reconciles within 0.05, and zero duplicate matches) or **Needs Human Look** (any anomaly triggers explicit warning flags).
2. **Two-Tier Duplicate Detection:** Because I do not have access to the council's historical payment ledger, the app persists all processed invoices in a local SQLite database (`invoices.db`) and flags both exact matches (`same vendor + same invoice number`) and soft matches (`same vendor + identical total`).
3. **Strict Anti-Hallucination Extraction:** If a field on a poor scan is unreadable or missing, the model is instructed to return `null` and lower its confidence score rather than guess.
4. **Supported Inputs:** Assumed single-invoice PDFs and standard image scans (`PNG`, `JPG`, `JPEG`) in English; multi-invoice bundled PDFs are treated as an out-of-scope edge case to flag for manual splitting.