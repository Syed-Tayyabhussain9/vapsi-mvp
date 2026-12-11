# Vapsi — WhatsApp Revenue, Operations & Retention Co-Pilot for Pakistani SMBs

> **Live Demo (All 4 Tracks on Vercel):** https://vapsi-karobar.vercel.app  
> **AWSome Build Hackathon 1.0 (GIKI)** | Theme: **Karobar, Redefined.**  
> **Target Tracks:** Track 01 (Orders & Operations), Track 02 (Customers), Track 03 (Growth), Track 04 (People & Teams)  
> **Data Notice:** All products, orders, phone numbers, staff, applicants, and customer profiles in this repository and demo are **100% synthetic (`[SYNTHETIC DATA]`)** — zero real personal information is used.

---

## 1. The Problem (Pakistani SMB Reality)

Pakistan's retail economy runs on small and medium businesses (D2C skincare/wellness brands, pharmacies, grocers, and wholesalers) that operate primarily over **WhatsApp and memory** rather than expensive web CRMs:

- **~80–85%+ of Pakistani e-commerce orders are Cash-on-Delivery (COD)**, and **15–25% COD Return-to-Origin (RTO)** rates drain merchant margins through two-way courier fees.
- **Operational Efficiency Leak (Track 01):** Owners spend **4–5 minutes per chat** reading messy Roman Urdu messages/voice notes, checking stock from memory, and manually copying COD addresses late at night.
- **Monetary Conversion Leak (Track 03):** Peak-hour delays (45+ minutes) kill buyer intent, and tired operators miss high-margin bundle upsells and free-shipping thresholds.
- **Customer Retention Leak (Track 02):** Once consumables (serums, hair oils, supplements) run out after 30–45 days, merchants have no system to follow up—losing repeat customers to competitors.

---

## 2. The Solution: Vapsi

Instead of forcing shopkeepers onto multi-tab CRMs they abandon, **Vapsi** is a **Just-In-Time (JIT) WhatsApp Approval Co-Pilot**:

1. **Ingests Unstructured Inputs (Text & Voice):** Parses Roman Urdu, Urdu script (`اردو`), English, and WhatsApp voice notes (live browser mic + simulated Urdu voice notes).
2. **Generates Priority Action Cards via Amazon Bedrock:** Extracts SKU, quantity, city, checks live stock in **Amazon DynamoDB**, scores **COD RTO risk**, and drafts margin-aware bundle upsells within live discount guardrails.
3. **Protects Margins & Stock (Track 01):**
   - Flags High-Risk COD buyers (≥ 2 prior RTOs) with a mandatory **Rule 3 phone-verification gate**.
   - Auto-generates **Low-Stock Supplier Restock PO Cards** when inventory drops below threshold.
   - Builds a **Ready-to-Ship COD Dispatch Sheet** (1-click Copy / Export CSV for TCS, Leopards, PostEx).
4. **Recovers Repeat Revenue (Tracks 02 & 03):** Tracks product depletion cycles (25–45 days) and triggers **+30-Day Personalized Replenishment Nudges** in Roman Urdu.

---

## 3. Architecture & AWS Integration (Rule 1)

```text
WhatsApp Simulator (Text / Urdu / Mic Voice)
        │  POST /api/webhook/message
        ▼
FastAPI Backend (Python 3.12 + Pydantic)
   ├──► Amazon DynamoDB (Table: VapsiEvents, pk/sk Single-Table Design)
   │       Stores Catalog, Customers, Action Cards, Chats, Guardrails, Dispatch, Audit Log
   │       (Auto-falls back to local_state.json if venue Wi-Fi drops)
   └──► Amazon Bedrock (converse() API — Amazon Nova Lite / Claude 3.5 Haiku)
           Injects live Catalog + Customer History + Store Guardrails -> Strict JSON + Roman Urdu Draft
        │
        ▼
Owner JIT Approval Console (Rule 3 Human-in-the-Loop Gate)
   ├──► Approve & Send -> Updates WhatsApp Thread, Deducts Stock, Creates COD Slip, Checks Low Stock
   └──► Hold / Reject  -> Halts Dispatch, Zero Stock Mutation, Logs RTO Fees Saved
```

- **Serverless Cost Model:** Running DynamoDB On-Demand + Amazon Nova Lite costs **under $1.50 USD per 1,000 customer interactions**, making a PKR 2,500–4,000/month SaaS tier immediately ROI-positive for Pakistani SMBs.

---

## 4. Responsible AI & Hackathon Rules Compliance

- **Rule 1 (AWS Services):** Live integration with **Amazon Bedrock** (`bedrock-runtime.converse()`) and **Amazon DynamoDB** (`VapsiEvents` single-table design).
- **Rule 3 (Human-in-the-Loop):** No message is sent, no stock is deducted, and no supplier PO is placed without explicit merchant approval. High-risk COD orders enforce an additional phone/advance verification checkbox, and every human decision is recorded in the **Audit Log**.
- **Rule 4 (Synthetic Data):** Uses fictional store **GlowPK Naturals — Synthetic Demo Store** with 8 synthetic SKUs and 6 synthetic customer profiles (`+92-300-0000101` to `106`), clearly labeled `[SYNTHETIC DATA]` throughout the UI and codebase.

---

## 5. Local Setup & Running Vapsi

### Prerequisites
- Python 3.10+ (tested on Python 3.12)
- An AWS account with **Amazon Bedrock** model access (`us-east-1`) and a **DynamoDB** table named `VapsiEvents` (`pk` String, `sk` String, On-Demand).

### Quick Start (Windows CMD)
```cmd
cd vapsi-mvp
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

Edit `.env` and add your IAM credentials (`AmazonBedrockFullAccess` + `AmazonDynamoDBFullAccess`):
```env
AWS_ACCESS_KEY_ID=your_access_key_here
AWS_SECRET_ACCESS_KEY=your_secret_key_here
AWS_DEFAULT_REGION=us-east-1
BEDROCK_MODEL_ID=us.amazon.nova-lite-v1:0
DYNAMODB_TABLE_NAME=VapsiEvents
```

Start the server:
```cmd
uvicorn main:app --reload
```

Open **`http://127.0.0.1:8000`** in your browser!  
*(Note: Even before adding AWS keys—or if venue Wi-Fi drops—Vapsi automatically switches to its built-in resilience fallback mode and clearly shows its live status badge in the top bar.)*

---

## 6. Project Structure

```text
vapsi-mvp/
├── main.py            # FastAPI backend & 8 REST endpoints
├── aws_service.py     # Amazon Bedrock converse() + DynamoDB single-table + local fallback
├── seed_data.py       # Synthetic GlowPK Naturals catalog (8 SKUs) & 6 customer profiles
├── static/
│   └── index.html     # Single-file split-screen UI (Tailwind CSS + Vanilla ES6 JS + Voice Mic)
├── requirements.txt   # Python dependencies
├── .env.example       # Template for AWS credentials (actual .env is gitignored)
├── .gitignore
└── README.md
```
