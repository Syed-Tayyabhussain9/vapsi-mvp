"""
Vapsi FastAPI Backend — AWSome Build Hackathon 1.0
WhatsApp Revenue, Operations & Retention Co-Pilot for Pakistani SMBs.

Endpoints:
- GET  /                               Serves the split-screen web application
- GET  /api/health                     Returns AWS Bedrock + DynamoDB connectivity status
- GET  /api/state                      Returns full operational state (catalog, customers, cards, chats, KPIs, dispatch, audit)
- POST /api/webhook/message            Ingests incoming customer text/voice message -> Bedrock analysis -> PENDING_APPROVAL card
- POST /api/actions/{action_id}/approve Executes Human-in-the-Loop approval (deducts stock, sends reply, creates COD slip, checks low stock)
- POST /api/actions/{action_id}/reject  Holds/rejects risky card with zero inventory/chat mutation
- POST /api/demo/time-travel           Advances store clock +30 days & generates personalized replenishment nudges
- POST /api/guardrails                 Updates live store guardrails (max discount %, COD cutoff, free shipping, low stock)
- POST /api/demo/reset                 Resets synthetic demo state cleanly for rehearsals & live judging
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from aws_service import VapsiAWSService

BASE_DIR = Path(__file__).resolve().parent
STATIC_INDEX = BASE_DIR / "static" / "index.html"

app = FastAPI(
    title="Vapsi — WhatsApp Operations & Revenue Co-Pilot",
    description="AWSome Build Hackathon 1.0 MVP (Amazon Bedrock + Amazon DynamoDB)",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

service = VapsiAWSService()


# ------------------------------------------------------------------
# Pydantic Schemas
# ------------------------------------------------------------------


class IncomingMessageRequest(BaseModel):
    customer_id: str = Field(..., description="Synthetic customer ID (e.g. CUST-01)")
    message: str = Field(..., min_length=1, max_length=1200, description="Customer Roman Urdu / Urdu / English message")
    is_voice: bool = Field(default=False, description="True if transcribed from a WhatsApp voice note")


class ApproveActionRequest(BaseModel):
    edited_reply: Optional[str] = Field(default=None, description="Optional human-edited Roman Urdu reply")
    include_upsell: bool = Field(default=True, description="Whether the approved message includes the upsell offer")
    phone_verified: bool = Field(default=False, description="Required True for HIGH COD risk orders (Rule 3)")


class RejectActionRequest(BaseModel):
    reason: Optional[str] = Field(default="Held by merchant for manual review")


class GuardrailsUpdateRequest(BaseModel):
    max_discount_pct: int = Field(..., ge=0, le=50)
    cod_risk_threshold: int = Field(..., ge=1, le=10)
    free_shipping_threshold_pkr: int = Field(default=3000, ge=500, le=20000)
    low_stock_threshold: int = Field(default=6, ge=1, le=30)


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------


def _find_customer(customer_id: str) -> dict:
    for c in service.state["customers"]:
        if c["customer_id"] == customer_id:
            return c
    raise HTTPException(status_code=404, detail=f"Customer '{customer_id}' not found.")


def _find_sku(sku: str | None) -> dict | None:
    if not sku:
        return None
    for item in service.state["catalog"]:
        if item["sku"] == sku:
            return item
    return None


def _find_action(action_id: str) -> dict:
    for act in service.state["actions"]:
        if act["action_id"] == action_id:
            return act
    raise HTTPException(status_code=404, detail=f"Action card '{action_id}' not found.")


def _append_audit(action_id: str, decision: str, summary: str, edited: bool = False) -> None:
    now_iso = datetime.now(timezone.utc).isoformat()
    entry = {
        "audit_id": f"{now_iso}_{uuid.uuid4().hex[:6]}",
        "action_id": action_id,
        "decision": decision,
        "edited_by_human": edited,
        "summary": summary,
        "timestamp": now_iso,
    }
    service.state["audit_log"].insert(0, entry)
    service.persist_audit(entry)


def _priority_rank(card: dict) -> tuple:
    """Sort pending cards first, then HIGH COD risk / Low Stock / Retention / Orders, newest first."""
    status_order = {"PENDING_APPROVAL": 0, "APPROVED": 1, "HELD": 2}
    analysis = card.get("analysis", {})
    risk_order = 0 if analysis.get("cod_risk_flag") == "HIGH" else (1 if card.get("card_type") == "SUPPLIER_RESTOCK" else 2)
    return (
        status_order.get(card.get("status", "APPROVED"), 3),
        risk_order,
    )


def _serialize_state() -> dict:
    actions_sorted = sorted(
        service.state["actions"],
        key=lambda c: c.get("created_at", ""),
        reverse=True,
    )
    actions_sorted.sort(key=_priority_rank)
    return {
        **service.state,
        "actions": actions_sorted,
        "aws_status": service.get_status(),
    }


# ------------------------------------------------------------------
# Routes
# ------------------------------------------------------------------


@app.get("/", include_in_schema=False)
def serve_frontend():
    if not STATIC_INDEX.exists():
        raise HTTPException(status_code=404, detail="Frontend index.html not found.")
    return FileResponse(STATIC_INDEX)


@app.get("/api/health")
def health_check():
    return {"status": "ok", "aws": service.get_status()}


@app.get("/api/state")
def get_state():
    return _serialize_state()


@app.post("/api/webhook/message")
def receive_whatsapp_message(payload: IncomingMessageRequest):
    customer = _find_customer(payload.customer_id)
    now_iso = datetime.now(timezone.utc).isoformat()

    # 1. Log incoming customer message in WhatsApp simulator thread
    in_msg = {
        "id": f"msg-{uuid.uuid4().hex[:8]}",
        "sender": "customer",
        "text": payload.message.strip(),
        "timestamp": now_iso,
        "is_voice": payload.is_voice,
    }
    service.state["chats"].setdefault(customer["customer_id"], []).append(in_msg)
    service.persist_chat_message(customer["customer_id"], in_msg)

    # 2. Analyze via Amazon Bedrock (or resilient local fallback)
    analysis, ai_source = service.analyze_customer_message(
        customer=customer,
        message=payload.message.strip(),
        is_voice=payload.is_voice,
    )

    # 3. Create PENDING_APPROVAL Action Card (Strict Rule 3 HITL — nothing sent yet!)
    action_id = f"ACT-{uuid.uuid4().hex[:8].upper()}"
    card_type = "HIGH_RISK_ORDER" if analysis["cod_risk_flag"] == "HIGH" else (
        "COMPLAINT" if analysis["intent"] == "COMPLAINT" else "CUSTOMER_MESSAGE"
    )

    card = {
        "action_id": action_id,
        "sk": f"{now_iso}_{action_id}",
        "card_type": card_type,
        "status": "PENDING_APPROVAL",
        "customer_id": customer["customer_id"],
        "customer_name": customer["name"],
        "customer_phone": customer["phone"],
        "customer_message": payload.message.strip(),
        "is_voice": payload.is_voice,
        "ai_source": ai_source,
        "created_at": now_iso,
        "analysis": analysis,
    }

    service.state["actions"].insert(0, card)
    service.persist_action(card)

    return {"action": card, "state": _serialize_state()}


@app.post("/api/actions/{action_id}/approve")
def approve_action(action_id: str, payload: ApproveActionRequest):
    card = _find_action(action_id)
    if card["status"] != "PENDING_APPROVAL":
        raise HTTPException(status_code=400, detail=f"Action card is already {card['status']}.")

    analysis = card["analysis"]

    # Rule 3 Safety Gate: Require explicit phone/advance verification checkbox for HIGH COD risk
    if analysis.get("cod_risk_flag") == "HIGH" and not payload.phone_verified:
        raise HTTPException(
            status_code=400,
            detail="Rule 3 Safety Gate: Confirm phone verification or advance payment before approving a HIGH COD risk order.",
        )

    original_draft = analysis.get("draft_reply_roman_urdu", "")
    final_reply = (payload.edited_reply or original_draft).strip()
    was_edited = bool(payload.edited_reply and payload.edited_reply.strip() != original_draft.strip())

    now_iso = datetime.now(timezone.utc).isoformat()
    card["status"] = "APPROVED"
    card["approved_at"] = now_iso
    card["final_reply_sent"] = final_reply
    card["edited_by_human"] = was_edited

    metrics = service.state["metrics"]
    metrics["cards_approved"] += 1
    metrics["time_saved_minutes"] = round(metrics["time_saved_minutes"] + 3.8, 1)

    triggered_restock_card = None
    card_type = card.get("card_type", "CUSTOMER_MESSAGE")
    intent = analysis.get("intent", "INQUIRY")
    sku_item = _find_sku(analysis.get("matched_sku"))
    qty = int(analysis.get("quantity") or 0)

    # Case A: Supplier Restock Card approved -> add restocked batch notification (Track 01)
    if card_type == "SUPPLIER_RESTOCK":
        if sku_item:
            sku_item["stock"] += qty
            service.persist_catalog_item(sku_item)
        _append_audit(
            action_id=action_id,
            decision="APPROVED_RESTOCK",
            summary=f"Approved Supplier PO: +{qty} units of {sku_item['name'] if sku_item else 'SKU'} to {card['customer_name']}.",
            edited=was_edited,
        )

    # Case B: Retention Nudge approved -> send WhatsApp reminder + track recovered retention revenue (Track 02 & 03)
    elif card_type == "RETENTION_NUDGE":
        if card.get("customer_id"):
            out_msg = {
                "id": f"reply-{uuid.uuid4().hex[:8]}",
                "sender": "merchant",
                "text": final_reply,
                "timestamp": now_iso,
                "action_id": action_id,
                "is_voice": False,
            }
            service.state["chats"].setdefault(card["customer_id"], []).append(out_msg)
            service.persist_chat_message(card["customer_id"], out_msg)

        rev = int(analysis.get("base_value_pkr") or 0)
        metrics["retention_revenue_pkr"] += rev
        _append_audit(
            action_id=action_id,
            decision="EDITED_AND_APPROVED" if was_edited else "APPROVED",
            summary=f"Sent 30-day replenishment nudge to {card['customer_name']} (Projected Rs. {rev:,}).",
            edited=was_edited,
        )

    # Case C: Regular Customer Order / Inquiry / Complaint
    else:
        if card.get("customer_id"):
            out_msg = {
                "id": f"reply-{uuid.uuid4().hex[:8]}",
                "sender": "merchant",
                "text": final_reply,
                "timestamp": now_iso,
                "action_id": action_id,
                "is_voice": False,
            }
            service.state["chats"].setdefault(card["customer_id"], []).append(out_msg)
            service.persist_chat_message(card["customer_id"], out_msg)

        # Safe stock deduction: ONLY for ORDER / REORDER with valid matched SKU and qty > 0
        if intent in ("ORDER", "REORDER") and sku_item and qty > 0:
            if sku_item["stock"] < qty:
                raise HTTPException(
                    status_code=400,
                    detail=f"Insufficient stock for {sku_item['name']} (only {sku_item['stock']} left).",
                )
            sku_item["stock"] -= qty
            service.persist_catalog_item(sku_item)

            metrics["orders_processed"] += 1
            upsell_lift = int(analysis.get("upsell_lift_pkr") or 0) if (payload.include_upsell and analysis.get("upsell_applied")) else 0
            metrics["aov_lift_pkr"] += upsell_lift

            base_val = int(analysis.get("base_value_pkr") or (sku_item["price_pkr"] * qty))
            total_cod = base_val + upsell_lift
            shipping_fee = 0 if total_cod >= service.state["guardrails"]["free_shipping_threshold_pkr"] else service.state["guardrails"]["standard_shipping_pkr"]

            dispatch_order = {
                "dispatch_id": f"DSP-{uuid.uuid4().hex[:6].upper()}",
                "action_id": action_id,
                "customer_name": card["customer_name"],
                "customer_phone": card["customer_phone"],
                "city": analysis.get("detected_city") or "Islamabad",
                "sku": sku_item["sku"],
                "product_name": sku_item["name"],
                "quantity": qty,
                "upsell_added": bool(upsell_lift > 0),
                "cod_amount_pkr": total_cod + shipping_fee,
                "shipping_pkr": shipping_fee,
                "risk_flag": analysis.get("cod_risk_flag", "LOW"),
                "created_at": now_iso,
            }
            service.state["dispatch_orders"].insert(0, dispatch_order)
            service.persist_dispatch(dispatch_order)

            # Check Low-Stock Threshold -> Auto-generate HITL Supplier Restock Card (Track 01)
            low_threshold = int(service.state["guardrails"].get("low_stock_threshold", 6))
            already_pending_restock = any(
                a["card_type"] == "SUPPLIER_RESTOCK"
                and a["status"] == "PENDING_APPROVAL"
                and a["analysis"].get("matched_sku") == sku_item["sku"]
                for a in service.state["actions"]
            )
            if sku_item["stock"] <= low_threshold and not already_pending_restock:
                triggered_restock_card = service.build_supplier_restock_card(sku_item)
                service.state["actions"].insert(0, triggered_restock_card)
                service.persist_action(triggered_restock_card)

        _append_audit(
            action_id=action_id,
            decision="EDITED_AND_APPROVED" if was_edited else "APPROVED",
            summary=f"Approved {intent} reply to {card['customer_name']}" + (f" (Stock -{qty} {sku_item['sku']})" if (intent in ("ORDER", "REORDER") and sku_item and qty > 0) else ""),
            edited=was_edited,
        )

    service.persist_action(card)
    service.persist_metrics()

    return {
        "action": card,
        "triggered_restock_card": triggered_restock_card,
        "state": _serialize_state(),
    }


@app.post("/api/actions/{action_id}/reject")
def reject_action(action_id: str, payload: RejectActionRequest):
    card = _find_action(action_id)
    if card["status"] != "PENDING_APPROVAL":
        raise HTTPException(status_code=400, detail=f"Action card is already {card['status']}.")

    now_iso = datetime.now(timezone.utc).isoformat()
    card["status"] = "HELD"
    card["held_at"] = now_iso
    card["hold_reason"] = payload.reason

    metrics = service.state["metrics"]
    metrics["cards_held"] += 1
    # Holding a HIGH COD risk order saves estimated Rs. 450 two-way RTO courier loss
    if card["analysis"].get("cod_risk_flag") == "HIGH":
        metrics["rto_fees_saved_pkr"] += 450

    service.persist_action(card)
    service.persist_metrics()

    _append_audit(
        action_id=action_id,
        decision="HELD",
        summary=f"Held {card['card_type']} for {card['customer_name']} — zero message sent, zero stock deducted.",
        edited=False,
    )

    return {"action": card, "state": _serialize_state()}


@app.post("/api/demo/time-travel")
def simulate_time_travel():
    """Advance store clock by +30 days and draft replenishment nudges for overdue buyers."""
    service.state["metrics"]["simulated_day_offset"] += 30
    day_offset = service.state["metrics"]["simulated_day_offset"]
    catalog_by_sku = {s["sku"]: s for s in service.state["catalog"]}

    created_cards = []
    now_iso = datetime.now(timezone.utc).isoformat()

    for cust in service.state["customers"]:
        last_sku = cust.get("last_purchased_sku")
        last_days = cust.get("days_since_last_order")
        if not last_sku or last_days is None:
            continue
        if cust.get("risk_profile") == "HIGH":
            continue  # Do not auto-nudge high RTO risk customers

        sku_item = catalog_by_sku.get(last_sku)
        if not sku_item:
            continue

        elapsed = int(last_days) + day_offset
        if elapsed < int(sku_item["replenishment_days"]):
            continue

        # Avoid duplicate pending retention nudge for the same customer
        already_queued = any(
            a["card_type"] == "RETENTION_NUDGE"
            and a["status"] == "PENDING_APPROVAL"
            and a["customer_id"] == cust["customer_id"]
            for a in service.state["actions"]
        )
        if already_queued:
            continue

        nudge, ai_source = service.generate_retention_nudge(cust, sku_item, elapsed)
        action_id = f"RET-{uuid.uuid4().hex[:8].upper()}"
        card = {
            "action_id": action_id,
            "sk": f"{now_iso}_{action_id}",
            "card_type": "RETENTION_NUDGE",
            "status": "PENDING_APPROVAL",
            "customer_id": cust["customer_id"],
            "customer_name": cust["name"],
            "customer_phone": cust["phone"],
            "customer_message": f"[+30 DAYS RETENTION TRIGGER] Last ordered {sku_item['name']} {elapsed} days ago (cycle: {sku_item['replenishment_days']}d).",
            "is_voice": False,
            "ai_source": ai_source,
            "created_at": now_iso,
            "analysis": {
                "intent": "REORDER",
                "matched_sku": sku_item["sku"],
                "quantity": 1,
                "detected_city": cust["city"],
                "cod_risk_flag": cust.get("risk_profile", "LOW"),
                "cod_risk_reason": f"{cust['completed_orders']} completed orders, {cust['rto_returns']} returns.",
                "upsell_applied": True,
                "upsell_sku": sku_item["sku"],
                "base_value_pkr": nudge["projected_revenue_pkr"],
                "upsell_lift_pkr": 0,
                "confidence_score": 0.95,
                "owner_summary": nudge["owner_summary"],
                "draft_reply_roman_urdu": nudge["draft_reply_roman_urdu"],
            },
        }
        service.state["actions"].insert(0, card)
        service.persist_action(card)
        created_cards.append(card)

    service.persist_metrics()
    return {
        "simulated_day_offset": day_offset,
        "cards_generated": len(created_cards),
        "state": _serialize_state(),
    }


@app.post("/api/guardrails")
def update_guardrails(payload: GuardrailsUpdateRequest):
    service.state["guardrails"]["max_discount_pct"] = payload.max_discount_pct
    service.state["guardrails"]["cod_risk_threshold"] = payload.cod_risk_threshold
    service.state["guardrails"]["free_shipping_threshold_pkr"] = payload.free_shipping_threshold_pkr
    service.state["guardrails"]["low_stock_threshold"] = payload.low_stock_threshold
    service.persist_guardrails()

    _append_audit(
        action_id="GUARDRAILS",
        decision="UPDATED",
        summary=(
            f"Guardrails updated: Max Discount {payload.max_discount_pct}%, "
            f"COD Risk >= {payload.cod_risk_threshold} RTOs, "
            f"Free Shipping >= Rs. {payload.free_shipping_threshold_pkr:,}, "
            f"Low Stock <= {payload.low_stock_threshold}."
        ),
        edited=True,
    )
    return {"guardrails": service.state["guardrails"], "state": _serialize_state()}


@app.post("/api/demo/reset")
def reset_demo():
    service.reset_demo_state()
    return {"status": "reset_complete", "state": _serialize_state()}
