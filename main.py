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

import hmac
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

from aws_service import HARD_MAX_DISCOUNT_PCT, VapsiAWSService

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


@app.middleware("http")
async def sync_serverless_state(request: Request, call_next):
    path = request.url.path
    # Performance: skip full DynamoDB scan on Meta webhook (loads lazily only for new text msgs),
    # health checks, and reset.
    skip_scan = (
        path == "/api/whatsapp/webhook"
        or path == "/api/health"
        or path.endswith("/reset")
    )
    if path.startswith("/api/") and not skip_scan:
        service.reload_if_serverless()
    response = await call_next(request)
    if path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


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
    max_discount_pct: int = Field(..., ge=0, le=HARD_MAX_DISCOUNT_PCT)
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
@app.get("/commerce", include_in_schema=False)
@app.get("/teams", include_in_schema=False)
@app.get("/operations", include_in_schema=False)
def serve_frontend():
    if not STATIC_INDEX.exists():
        raise HTTPException(status_code=404, detail="Frontend index.html not found.")
    return FileResponse(STATIC_INDEX)


@app.get("/hero-bg.jpg", include_in_schema=False)
def serve_hero_bg():
    hero_path = BASE_DIR / "static" / "hero-bg.jpg"
    if not hero_path.exists():
        raise HTTPException(status_code=404, detail="Hero image not found.")
    return FileResponse(hero_path, media_type="image/jpeg")


@app.get("/api/health")
def health_check():
    return {
        "status": "ok",
        "aws": service.get_status(),
        "whatsapp": service.get_whatsapp_status(),
    }


@app.get("/api/state")
def get_state():
    return _serialize_state()


def _normalize_digits(phone: str) -> str:
    return re.sub(r"[^\d]", "", str(phone or ""))


def _find_or_build_whatsapp_customer(wa_id: str, profile_name: str | None = None) -> dict:
    """Match an incoming WhatsApp sender against known profiles or build a live WhatsApp buyer profile."""
    clean_wa = _normalize_digits(wa_id)
    tail = clean_wa[-10:] if len(clean_wa) >= 10 else clean_wa
    for c in service.state["customers"]:
        c_digits = _normalize_digits(c.get("phone", ""))
        if tail and c_digits.endswith(tail):
            return c

    display_name = (profile_name or "").strip()[:80] or f"WhatsApp +{clean_wa}"
    return {
        "customer_id": f"WA-{clean_wa}",
        "name": display_name,
        "city": "Pakistan",
        "phone": f"+{clean_wa}",
        "completed_orders": 0,
        "rto_returns": 0,
        "tier": "NEW",
        "risk_profile": "LOW",
        "last_purchased_sku": None,
        "days_since_last_order": None,
        "notes": "Live inbound WhatsApp Cloud API customer.",
        "synthetic_tag": "[LIVE WHATSAPP]",
    }


def _create_customer_action_card(
    customer: dict,
    message_text: str,
    is_voice: bool = False,
    source: str = "simulator",
    wa_id: str | None = None,
    wa_message_id: str | None = None,
) -> dict:
    """Shared ingestion pipeline used by BOTH Simulator and Live WhatsApp Cloud API."""
    now_iso = datetime.now(timezone.utc).isoformat()
    safe_text = str(message_text or "").strip()[:1000]

    # 1. Log incoming customer message
    in_msg = {
        "id": f"msg-{uuid.uuid4().hex[:8]}",
        "sender": "customer",
        "text": safe_text,
        "timestamp": now_iso,
        "is_voice": is_voice,
        "source": source,
    }
    service.state["chats"].setdefault(customer["customer_id"], []).append(in_msg)

    # 2. Analyze via Amazon Bedrock (or resilient local fallback) with strict server-side clamping
    analysis, ai_source = service.analyze_customer_message(
        customer=customer,
        message=safe_text,
        is_voice=is_voice,
    )

    # 3. Create PENDING_APPROVAL Action Card (Strict Rule 3 HITL — NEVER auto-sends!)
    action_id = f"ACT-{uuid.uuid4().hex[:8].upper()}"
    card_type = (
        "HIGH_RISK_ORDER"
        if analysis["cod_risk_flag"] == "HIGH"
        else ("COMPLAINT" if analysis["intent"] == "COMPLAINT" else "CUSTOMER_MESSAGE")
    )

    card = {
        "action_id": action_id,
        "sk": f"{now_iso}_{action_id}",
        "source": source,
        "wa_id": wa_id,
        "wa_message_id": wa_message_id,
        "whatsapp_send_error": None,
        "card_type": card_type,
        "status": "PENDING_APPROVAL",
        "customer_id": customer["customer_id"],
        "customer_name": customer["name"],
        "customer_phone": customer["phone"],
        "customer_message": safe_text,
        "is_voice": is_voice,
        "ai_source": ai_source,
        "created_at": now_iso,
        "analysis": analysis,
    }

    service.state["actions"].insert(0, card)
    service.persist_batch(
        [
            (f"CHAT#{customer['customer_id']}", f"{in_msg['timestamp']}_{in_msg['id']}", in_msg),
            ("ACTION", card["sk"], card),
        ]
    )
    return card


