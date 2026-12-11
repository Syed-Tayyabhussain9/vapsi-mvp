"""
Synthetic Pakistani SMB dataset for Vapsi — AWSome Build Hackathon 1.0.
ALL RECORDS ARE 100% SYNTHETIC [SYNTHETIC DATA] — NO REAL PERSONAL INFORMATION (Rule 4).
Store Profile: GlowPK Naturals — Synthetic Demo Store (Pakistani D2C Skincare & Wellness).
Covers ALL 4 Tracks:
- Track 01: Orders & Operations
- Track 02: Customers
- Track 03: Growth
- Track 04: People & Teams (Hiring, Onboarding, Shifts & Attendance, Training, Team Sync)
"""

from copy import deepcopy
from datetime import datetime, timezone

STORE_PROFILE = {
    "store_name": "GlowPK Naturals — Synthetic Demo Store",
    "data_label": "SYNTHETIC DATA",
    "currency": "PKR",
    "supplier_name": "Lahore Botanicals Wholesale [SYNTHETIC]",
    "supplier_phone": "+92-300-0000999",
}

DEFAULT_GUARDRAILS = {
    "max_discount_pct": 15,
    "standard_shipping_pkr": 200,
    "free_shipping_threshold_pkr": 3000,
    "cod_risk_threshold": 2,
    "low_stock_threshold": 6,
}

INITIAL_CATALOG = [
    {
        "sku": "SKU-01",
        "name": "Vitamin C Brightening Serum",
        "aliases": ["vitamin c", "vit c", "serum", "brightening serum", "وٹامن سی", "سیرم"],
        "price_pkr": 2200,
        "cogs_pkr": 750,
        "stock": 18,
        "replenishment_days": 30,
        "upsell_sku": "SKU-02",
        "upsell_bundle_price_pkr": 3400,
        "upsell_offer": "Pair with Sunblock SPF 50 for Rs. 3,400 (Save Rs. 400 + Free COD)",
    },
    {
        "sku": "SKU-02",
        "name": "Sunblock SPF 50 Gel",
        "aliases": ["sunblock", "sunscreen", "spf", "spf 50", "سن بلاک"],
        "price_pkr": 1600,
        "cogs_pkr": 520,
        "stock": 24,
        "replenishment_days": 30,
        "upsell_sku": "SKU-02",
        "upsell_bundle_price_pkr": 2900,
        "upsell_offer": "Buy 2 for Rs. 2,900 (Save Rs. 300)",
    },
    {
        "sku": "SKU-03",
        "name": "Niacinamide Barrier Moisturizer",
        "aliases": ["niacinamide", "moisturizer", "moisturiser", "barrier cream", "موئسچرائزر"],
        "price_pkr": 1850,
        "cogs_pkr": 600,
        "stock": 15,
        "replenishment_days": 35,
        "upsell_sku": "SKU-05",
        "upsell_bundle_price_pkr": 2750,
        "upsell_offer": "Add Gentle Salicylic Cleanser for Rs. 2,750 total (Save Rs. 300)",
    },
    {
        "sku": "SKU-04",
        "name": "Rosemary Hair Growth Oil",
        "aliases": ["rosemary", "hair oil", "oil", "hair growth", "تیل", "ہیر آئل"],
        "price_pkr": 1950,
        "cogs_pkr": 620,
        "stock": 9,
        "replenishment_days": 45,
        "upsell_sku": "SKU-04",
        "upsell_bundle_price_pkr": 3500,
        "upsell_offer": "2-Bottle 90-Day Course for Rs. 3,500 (Save Rs. 400 + Free COD)",
    },
    {
        "sku": "SKU-05",
        "name": "Gentle Salicylic Cleanser",
        "aliases": ["cleanser", "facewash", "face wash", "salicylic", "کلینزر"],
        "price_pkr": 1200,
        "cogs_pkr": 380,
        "stock": 22,
        "replenishment_days": 30,
        "upsell_sku": "SKU-03",
        "upsell_bundle_price_pkr": 2750,
        "upsell_offer": "Complete Acne Duo with Niacinamide Moisturizer for Rs. 2,750 (Save Rs. 300)",
    },
    {
        "sku": "SKU-06",
        "name": "Under-Eye Peptide Roll-On",
        "aliases": ["under eye", "eye roll", "peptide", "dark circles", "roll on"],
        "price_pkr": 1450,
        "cogs_pkr": 450,
        "stock": 12,
        "replenishment_days": 40,
        "upsell_sku": "SKU-01",
        "upsell_bundle_price_pkr": 3300,
        "upsell_offer": "Add Vitamin C Serum for Rs. 3,300 (Save Rs. 350 + Free COD)",
    },
    {
        "sku": "SKU-07",
        "name": "Retinol 0.2% Night Treatment",
        "aliases": ["retinol", "night treatment", "night serum", "anti aging"],
        "price_pkr": 2400,
        "cogs_pkr": 800,
        "stock": 14,
        "replenishment_days": 45,
        "upsell_sku": "SKU-03",
        "upsell_bundle_price_pkr": 3800,
        "upsell_offer": "Add Niacinamide Barrier Moisturizer for Rs. 3,800 (Save Rs. 450 + Free COD)",
    },
    {
        "sku": "SKU-08",
        "name": "Hydrating Rose Mist & Toner",
        "aliases": ["rose mist", "toner", "mist", "rose water", "ٹونر"],
        "price_pkr": 950,
        "cogs_pkr": 290,
        "stock": 30,
        "replenishment_days": 25,
        "upsell_sku": "SKU-08",
        "upsell_bundle_price_pkr": 750,
        "upsell_offer": "Add-on to any order for Rs. 750 flat (Save Rs. 200)",
    },
]

