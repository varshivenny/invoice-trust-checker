import os
from PIL import Image, ImageDraw, ImageFilter
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

os.makedirs("sample_invoices", exist_ok=True)


def make_pdf(filename, vendor, inv_num, inv_date, due_date, items, subtotal, tax, total):
    path = os.path.join("sample_invoices", filename)
    c = canvas.Canvas(path, pagesize=A4)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(50, 790, vendor)
    c.setFont("Helvetica", 11)
    c.drawString(50, 765, f"Invoice Number: {inv_num}")
    c.drawString(50, 748, f"Invoice Date: {inv_date}")
    c.drawString(50, 731, f"Due Date: {due_date}")
    c.drawString(50, 714, "Bill To: City Council Accounts Payable")

    y = 675
    c.setFont("Helvetica-Bold", 10)
    c.drawString(50, y, "Description")
    c.drawString(300, y, "Qty")
    c.drawString(360, y, "Unit Price")
    c.drawString(450, y, "Total")
    y -= 20

    c.setFont("Helvetica", 10)
    for desc, qty, price, line_total in items:
        c.drawString(50, y, desc)
        c.drawString(300, y, str(qty))
        c.drawString(360, y, f"GBP {price:.2f}")
        c.drawString(450, y, f"GBP {line_total:.2f}")
        y -= 18

    y -= 20
    c.drawString(360, y, f"Subtotal: GBP {subtotal:.2f}")
    y -= 16
    c.drawString(360, y, f"VAT (20%): GBP {tax:.2f}")
    y -= 18
    c.setFont("Helvetica-Bold", 11)
    c.drawString(360, y, f"Total Due: GBP {total:.2f}")
    c.save()


# 1. Clean invoice (Safe to Approve)
make_pdf(
    "01_clean_oakwood_stationery.pdf",
    "Oakwood Office Supplies Ltd",
    "INV-2026-1001",
    "2026-12-01",
    "2026-12-31",
    [
        ("A4 Recycled Printer Paper (10 Boxes)", 10, 25.00, 250.00),
        ("Black Ballpoint Pens (5 Packs)", 5, 10.00, 50.00),
    ],
    300.00,
    60.00,
    360.00,
)

# 2. Exact duplicate of #1 (Must trigger Duplicate Alert)
make_pdf(
    "02_duplicate_oakwood_stationery.pdf",
    "Oakwood Office Supplies Ltd",
    "INV-2026-1001",
    "2026-12-01",
    "2026-12-31",
    [
        ("A4 Recycled Printer Paper (10 Boxes)", 10, 25.00, 250.00),
        ("Black Ballpoint Pens (5 Packs)", 5, 10.00, 50.00),
    ],
    300.00,
    60.00,
    360.00,
)

# 3. Math mismatch invoice (Line items = 400, Subtotal says 450)
make_pdf(
    "03_math_mismatch_metro_cleaning.pdf",
    "Metro Civic Cleaning Services",
    "MC-8842",
    "2026-12-03",
    "2027-01-02",
    [
        ("Town Hall Deep Clean", 1, 250.00, 250.00),
        ("Window & Facade Wash", 1, 150.00, 150.00),
    ],
    450.00,  # Intentional discrepancy
    90.00,
    540.00,
)

# 4. Missing invoice number
make_pdf(
    "04_missing_inv_num_greenpark.pdf",
    "GreenPark Landscaping Co",
    "",  # Missing
    "2026-12-04",
    "2026-12-20",
    [
        ("Winter Grounds Maintenance", 2, 180.00, 360.00),
    ],
    360.00,
    72.00,
    432.00,
)

# 5. Tax discrepancy invoice
make_pdf(
    "05_tax_error_northern_it.pdf",
    "Northern IT Support Ltd",
    "NIT-509",
    "2026-12-05",
    "2026-12-19",
    [
        ("Router Replacement & Config", 2, 120.00, 240.00),
    ],
    240.00,
    80.00,  # Wrong VAT, total says 300
    300.00,
)

# 6. Blurry & tilted scanned image
img = Image.new("RGB", (800, 600), "white")
draw = ImageDraw.Draw(img)
lines = [
    "THAMES ROADWORKS & REPAIR",
    "Invoice #: TR-99?1  (smudged)",
    "Date: 06/12/2026",
    "Pothole Patching - High Street   GBP 620.00",
    "Subtotal: GBP 620.00",
    "VAT: GBP 124.00",
    "TOTAL: GBP 744.00",
]
y_pos = 60
for line in lines:
    draw.text((60, y_pos), line, fill=(55, 55, 55))
    y_pos += 45

scan = img.rotate(4.5, expand=True, fillcolor="white").filter(ImageFilter.GaussianBlur(radius=1.6))
scan.save(os.path.join("sample_invoices", "06_blurry_scan_thames_roadworks.png"))

print("Generated 6 test invoices in ./sample_invoices/")