# ------------------------------------------------------------------
# Meta WhatsApp Cloud API Webhook (GET Verification + POST Inbound)
# ------------------------------------------------------------------


@app.get("/api/whatsapp/webhook")
def verify_whatsapp_webhook(
    hub_mode: Optional[str] = Query(default=None, alias="hub.mode"),
    hub_verify_token: Optional[str] = Query(default=None, alias="hub.verify_token"),
    hub_challenge: Optional[str] = Query(default=None, alias="hub.challenge"),
):
    """Meta webhook verification endpoint (Requirement 1)."""
    expected_token = os.getenv("WHATSAPP_VERIFY_TOKEN", "").strip()
    if (
        hub_mode == "subscribe"
        and expected_token
        and hub_verify_token
        and hmac.compare_digest(hub_verify_token.strip(), expected_token)
    ):
        return PlainTextResponse(content=hub_challenge or "", status_code=200)
    return PlainTextResponse(content="Forbidden", status_code=403)


@app.post("/api/whatsapp/webhook")
async def receive_meta_whatsapp_webhook(request: Request):
    """
    Meta WhatsApp Cloud API inbound webhook (Requirement 1).
    - Parses entry[0].changes[0].value.messages[0] (safely handles nested/batch arrays).
    - Ignores status updates and non-text messages.
    - Deduplicates atomically in DynamoDB by WhatsApp message id.
    - Runs the exact same Bedrock + risk + upsell pipeline and saves a PENDING_APPROVAL card
      with source='whatsapp' (NEVER auto-replies).
    - Always returns HTTP 200 quickly; never throws.
    """
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"status": "ignored", "reason": "invalid_json"}, status_code=200)

    try:
        entries = body.get("entry") or []
        if not isinstance(entries, list) or not entries:
            return JSONResponse({"status": "ignored", "reason": "no_entry"}, status_code=200)

        created_ids: list[str] = []
        state_loaded = False

        for entry in entries:
            changes = (entry or {}).get("changes") or []
            for change in changes:
                value = (change or {}).get("value") or {}
                messages = value.get("messages")
                # Ignore delivery/read status updates and non-message webhooks
                if not isinstance(messages, list) or not messages:
                    continue

                contacts = value.get("contacts") or []
                contact_name = None
                if isinstance(contacts, list) and contacts:
                    contact_name = (contacts[0] or {}).get("profile", {}).get("name")

                for msg in messages:
                    if not isinstance(msg, dict):
                        continue
                    # Ignore non-text messages (images, audio, reactions, stickers, etc.)
                    if msg.get("type") != "text":
                        continue

                    text_body = ((msg.get("text") or {}).get("body") or "").strip()
                    wa_id = str(msg.get("from") or "").strip()
                    msg_id = str(msg.get("id") or "").strip()
                    if not text_body or not wa_id or not msg_id:
                        continue

                    # Atomic DynamoDB deduplication BEFORE heavy work so retries exit in ~5ms
                    if not service.claim_whatsapp_message_id(msg_id):
                        continue

                    if not state_loaded:
                        service.reload_if_serverless()
                        state_loaded = True

                    customer = _find_or_build_whatsapp_customer(wa_id=wa_id, profile_name=contact_name)
                    card = _create_customer_action_card(
                        customer=customer,
                        message_text=text_body,
                        is_voice=False,
                        source="whatsapp",
                        wa_id=wa_id,
                        wa_message_id=msg_id,
                    )
                    created_ids.append(card["action_id"])

        return JSONResponse(
            {"status": "ok", "cards_created": len(created_ids), "action_ids": created_ids},
            status_code=200,
        )
    except Exception:
        # Meta requires HTTP 200 to stop aggressive webhook retries; never leak secrets or crash
        return JSONResponse({"status": "handled_with_warning"}, status_code=200)