INITIAL_CUSTOMERS = [
    {
        "customer_id": "CUST-01",
        "name": "Ayesha Tariq",
        "city": "Islamabad",
        "phone": "+92-300-0000101",
        "completed_orders": 2,
        "rto_returns": 0,
        "tier": "REPEAT",
        "risk_profile": "LOW",
        "last_purchased_sku": "SKU-01",
        "days_since_last_order": 32,
        "notes": "Reliable repeat buyer. Vitamin C Serum reorder cycle overdue (32/30 days).",
        "synthetic_tag": "[SYNTHETIC DATA]",
    },
    {
        "customer_id": "CUST-02",
        "name": "Bilal Ahmed",
        "city": "Lahore",
        "phone": "+92-300-0000102",
        "completed_orders": 1,
        "rto_returns": 0,
        "tier": "REPEAT",
        "risk_profile": "LOW",
        "last_purchased_sku": "SKU-04",
        "days_since_last_order": 46,
        "notes": "Overdue for 45-day Rosemary Hair Oil reorder.",
        "synthetic_tag": "[SYNTHETIC DATA]",
    },
    {
        "customer_id": "CUST-03",
        "name": "Kamran Siddiqui",
        "city": "Karachi",
        "phone": "+92-300-0000103",
        "completed_orders": 1,
        "rto_returns": 3,
        "tier": "HIGH_RISK",
        "risk_profile": "HIGH",
        "last_purchased_sku": "SKU-04",
        "days_since_last_order": 14,
        "notes": "3 prior COD Return-to-Origin refusals. Must phone-verify or take advance payment.",
        "synthetic_tag": "[SYNTHETIC DATA]",
    },
    {
        "customer_id": "CUST-04",
        "name": "Zara Malik",
        "city": "Rawalpindi",
        "phone": "+92-300-0000104",
        "completed_orders": 0,
        "rto_returns": 0,
        "tier": "NEW",
        "risk_profile": "LOW",
        "last_purchased_sku": None,
        "days_since_last_order": None,
        "notes": "New prospective buyer with zero prior orders.",
        "synthetic_tag": "[SYNTHETIC DATA]",
    },
    {
        "customer_id": "CUST-05",
        "name": "Usman Ghani",
        "city": "Peshawar",
        "phone": "+92-300-0000105",
        "completed_orders": 3,
        "rto_returns": 0,
        "tier": "VIP",
        "risk_profile": "LOW",
        "last_purchased_sku": "SKU-02",
        "days_since_last_order": 29,
        "notes": "VIP loyal buyer (3/3 successful COD deliveries). Eligible for loyalty bundle perks.",
        "synthetic_tag": "[SYNTHETIC DATA]",
    },
    {
        "customer_id": "CUST-06",
        "name": "Hina Pervez",
        "city": "Faisalabad",
        "phone": "+92-300-0000106",
        "completed_orders": 1,
        "rto_returns": 1,
        "tier": "STANDARD",
        "risk_profile": "MEDIUM",
        "last_purchased_sku": "SKU-03",
        "days_since_last_order": 18,
        "notes": "1 prior RTO return. Confirm full street address and landmark before shipping.",
        "synthetic_tag": "[SYNTHETIC DATA]",
    },
]

