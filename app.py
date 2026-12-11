import io
import json
import os
import sqlite3
from datetime import datetime
from typing import List, Optional

import streamlit as st
from google import genai
from google.genai import types
from PIL import Image
from pypdf import PdfReader
from pydantic import BaseModel, Field

st.set_page_config(
    page_title="Council Invoice Trust Checker",
    page_icon="🧾",
    layout="wide",
)

DB_PATH = "invoices.db"


# --- Database Setup (Persistent Duplicate & Audit History) ---
def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS invoices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uploaded_at TEXT NOT NULL,
            filename TEXT NOT NULL,
            vendor_name TEXT,
            invoice_number TEXT,
            invoice_date TEXT,
            due_date TEXT,
            currency TEXT,
            subtotal REAL,
            tax_amount REAL,
            total_amount REAL,
            trust_status TEXT NOT NULL,
            reasons_json TEXT NOT NULL,
            raw_json TEXT NOT NULL,
            clerk_decision TEXT NOT NULL DEFAULT 'Pending',
            clerk_note TEXT DEFAULT ''
        )
        """
    )
    conn.commit()
    conn.close()


def fetch_all_invoices() -> list[dict]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT * FROM invoices ORDER BY id DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def save_invoice(
    filename: str,
    inv: "InvoiceExtraction",
    trust: dict,
) -> int:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute(
        """
        INSERT INTO invoices (
            uploaded_at, filename, vendor_name, invoice_number, invoice_date,
            due_date, currency, subtotal, tax_amount, total_amount,
            trust_status, reasons_json, raw_json, clerk_decision
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Pending')
        """,
        (
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            filename,
            inv.vendor_name,
            inv.invoice_number,
            inv.invoice_date,
            inv.due_date,
            inv.currency,
            inv.subtotal,
            inv.tax_amount,
            inv.total_amount,
            trust["status"],
            json.dumps(trust["reasons"]),
            inv.model_dump_json(),
        ),
    )
    conn.commit()
    new_id = cur.lastrowid
    conn.close()
    return new_id


def update_clerk_decision(invoice_id: int, decision: str, note: str):
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "UPDATE invoices SET clerk_decision = ?, clerk_note = ? WHERE id = ?",
        (decision, note, invoice_id),
    )
    conn.commit()
    conn.close()


init_db()


# --- Structured Output Schema ---
class LineItem(BaseModel):
    description: str
    quantity: Optional[float] = None
    unit_price: Optional[float] = None
    total: Optional[float] = None
    confidence: float = Field(ge=0.0, le=1.0, default=0.8)


class InvoiceExtraction(BaseModel):
    vendor_name: Optional[str] = None
    vendor_confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    invoice_number: Optional[str] = None
    invoice_number_confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    invoice_date: Optional[str] = Field(default=None, description="YYYY-MM-DD if possible")
    due_date: Optional[str] = Field(default=None, description="YYYY-MM-DD if possible")
    date_confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    currency: str = Field(default="GBP")
    subtotal: Optional[float] = None
    tax_amount: Optional[float] = None
    total_amount: Optional[float] = None
    total_confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    line_items: List[LineItem] = Field(default_factory=list)
    document_quality_notes: Optional[str] = None


# --- File & AI Extraction ---
def file_to_parts(uploaded_file) -> list:
    raw_bytes = uploaded_file.getvalue()
    mime = uploaded_file.type or ""

    if mime == "application/pdf" or uploaded_file.name.lower().endswith(".pdf"):
        reader = PdfReader(io.BytesIO(raw_bytes))
        extracted_text = "\n".join(
            (page.extract_text() or "") for page in reader.pages
        ).strip()
        parts = [types.Part.from_bytes(data=raw_bytes, mime_type="application/pdf")]
        if extracted_text:
            parts.append(f"Embedded PDF text for cross-check:\n{extracted_text[:4000]}")
        return parts

    img = Image.open(io.BytesIO(raw_bytes))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return [types.Part.from_bytes(data=buf.getvalue(), mime_type="image/png")]


def extract_invoice(
    uploaded_file,
    api_key: str,
    model_name: str = "gemini-3.5-flash-lite",
) -> InvoiceExtraction:
    client = genai.Client(api_key=api_key)
    prompt = """
    You are an accounts payable extraction assistant for a city council finance team.
    Extract vendor_name, invoice_number, invoice_date, due_date, currency, subtotal,
    tax_amount, total_amount, and line_items from the supplier invoice.

    Strict Rules:
    1. Never guess or invent missing numbers or invoice numbers. Return null if unreadable.
    2. Set confidence scores honestly between 0.0 and 1.0:
       - Below 0.75 if text is blurry, skewed, low-resolution, handwritten, or partially cut off.
       - 0.90+ only when text is crisp and unambiguous.
    3. Note any visual issues (blur, tilt, missing page, handwritten edits) in document_quality_notes.
    """
    contents = file_to_parts(uploaded_file) + [prompt]

    response = client.models.generate_content(
        model=model_name,
        contents=contents,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=InvoiceExtraction,
            temperature=0.1,
        ),
    )
    return InvoiceExtraction.model_validate_json(response.text)


# --- Deterministic Trust & Duplicate Verification ---
def evaluate_trust(inv: InvoiceExtraction, history: list[dict]) -> dict:
    reasons = []
    passed = []

    # 1. Core Field Presence & Confidence
    if not inv.vendor_name or inv.vendor_confidence < 0.75:
        reasons.append(
            f"Vendor name missing or low confidence ({inv.vendor_confidence:.0%})"
        )
    else:
        passed.append(f"Vendor verified ({inv.vendor_confidence:.0%} confidence)")

    if not inv.invoice_number or inv.invoice_number_confidence < 0.75:
        reasons.append(
            f"Invoice number missing or low confidence ({inv.invoice_number_confidence:.0%})"
        )
    else:
        passed.append(f"Invoice # verified ({inv.invoice_number_confidence:.0%} confidence)")

    if not inv.invoice_date or inv.date_confidence < 0.75:
        reasons.append(
            f"Invoice date missing or low confidence ({inv.date_confidence:.0%})"
        )
    else:
        passed.append(f"Invoice date verified ({inv.date_confidence:.0%} confidence)")

    if inv.total_amount is None or inv.total_confidence < 0.80:
        reasons.append(
            f"Total amount missing or low confidence ({inv.total_confidence:.0%})"
        )
    elif inv.total_amount <= 0:
        reasons.append("Total amount is zero or negative")
    else:
        passed.append(f"Total amount verified ({inv.total_confidence:.0%} confidence)")

    # 2. Line-Item & Total Math Audit
    if not inv.line_items:
        reasons.append("No line items extracted — clerk must verify breakdown")
    else:
        item_totals = []
        for idx, li in enumerate(inv.line_items, start=1):
            if li.confidence < 0.75:
                reasons.append(
                    f"Line item #{idx} ('{li.description}') has low confidence ({li.confidence:.0%})"
                )
            if (
                li.quantity is not None
                and li.unit_price is not None
                and li.total is not None
            ):
                calc_line = round(li.quantity * li.unit_price, 2)
                if abs(calc_line - li.total) > 0.05:
                    reasons.append(
                        f"Line item #{idx} math mismatch: {li.quantity} × {li.unit_price:.2f} = {calc_line:.2f}, invoice shows {li.total:.2f}"
                    )
            if li.total is not None:
                item_totals.append(li.total)

        if len(item_totals) == len(inv.line_items) and item_totals:
            sum_lines = round(sum(item_totals), 2)
            if inv.subtotal is not None and abs(sum_lines - inv.subtotal) > 0.05:
                reasons.append(
                    f"Line items sum ({sum_lines:.2f}) does not match subtotal ({inv.subtotal:.2f})"
                )
            elif inv.subtotal is not None:
                passed.append("Line items sum reconciles with subtotal")

    if inv.subtotal is not None and inv.total_amount is not None:
        tax = inv.tax_amount or 0.0
        expected_total = round(inv.subtotal + tax, 2)
        if abs(expected_total - inv.total_amount) > 0.05:
            reasons.append(
                f"Subtotal + tax ({expected_total:.2f}) does not match total ({inv.total_amount:.2f})"
            )
        else:
            passed.append("Subtotal + tax reconciles with final total")

    # 3. Duplicate Payment Prevention
    vendor_norm = (inv.vendor_name or "").strip().lower()
    inv_num_norm = (inv.invoice_number or "").strip().lower()

    for prev in history:
        p_vendor = (prev.get("vendor_name") or "").strip().lower()
        p_num = (prev.get("invoice_number") or "").strip().lower()
        p_total = prev.get("total_amount")
        p_status = prev.get("clerk_decision", "Pending")

        if vendor_norm and inv_num_norm and vendor_norm == p_vendor and inv_num_norm == p_num:
            reasons.append(
                f"DUPLICATE INVOICE ALERT: Matches '{prev['filename']}' (uploaded {prev['uploaded_at']}, status: {p_status})"
            )
        elif (
            vendor_norm
            and inv.total_amount is not None
            and vendor_norm == p_vendor
            and p_total is not None
            and abs(float(p_total) - float(inv.total_amount)) < 0.01
        ):
            reasons.append(
                f"POSSIBLE DUPLICATE: Same vendor and identical total ({inv.total_amount:.2f}) as '{prev['filename']}'"
            )

    status = "Safe to Approve" if not reasons else "Needs Human Look"
    return {"status": status, "reasons": reasons, "passed": passed}


# --- UI Layout ---
st.title("🧾 City Council Invoice Trust & Verification Tool")
st.caption(
    "Structured AI extraction + deterministic math & duplicate checks so clerks know what is safe to pay."
)

with st.sidebar:
    st.header("Configuration")
    api_key = os.getenv("GEMINI_API_KEY", "") or st.text_input(
        "Gemini API Key",
        type="password",
        help="Required if GEMINI_API_KEY is not set in environment variables.",
    )
    model_name = st.selectbox(
        "Gemini Model",
        ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.8-flash"],
        index=0,
    )
    st.markdown("---")
    st.markdown("**How Trust Decisions Work**")
    st.markdown(
        "- **Safe to Approve**: All core fields ≥75–80% confidence, math reconciles within 0.05, and no duplicate match.\n"
        "- **Needs Human Look**: Any low confidence, missing field, math discrepancy, or duplicate alert."
    )

tab_upload, tab_queue = st.tabs(["📤 Upload & Check Invoice", "📋 Clerk Review Queue & Audit Log"])

with tab_upload:
    uploaded = st.file_uploader(
        "Upload supplier invoice (PDF, PNG, JPG)",
        type=["pdf", "png", "jpg", "jpeg"],
    )

    if uploaded:
        col_preview, col_action = st.columns([1, 2])
        with col_preview:
            if uploaded.type and uploaded.type.startswith("image/"):
                st.image(uploaded, caption=uploaded.name, use_container_width=True)
            else:
                st.info(f"PDF ready: **{uploaded.name}** ({uploaded.size / 1024:.1f} KB)")

        with col_action:
            if st.button("Run Extraction & Trust Checks", type="primary"):
                if not api_key:
                    st.error("Please provide a GEMINI_API_KEY in the sidebar or environment.")
                else:
                    with st.spinner("Extracting invoice fields and running verification checks..."):
                        try:
                            history = fetch_all_invoices()
                            extracted = extract_invoice(uploaded, api_key, model_name=model_name)
                            trust = evaluate_trust(extracted, history)
                            new_id = save_invoice(uploaded.name, extracted, trust)
                            st.session_state["selected_invoice_id"] = new_id
                            st.rerun()
                        except Exception as exc:
                            st.error(f"Error processing invoice: {exc}")

    invoices = fetch_all_invoices()
    if invoices:
        selected_id = st.session_state.get("selected_invoice_id", invoices[0]["id"])
        current = next((i for i in invoices if i["id"] == selected_id), invoices[0])
        inv = InvoiceExtraction.model_validate_json(current["raw_json"])
        reasons = json.loads(current["reasons_json"])

        st.divider()
        st.subheader(f"Verification Result: {current['filename']}")

        if current["trust_status"] == "Safe to Approve":
            st.success("✅ **SAFE TO APPROVE** — All confidence, math, and duplicate checks passed.")
        else:
            st.warning("⚠️ **NEEDS HUMAN LOOK** — Flagged issues must be reviewed before payment.")
            for reason in reasons:
                st.markdown(f"- **Flag:** {reason}")

        if inv.document_quality_notes:
            st.info(f"**Document Quality Note:** {inv.document_quality_notes}")

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Vendor", inv.vendor_name or "MISSING", f"Conf: {inv.vendor_confidence:.0%}")
        m2.metric("Invoice #", inv.invoice_number or "MISSING", f"Conf: {inv.invoice_number_confidence:.0%}")
        m3.metric("Invoice Date", inv.invoice_date or "MISSING", f"Conf: {inv.date_confidence:.0%}")
        total_disp = (
            f"{inv.currency} {inv.total_amount:,.2f}"
            if inv.total_amount is not None
            else "MISSING"
        )
        m4.metric("Total Amount", total_disp, f"Conf: {inv.total_confidence:.0%}")

        s1, s2, s3 = st.columns(3)
        s1.write(f"**Due Date:** {inv.due_date or 'Not stated'}")
        s2.write(f"**Subtotal:** {inv.subtotal if inv.subtotal is not None else 'Not stated'}")
        s3.write(f"**Tax:** {inv.tax_amount if inv.tax_amount is not None else 'Not stated'}")

        if inv.line_items:
            st.markdown("#### Extracted Line Items")
            st.dataframe([li.model_dump() for li in inv.line_items], use_container_width=True)

        with st.expander("View Structured JSON Output"):
            st.json(json.loads(current["raw_json"]))

        st.markdown("#### Clerk Payment Decision")
        c_dec, c_note = st.columns([1, 2])
        decisions = [
            "Pending",
            "Approved for Payment",
            "Hold — Duplicate / Discrepancy",
            "Rejected",
        ]
        curr_idx = decisions.index(current["clerk_decision"]) if current["clerk_decision"] in decisions else 0
        with c_dec:
            new_decision = st.selectbox("Action", decisions, index=curr_idx, key=f"dec_{current['id']}")
        with c_note:
            new_note = st.text_input(
                "Clerk Note (optional)",
                value=current["clerk_note"] or "",
                key=f"note_{current['id']}",
            )
        if st.button("Save Clerk Decision", key=f"save_{current['id']}"):
            update_clerk_decision(current["id"], new_decision, new_note)
            st.success("Decision saved to audit log.")
            st.rerun()

with tab_queue:
    invoices = fetch_all_invoices()
    if not invoices:
        st.info("No invoices processed yet. Upload one in the first tab.")
    else:
        summary_rows = [
            {
                "ID": r["id"],
                "Uploaded": r["uploaded_at"],
                "File": r["filename"],
                "Vendor": r["vendor_name"] or "MISSING",
                "Invoice #": r["invoice_number"] or "MISSING",
                "Total": f"{r['currency']} {r['total_amount']:.2f}" if r["total_amount"] is not None else "MISSING",
                "Trust Status": r["trust_status"],
                "Clerk Decision": r["clerk_decision"],
                "Notes": r["clerk_note"],
            }
            for r in invoices
        ]
        st.dataframe(summary_rows, use_container_width=True)