@app.post("/api/webhook/message")
def receive_whatsapp_message(payload: IncomingMessageRequest):
    customer = _find_customer(payload.customer_id)
    card = _create_customer_action_card(
        customer=customer,
        message_text=payload.message,
        is_voice=payload.is_voice,
        source="simulator",
    )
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

    card_type = card.get("card_type", "CUSTOMER_MESSAGE")
    intent = analysis.get("intent", "INQUIRY")
    sku_item = _find_sku(analysis.get("matched_sku"))
    qty = max(0, int(analysis.get("quantity") or 0))

    # Pre-validate stock BEFORE sending any live WhatsApp reply or mutating state
    will_deduct_stock = card_type not in ("SUPPLIER_RESTOCK", "RETENTION_NUDGE") and intent in ("ORDER", "REORDER") and sku_item is not None and qty > 0
    if will_deduct_stock and sku_item["stock"] < qty:
        raise HTTPException(
            status_code=400,
            detail=f"Insufficient stock for {sku_item['name']} (only {sku_item['stock']} left).",
        )

    original_draft = analysis.get("draft_reply_roman_urdu", "")
    final_reply = (payload.edited_reply or original_draft).strip()
    if not final_reply:
        raise HTTPException(status_code=400, detail="Reply message cannot be empty.")
    was_edited = bool(payload.edited_reply and payload.edited_reply.strip() != original_draft.strip())

    # Requirement 2: If card came from live WhatsApp, send via Meta Graph API FIRST.
    # If sending fails, record error on the card and do NOT mark approved or deduct stock.
    if card.get("source") == "whatsapp":
        recipient = card.get("wa_id") or card.get("customer_phone") or ""
        sent_ok, meta_msg_id, send_err = service.send_whatsapp_text(recipient, final_reply)
        if not sent_ok:
            card["whatsapp_send_error"] = send_err or "Failed to send WhatsApp message."
            service.persist_action(card)
            return JSONResponse(
                status_code=502,
                content={
                    "detail": card["whatsapp_send_error"],
                    "action": card,
                    "state": _serialize_state(),
                },
            )
        card["whatsapp_send_error"] = None
        card["whatsapp_sent_message_id"] = meta_msg_id

    now_iso = datetime.now(timezone.utc).isoformat()
    card["status"] = "APPROVED"
    card["approved_at"] = now_iso
    card["final_reply_sent"] = final_reply
    card["edited_by_human"] = was_edited

    metrics = service.state["metrics"]
    metrics["cards_approved"] += 1
    metrics["time_saved_minutes"] = round(metrics["time_saved_minutes"] + 3.8, 1)

    triggered_restock_card = None
    ddb_writes: list[tuple[str, str, dict]] = []

    # Case A: Supplier Restock Card approved -> add restocked batch (Track 01)
    if card_type == "SUPPLIER_RESTOCK":
        if sku_item:
            sku_item["stock"] += qty
            ddb_writes.append(("CATALOG", sku_item["sku"], sku_item))
        audit_summary = f"Approved Supplier PO: +{qty} units of {sku_item['name'] if sku_item else 'SKU'} to {card['customer_name']}."
        audit_decision = "APPROVED_RESTOCK"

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
            ddb_writes.append((f"CHAT#{card['customer_id']}", f"{out_msg['timestamp']}_{out_msg['id']}", out_msg))

        rev = int(analysis.get("base_value_pkr") or 0)
        metrics["retention_revenue_pkr"] += rev
        audit_summary = f"Sent 30-day replenishment nudge to {card['customer_name']} (Projected Rs. {rev:,})."
        audit_decision = "EDITED_AND_APPROVED" if was_edited else "APPROVED"

    # Case C: Regular Customer Order / Inquiry / Complaint (Simulator OR Live WhatsApp)
    else:
        if card.get("customer_id"):
            out_msg = {
                "id": f"reply-{uuid.uuid4().hex[:8]}",
                "sender": "merchant",
                "text": final_reply,
                "timestamp": now_iso,
                "action_id": action_id,
                "is_voice": False,
                "source": card.get("source", "simulator"),
            }
            service.state["chats"].setdefault(card["customer_id"], []).append(out_msg)
            ddb_writes.append((f"CHAT#{card['customer_id']}", f"{out_msg['timestamp']}_{out_msg['id']}", out_msg))

        if will_deduct_stock and sku_item:
            sku_item["stock"] -= qty
            ddb_writes.append(("CATALOG", sku_item["sku"], sku_item))

            metrics["orders_processed"] += 1
            upsell_lift = int(analysis.get("upsell_lift_pkr") or 0) if (payload.include_upsell and analysis.get("upsell_applied")) else 0
            metrics["aov_lift_pkr"] += upsell_lift

            base_val = int(sku_item["price_pkr"] * qty)
            total_cod = base_val + upsell_lift
            shipping_fee = 0 if total_cod >= service.state["guardrails"]["free_shipping_threshold_pkr"] else service.state["guardrails"]["standard_shipping_pkr"]

            dispatch_order = {
                "dispatch_id": f"DSP-{uuid.uuid4().hex[:6].upper()}",
                "action_id": action_id,
                "source": card.get("source", "simulator"),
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
            ddb_writes.append(("DISPATCH", dispatch_order["dispatch_id"], dispatch_order))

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
                ddb_writes.append(("ACTION", triggered_restock_card["sk"], triggered_restock_card))

        channel_note = " [Live WhatsApp Sent]" if card.get("source") == "whatsapp" else ""
        audit_summary = (
            f"Approved {intent} reply to {card['customer_name']}{channel_note}"
            + (f" (Stock -{qty} {sku_item['sku']})" if (will_deduct_stock and sku_item) else "")
        )
        audit_decision = "EDITED_AND_APPROVED" if was_edited else "APPROVED"

    audit_entry = {
        "audit_id": f"{now_iso}_{uuid.uuid4().hex[:6]}",
        "action_id": action_id,
        "decision": audit_decision,
        "edited_by_human": was_edited,
        "summary": audit_summary,
        "timestamp": now_iso,
    }
    service.state["audit_log"].insert(0, audit_entry)

    ddb_writes.extend(
        [
            ("ACTION", card["sk"], card),
            ("METRICS", "GLOBAL", metrics),
            ("AUDIT", audit_entry["audit_id"], audit_entry),
        ]
    )
    service.persist_batch(ddb_writes)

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


# ------------------------------------------------------------------
# Track 04: People & Teams Endpoints (Hiring, Shifts, Onboarding, Coach, Handover)
# ------------------------------------------------------------------


class ApplicantRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    role: str = Field(..., min_length=2, max_length=120)
    city: str = Field(default="Islamabad", max_length=80)
    message: str = Field(..., min_length=5, max_length=1200)


class ApplicantDecisionRequest(BaseModel):
    decision: str = Field(..., pattern="^(SHORTLISTED|REJECTED)$")
    edited_reply: Optional[str] = None
    human_confirmed: bool = Field(default=False, description="Mandatory True before rejecting a job applicant (Rule 3)")


class AttendanceUpdateRequest(BaseModel):
    staff_id: str
    status: str = Field(..., pattern="^(ON_SHIFT|LATE|OFF_SHIFT|LEAVE_PENDING|ON_LEAVE)$")


class OnboardingToggleRequest(BaseModel):
    staff_id: str
    module_id: str


class CoachQuestionRequest(BaseModel):
    staff_id: str = Field(default="STF-02")
    question: str = Field(..., min_length=2, max_length=600)


class HandoverRequest(BaseModel):
    from_shift: str = Field(default="Morning Shift")
    to_shift: str = Field(default="Evening Shift")


class HandoverApproveRequest(BaseModel):
    title: str
    brief_text: str


@app.post("/api/team/applicant")
def submit_job_applicant(payload: ApplicantRequest):
    """Screen a new Roman Urdu/Urdu WhatsApp job application via Amazon Bedrock (Rule 3: pending human review)."""
    screening, ai_source = service.screen_job_applicant(
        name=payload.name.strip(),
        role=payload.role.strip(),
        city=payload.city.strip(),
        message=payload.message.strip(),
    )
    now_iso = datetime.now(timezone.utc).isoformat()
    applicant_id = f"APP-{uuid.uuid4().hex[:6].upper()}"
    applicant = {
        "applicant_id": applicant_id,
        "name": payload.name.strip(),
        "role": payload.role.strip(),
        "city": payload.city.strip(),
        "phone": f"+92-300-0000{uuid.uuid4().int % 899 + 100}",
        "message": payload.message.strip(),
        "status": "PENDING_REVIEW",
        "ai_source": ai_source,
        "fit_score": screening["fit_score"],
        "recommendation": screening["recommendation"],
        "extracted_experience": screening["extracted_experience"],
        "expected_salary_pkr": screening["expected_salary_pkr"],
        "ai_summary": screening["ai_summary"],
        "draft_reply_roman_urdu": screening["draft_reply_roman_urdu"],
        "created_at": now_iso,
        "synthetic_tag": "[SYNTHETIC DATA]",
    }
    service.state.setdefault("applicants", []).insert(0, applicant)
    service.persist_applicant(applicant)
    return {"applicant": applicant, "state": _serialize_state()}


@app.post("/api/team/applicants/{applicant_id}/decision")
def decide_job_applicant(applicant_id: str, payload: ApplicantDecisionRequest):
    """Rule 3 HITL Hiring Decision: explicit human confirmation required before rejecting any job applicant."""
    applicant = next((a for a in service.state.get("applicants", []) if a["applicant_id"] == applicant_id), None)
    if not applicant:
        raise HTTPException(status_code=404, detail="Applicant not found.")
    if applicant["status"] != "PENDING_REVIEW":
        raise HTTPException(status_code=400, detail=f"Applicant already {applicant['status']}.")
    if payload.decision == "REJECTED" and not payload.human_confirmed:
        raise HTTPException(
            status_code=400,
            detail="Rule 3 Safety Gate: Explicit human confirmation is required before rejecting a job applicant.",
        )

    now_iso = datetime.now(timezone.utc).isoformat()
    orig = applicant.get("draft_reply_roman_urdu", "")
    final_reply = (payload.edited_reply or orig).strip()
    was_edited = bool(payload.edited_reply and payload.edited_reply.strip() != orig.strip())

    applicant["status"] = payload.decision
    applicant["decided_at"] = now_iso
    applicant["final_reply_sent"] = final_reply

    service.state["metrics"]["applicants_reviewed"] = service.state["metrics"].get("applicants_reviewed", 0) + 1
    service.state["metrics"]["time_saved_minutes"] = round(service.state["metrics"]["time_saved_minutes"] + 3.0, 1)
    service.persist_applicant(applicant)
    service.persist_metrics()

    _append_audit(
        action_id=applicant_id,
        decision=f"HIRING_{payload.decision}",
        summary=f"Owner {payload.decision.lower()} applicant {applicant['name']} for {applicant['role']} (Fit {applicant['fit_score']}%).",
        edited=was_edited,
    )
    return {"applicant": applicant, "state": _serialize_state()}


@app.post("/api/team/attendance")
def update_staff_attendance(payload: AttendanceUpdateRequest):
    """Update staff shift attendance or approve pending leave requests (Track 04)."""
    member = next((m for m in service.state.get("staff", []) if m["staff_id"] == payload.staff_id), None)
    if not member:
        raise HTTPException(status_code=404, detail="Staff member not found.")

    prev = member["status"]
    member["status"] = payload.status
    now_time = datetime.now().strftime("%I:%M %p")
    if payload.status == "ON_SHIFT":
        member["check_in_time"] = now_time
        if prev in ("OFF_SHIFT", "LEAVE_PENDING", "ON_LEAVE"):
            member["monthly_shifts_completed"] = int(member.get("monthly_shifts_completed", 0)) + 1
    elif payload.status == "LATE":
        member["check_in_time"] = now_time
        member["late_days"] = int(member.get("late_days", 0)) + 1
    elif payload.status == "ON_LEAVE":
        member["check_in_time"] = None
        member["leave_note"] = "Leave approved by store owner"

    service.persist_staff(member)
    _append_audit(
        action_id=member["staff_id"],
        decision="ATTENDANCE_UPDATED",
        summary=f"Updated {member['name']} ({member['role']}) status: {prev} -> {payload.status}.",
        edited=False,
    )
    return {"staff": member, "state": _serialize_state()}


@app.post("/api/team/onboarding/toggle")
def toggle_staff_onboarding(payload: OnboardingToggleRequest):
    """Toggle onboarding/training module completion for a staff member (Track 04)."""
    member = next((m for m in service.state.get("staff", []) if m["staff_id"] == payload.staff_id), None)
    if not member:
        raise HTTPException(status_code=404, detail="Staff member not found.")
    mods = member.setdefault("completed_modules", [])
    if payload.module_id in mods:
        mods.remove(payload.module_id)
    else:
        mods.append(payload.module_id)
    service.persist_staff(member)
    return {"staff": member, "state": _serialize_state()}


@app.post("/api/team/coach")
def ask_training_coach(payload: CoachQuestionRequest):
    """Roman Urdu/Urdu Store SOP & Training Coach powered by Amazon Bedrock (Track 04)."""
    member = next((m for m in service.state.get("staff", []) if m["staff_id"] == payload.staff_id), None)
    staff_name = member["name"] if member else "Staff Member"
    role = member["role"] if member else "Store Operator"
    ans, ai_source = service.answer_staff_training_question(staff_name, role, payload.question.strip())
    entry = {
        "id": f"COACH-{uuid.uuid4().hex[:6].upper()}",
        "staff_name": staff_name,
        "role": role,
        "question": payload.question.strip(),
        "answer_roman_urdu": ans["answer_roman_urdu"],
        "policy_tag": ans["policy_tag"],
        "ai_source": ai_source,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    service.state.setdefault("coach_history", []).insert(0, entry)
    service.persist_coach(entry)
    return {"coach_entry": entry, "state": _serialize_state()}


@app.post("/api/team/handover")
def generate_team_handover(payload: HandoverRequest):
    """Draft an AI Roman Urdu Shift Handover Brief from live ops & stock (held for Rule 3 approval)."""
    brief, ai_source = service.generate_shift_handover_brief(payload.from_shift, payload.to_shift)
    pending = {
        "title": brief["title"],
        "brief_roman_urdu": brief["brief_roman_urdu"],
        "from_shift": payload.from_shift,
        "to_shift": payload.to_shift,
        "ai_source": ai_source,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    service.state["pending_handover"] = pending
    service.persist_pending_handover(pending)
    return {"pending_handover": pending, "state": _serialize_state()}


@app.post("/api/team/handover/approve")
def approve_team_handover(payload: HandoverApproveRequest):
    """Rule 3 Human Approval: broadcast reviewed shift handover brief to the team notice board."""
    now_iso = datetime.now(timezone.utc).isoformat()
    broadcast = {
        "broadcast_id": f"BRD-{uuid.uuid4().hex[:6].upper()}",
        "title": payload.title.strip(),
        "text": payload.brief_text.strip(),
        "sent_at": now_iso,
        "approved_by": "Store Owner",
    }
    service.state.setdefault("team_broadcasts", []).insert(0, broadcast)
    service.state["pending_handover"] = None
    service.state["metrics"]["handovers_sent"] = service.state["metrics"].get("handovers_sent", 0) + 1
    service.state["metrics"]["time_saved_minutes"] = round(service.state["metrics"]["time_saved_minutes"] + 4.5, 1)
    service.persist_broadcast(broadcast)
    service.persist_pending_handover(None)
    service.persist_metrics()
    _append_audit(
        action_id=broadcast["broadcast_id"],
        decision="TEAM_HANDOVER_SENT",
        summary=f"Approved & broadcast shift handover: {broadcast['title']}.",
        edited=False,
    )
    return {"broadcast": broadcast, "state": _serialize_state()}