# ----------------------------------------------------------------------
# Track 04: People & Teams — Synthetic Staff, Onboarding & Applicants
# ----------------------------------------------------------------------

ONBOARDING_MODULES = [
    {"id": "MOD-1", "title": "COD Fraud & RTO Phone-Check SOP", "duration": "4 min (Roman Urdu)"},
    {"id": "MOD-2", "title": "Bubble-Wrap Glass Serum Packing Guide", "duration": "3 min (Visual)"},
    {"id": "MOD-3", "title": "Max 15% Discount & Bundle Pricing Rules", "duration": "5 min (SOP)"},
    {"id": "MOD-4", "title": "Handling Angry / Delayed Parcel Chats", "duration": "4 min (Scripts)"},
]

INITIAL_STAFF = [
    {
        "staff_id": "STF-01",
        "name": "Hamza Farooq",
        "role": "WhatsApp Sales Operator",
        "shift": "Morning (9:00 AM – 5:00 PM)",
        "phone": "+92-300-0000201",
        "status": "ON_SHIFT",
        "check_in_time": "09:04 AM",
        "monthly_shifts_completed": 19,
        "late_days": 1,
        "completed_modules": ["MOD-1", "MOD-2", "MOD-3", "MOD-4"],
        "synthetic_tag": "[SYNTHETIC DATA]",
    },
    {
        "staff_id": "STF-02",
        "name": "Sana Tariq",
        "role": "Evening Chat & Retention Agent",
        "shift": "Evening (5:00 PM – 12:00 AM)",
        "phone": "+92-300-0000202",
        "status": "ON_SHIFT",
        "check_in_time": "04:58 PM",
        "monthly_shifts_completed": 14,
        "late_days": 0,
        "completed_modules": ["MOD-1", "MOD-3"],
        "synthetic_tag": "[SYNTHETIC DATA]",
    },
    {
        "staff_id": "STF-03",
        "name": "Faisal Mehmood",
        "role": "Warehouse Packer & Stock Lead",
        "shift": "Day (10:00 AM – 6:00 PM)",
        "phone": "+92-300-0000203",
        "status": "LATE",
        "check_in_time": "10:35 AM",
        "monthly_shifts_completed": 21,
        "late_days": 3,
        "completed_modules": ["MOD-2"],
        "synthetic_tag": "[SYNTHETIC DATA]",
    },
    {
        "staff_id": "STF-04",
        "name": "Rizwan Ali",
        "role": "Local Delivery & Courier Coordinator",
        "shift": "Day (11:00 AM – 7:00 PM)",
        "phone": "+92-300-0000204",
        "status": "LEAVE_PENDING",
        "check_in_time": None,
        "monthly_shifts_completed": 18,
        "late_days": 0,
        "completed_modules": ["MOD-1", "MOD-2", "MOD-4"],
        "leave_note": "Requested 1 day family leave tomorrow (awaiting owner approval)",
        "synthetic_tag": "[SYNTHETIC DATA]",
    },
]

INITIAL_APPLICANTS = [
    {
        "applicant_id": "APP-01",
        "name": "Saad Raza",
        "role": "WhatsApp Sales Operator",
        "city": "Islamabad",
        "phone": "+92-300-0000301",
        "message": "Assalam-o-Alaikum sir, maine 1.5 saal aik clothing D2C brand ke WhatsApp orders aur TCS booking handle ki hai. Roman Urdu typing fast hai, evening shift kar sakta hoon, expected salary 32k.",
        "status": "PENDING_REVIEW",
        "ai_source": "aws_bedrock",
        "fit_score": 91,
        "recommendation": "STRONG_FIT",
        "extracted_experience": "1.5 years D2C WhatsApp orders & TCS booking",
        "expected_salary_pkr": 32000,
        "ai_summary": "Strong match: direct Pakistani D2C WhatsApp & courier experience, evening shift available, salary within SMB budget.",
        "draft_reply_roman_urdu": "Assalam-o-Alaikum Saad! Aap ka experience bohat acha laga. Kya aap kal dopehar 2 baje 15-minute phone/WhatsApp interview ke liye available hain?",
        "created_at": "2026-12-11T16:30:00+00:00",
        "synthetic_tag": "[SYNTHETIC DATA]",
    },
    {
        "applicant_id": "APP-02",
        "name": "Taimoor Khan",
        "role": "Warehouse Packer & Stock Lead",
        "city": "Rawalpindi",
        "phone": "+92-300-0000302",
        "message": "sir job chahiye koi bhi kaam kar loon ga, pehle shop ka experience nahi hai lekin jaldi seekh loon ga, salary 48k chahiye aur sirf 4 ghante kaam kar sakta hoon.",
        "status": "PENDING_REVIEW",
        "ai_source": "aws_bedrock",
        "fit_score": 38,
        "recommendation": "LOW_FIT",
        "extracted_experience": "No prior warehouse/packing experience; part-time only (4 hrs)",
        "expected_salary_pkr": 48000,
        "ai_summary": "Low match: requests Rs. 48,000 for only 4 hours/day with no packing experience. Human review required before rejecting (Rule 3).",
        "draft_reply_roman_urdu": "Assalam-o-Alaikum Taimoor! Apply karne ka shukriya. Filhaal humein full-time warehouse shift ke liye candidate chahiye, lekin hum aap ka number future part-time opening ke liye save rakh rahe hain.",
        "created_at": "2026-12-11T17:10:00+00:00",
        "synthetic_tag": "[SYNTHETIC DATA]",
    },
]

INITIAL_METRICS = {
    "orders_processed": 0,
    "cards_approved": 0,
    "cards_held": 0,
    "time_saved_minutes": 0.0,
    "aov_lift_pkr": 0,
    "retention_revenue_pkr": 0,
    "rto_fees_saved_pkr": 0,
    "simulated_day_offset": 0,
    "applicants_reviewed": 0,
    "handovers_sent": 0,
}


def build_initial_state() -> dict:
    """Return a fresh copy of the full synthetic store operational state (Tracks 1–4)."""
    now_iso = datetime.now(timezone.utc).isoformat()
    return {
        "store": deepcopy(STORE_PROFILE),
        "guardrails": deepcopy(DEFAULT_GUARDRAILS),
        "catalog": deepcopy(INITIAL_CATALOG),
        "customers": deepcopy(INITIAL_CUSTOMERS),
        "actions": [],
        "chats": {
            c["customer_id"]: [
                {
                    "id": f"welcome-{c['customer_id']}",
                    "sender": "system",
                    "text": f"WhatsApp session ready for {c['name']} ({c['city']}) • SYNTHETIC DEMO DATA",
                    "timestamp": now_iso,
                    "is_voice": False,
                }
            ]
            for c in INITIAL_CUSTOMERS
        },
        "dispatch_orders": [],
        "audit_log": [],
        "metrics": deepcopy(INITIAL_METRICS),
        # Track 04: People & Teams
        "onboarding_modules": deepcopy(ONBOARDING_MODULES),
        "staff": deepcopy(INITIAL_STAFF),
        "applicants": deepcopy(INITIAL_APPLICANTS),
        "pending_handover": None,
        "team_broadcasts": [
            {
                "broadcast_id": "BRD-INIT",
                "title": "Morning Opening Brief [SYNTHETIC]",
                "text": "Assalam-o-Alaikum team! Aaj Vitamin C Serum (18 left) aur Rosemary Hair Oil (9 left — low stock alert!) par focus rakhein. High-risk COD orders (2+ RTO) bina phone verification dispatch nahi karne.",
                "sent_at": now_iso,
                "approved_by": "Store Owner",
            }
        ],
        "coach_history": [],
    }
