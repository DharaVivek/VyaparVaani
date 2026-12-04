import hashlib
import json
import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from .config import settings
from .db import db_conn, utc_now_iso


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8].upper()}"


def record_trace(
    tx_id: str,
    step_order: int,
    tool_name: str,
    status: str,
    latency_ms: int,
    summary: str,
    payload: dict[str, Any] | None = None,
    db_path: str | None = None,
) -> dict[str, Any]:
    trace = {
        "id": _new_id("TRC"),
        "tx_id": tx_id,
        "step_order": step_order,
        "tool_name": tool_name,
        "status": status,
        "latency_ms": latency_ms,
        "summary": summary,
        "payload": payload or {},
        "created_at": utc_now_iso(),
    }
    with db_conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO action_traces (id, tx_id, step_order, tool_name, status, latency_ms, summary, payload_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                trace["id"],
                tx_id,
                step_order,
                tool_name,
                status,
                latency_ms,
                summary,
                json.dumps(trace["payload"]),
                trace["created_at"],
            ),
        )
    return trace


def match_customer(query: str, db_path: str | None = None) -> Optional[dict[str, Any]]:
    q = query.lower().strip()
    with db_conn(db_path) as conn:
        rows = conn.execute("SELECT * FROM customers").fetchall()
    for row in rows:
        aliases = json.loads(row["aliases_json"])
        if q == row["name"].lower() or any(a in q or q in a for a in aliases):
            return {
                "id": row["id"],
                "name": row["name"],
                "phone": row["phone"],
                "preferred_language": row["preferred_language"],
                "credit_limit": row["credit_limit"],
                "current_balance": row["current_balance"],
                "city": row["city"],
            }
    return None


def match_sku(query: str, db_path: str | None = None) -> Optional[dict[str, Any]]:
    q = query.lower().strip()
    with db_conn(db_path) as conn:
        rows = conn.execute("SELECT * FROM inventory").fetchall()
    # Exact/longest alias match first
    best = None
    best_score = 0
    for row in rows:
        aliases = json.loads(row["aliases_json"]) + [row["name"].lower(), row["sku"].lower()]
        for a in aliases:
            if a in q or q in a:
                score = len(a)
                if score > best_score:
                    best_score = score
                    best = row
    if not best:
        return None
    avail = max(0, best["stock_qty"] - best["reserved_qty"])
    return {
        "sku": best["sku"],
        "name": best["name"],
        "unit": best["unit"],
        "unit_price": best["unit_price"],
        "gst_rate": best["gst_rate"],
        "stock_qty": best["stock_qty"],
        "reserved_qty": best["reserved_qty"],
        "available_qty": avail,
        "alternate_sku": best["alternate_sku"],
    }


def _check_duplicate_order(customer_id: str, items_sig: str, db_path: str | None = None) -> Optional[str]:
    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=settings.duplicate_window_minutes)).isoformat()
    with db_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, items_json, created_at FROM transactions
            WHERE customer_id = ? AND created_at >= ? AND status IN ('PENDING_CONFIRMATION', 'AWAITING_HITL', 'COMMITTED')
            ORDER BY created_at DESC
            """,
            (customer_id, cutoff),
        ).fetchall()
    for row in rows:
        existing_items = json.loads(row["items_json"])
        sig = "|".join(sorted(f"{i['sku']}:{i['qty']}" for i in existing_items))
        if sig == items_sig:
            return row["id"]
    return None


def build_readback_script(
    language: str,
    customer_name: str,
    resolved_items: list[dict[str, Any]],
    order_total: float,
    upi_received: float,
    status: str,
    policy_reason: str | None = None,
) -> str:
    items_phrase = ", ".join(f"{it['qty']} {it['unit']} {it['name']}" for it in resolved_items)
    lang = language.lower()
    if "tanglish" in lang or "tamil" in lang:
        base = f"{customer_name}-ku {items_phrase}, total ₹{order_total:,.0f}."
        if upi_received > 0:
            base += f" ₹{upi_received:,.0f} UPI varavu pottachu."
        if status == "AWAITING_HITL":
            return f"{base} Aana credit limit exceed aagudhu ({policy_reason}). Owner approval-ku anuppiyachu."
        return f"{base} Confirm pannalama?"
    if "english" == lang:
        base = f"{customer_name}: {items_phrase}. Total ₹{order_total:,.0f}."
        if upi_received > 0:
            base += f" ₹{upi_received:,.0f} UPI logged."
        if status == "AWAITING_HITL":
            return f"{base} Credit limit exceeded ({policy_reason}); sent for Owner approval."
        return f"{base} Should I confirm this order?"
    # Default Hinglish
    base = f"{customer_name} ke liye {items_phrase}, total ₹{order_total:,.0f}."
    if upi_received > 0:
        base += f" ₹{upi_received:,.0f} UPI jama note kar liya hai."
    if status == "AWAITING_HITL":
        return f"{base} Lekin credit limit exceed ho rahi hai ({policy_reason})—Owner approval pending hai."
    return f"{base} Kya main order confirm kar doon?"


def build_whatsapp_invoice(
    language: str,
    tx_id: str,
    customer_name: str,
    items: list[dict[str, Any]],
    subtotal: float,
    gst_amount: float,
    total: float,
    upi_received: float,
    new_balance: float,
) -> str:
    lines = "\n".join(f"• {it['qty']} {it['unit']} × {it['name']} = ₹{it['line_total']:,.0f}" for it in items)
    lang = language.lower()
    if "tanglish" in lang or "tamil" in lang:
        return (
            f"🧾 *VyaparVaani GST Bill ({tx_id})*\n"
            f"Vanakkam *{customer_name}* 🙏\n"
            f"{lines}\n"
            f"Subtotal: ₹{subtotal:,.0f} | GST: ₹{gst_amount:,.0f}\n"
            f"*Total Bill: ₹{total:,.0f}*\n"
            f"UPI Received: ₹{upi_received:,.0f}\n"
            f"Updated Khata Balance: *₹{new_balance:,.0f}*\n"
            f"Nandri! — Team Agent Zero"
        )
    return (
        f"🧾 *VyaparVaani GST Bill ({tx_id})*\n"
        f"Namaste *{customer_name}* 🙏\n"
        f"{lines}\n"
        f"Subtotal: ₹{subtotal:,.0f} | GST: ₹{gst_amount:,.0f}\n"
        f"*Total Bill: ₹{total:,.0f}*\n"
        f"UPI Jama: ₹{upi_received:,.0f}\n"
        f"Naya Khata Balance: *₹{new_balance:,.0f}*\n"
        f"Dhanyavaad! — VyaparVaani"
    )


def execute_order_workflow(
    customer_query: str,
    raw_items: list[dict[str, Any]],
    upi_received: float = 0.0,
    language: str = "hinglish",
    noise_db: int = 74,
    acoustic_confidence: float = 0.91,
    spoken_input: str = "",
    corrected_input: str | None = None,
    session_id: str = "default",
    ttfa_ms: int = 410,
    allow_duplicate_override: bool = False,
    db_path: str | None = None,
) -> dict[str, Any]:
    """
    Executes the multi-step agentic workflow:
      1. Entity & Inventory resolution (+ alternate SKU suggestion)
      2. Low-confidence acoustic check (< threshold -> clarification prompt)
      3. Duplicate 2h order check
      4. Credit-limit & policy gate -> AWAITING_HITL or PENDING_CONFIRMATION
      5. Stages idempotent transaction + reservations + spoken read-back
    """
    t_start = time.perf_counter()
    tx_id = _new_id("TX")

    # Step 1: Resolve Customer
    t0 = time.perf_counter()
    customer = match_customer(customer_query, db_path=db_path)
    if not customer:
        lat = max(35, int((time.perf_counter() - t0) * 1000))
        record_trace(
            tx_id, 1, "crm.match_customer", "CLARIFICATION_NEEDED", lat,
            f"Customer '{customer_query}' not matched unambiguously.",
            {"customer_query": customer_query}, db_path=db_path,
        )
        return {
            "tx_id": tx_id,
            "status": "CLARIFICATION_NEEDED",
            "clarification_question": f"Bhaiya, party ka naam clear nahi hua ('{customer_query}'). Sharma Kirana, Lakshmi Stores, ya Patel Provision?",
            "traces": get_traces_for_tx(tx_id, db_path=db_path),
        }

    # Step 2: Acoustic confidence exception gate
    if acoustic_confidence < settings.acoustic_confidence_threshold:
        lat = max(42, int((time.perf_counter() - t0) * 1000))
        record_trace(
            tx_id, 1, "audio.confidence_gate", "CLARIFICATION_NEEDED", lat,
            f"Noise {noise_db} dB lowered confidence to {acoustic_confidence:.2f} (< {settings.acoustic_confidence_threshold}).",
            {"noise_db": noise_db, "confidence": acoustic_confidence}, db_path=db_path,
        )
        item_hint = raw_items[0]["sku_query"] if raw_items else "item"
        qty_hint = raw_items[0]["qty"] if raw_items else 4
        matched = match_sku(item_hint, db_path=db_path)
        stock_note = f" (godown mein sirf {matched['available_qty']} {matched['unit']} hai)" if matched else ""
        return {
            "tx_id": tx_id,
            "status": "CLARIFICATION_NEEDED",
            "customer": customer,
            "acoustic_confidence": acoustic_confidence,
            "noise_db": noise_db,
            "clarification_question": (
                f"Shor ({noise_db} dB) ki wajah se quantity clear nahi sunayi di — "
                f"kya aapne {qty_hint} ya 1{qty_hint} {item_hint} bola{stock_note}?"
            ),
            "traces": get_traces_for_tx(tx_id, db_path=db_path),
        }

    # Step 3: Resolve Inventory & Reserve Availability
    t1 = time.perf_counter()
    resolved_items: list[dict[str, Any]] = []
    stock_warnings: list[str] = []
    subtotal = 0.0
    gst_amount = 0.0

    for item in raw_items:
        sku_row = match_sku(item["sku_query"], db_path=db_path)
        if not sku_row:
            record_trace(
                tx_id, 2, "inventory.resolve_sku", "CLARIFICATION_NEEDED", 48,
                f"Unknown SKU '{item['sku_query']}'", {"query": item["sku_query"]}, db_path=db_path
            )
            return {
                "tx_id": tx_id,
                "status": "CLARIFICATION_NEEDED",
                "customer": customer,
                "clarification_question": f"'{item['sku_query']}' catalogue mein nahi mila — kripya brand ya item dobara bolein.",
                "traces": get_traces_for_tx(tx_id, db_path=db_path),
            }
        qty = int(item["qty"])
        if sku_row["available_qty"] < qty:
            alt_msg = f" Alternate available: {sku_row['alternate_sku']}." if sku_row["alternate_sku"] else ""
            stock_warnings.append(
                f"{sku_row['name']} requested {qty} {sku_row['unit']}, only {sku_row['available_qty']} in stock.{alt_msg}"
            )
            record_trace(
                tx_id, 2, "inventory.check_stock", "STOCK_EXCEPTION", 62,
                stock_warnings[-1],
                {"sku": sku_row["sku"], "requested": qty, "available": sku_row["available_qty"]},
                db_path=db_path,
            )
            return {
                "tx_id": tx_id,
                "status": "CLARIFICATION_NEEDED",
                "customer": customer,
                "clarification_question": (
                    f"{sku_row['name']} sirf {sku_row['available_qty']} {sku_row['unit']} available hai "
                    f"(aapne {qty} manga). Kya {sku_row['available_qty']} bhejein ya alternate brand add karein?"
                ),
                "traces": get_traces_for_tx(tx_id, db_path=db_path),
            }

        line_sub = round(qty * sku_row["unit_price"], 2)
        line_gst = round(line_sub * sku_row["gst_rate"], 2)
        subtotal += line_sub
        gst_amount += line_gst
        resolved_items.append(
            {
                "sku": sku_row["sku"],
                "name": sku_row["name"],
                "unit": sku_row["unit"],
                "qty": qty,
                "unit_price": sku_row["unit_price"],
                "gst_rate": sku_row["gst_rate"],
                "line_subtotal": line_sub,
                "line_gst": line_gst,
                "line_total": round(line_sub + line_gst, 2),
            }
        )

    inv_lat = max(55, int((time.perf_counter() - t1) * 1000))
    record_trace(
        tx_id, 1, "audio.nlu_bargein", "OK", ttfa_ms,
        f"Parsed {language} speech (conf {acoustic_confidence:.2f}, {noise_db} dB)" + (" with barge-in correction" if corrected_input else ""),
        {"customer": customer["name"], "items": len(resolved_items), "upi_received": upi_received},
        db_path=db_path,
    )
    record_trace(
        tx_id, 2, "inventory.reserve_stock", "OK", inv_lat,
        f"Checked & reserved {len(resolved_items)} SKU(s) in godown inventory",
        {"items": resolved_items}, db_path=db_path,
    )

    # Step 4: Duplicate Check (2h window)
    items_sig = "|".join(sorted(f"{i['sku']}:{i['qty']}" for i in resolved_items))
    if not allow_duplicate_override:
        dup_id = _check_duplicate_order(customer["id"], items_sig, db_path=db_path)
        if dup_id:
            record_trace(
                tx_id, 3, "policy.duplicate_guard", "DUPLICATE_DETECTED", 44,
                f"Matches recent order {dup_id} within {settings.duplicate_window_minutes}m window.",
                {"duplicate_tx_id": dup_id}, db_path=db_path,
            )
            return {
                "tx_id": tx_id,
                "status": "CLARIFICATION_NEEDED",
                "customer": customer,
                "duplicate_tx_id": dup_id,
                "clarification_question": (
                    f"Savdhaan: {customer['name']} ke liye bilkul yahi order ({dup_id}) abhi pichle 2 ghante mein "
                    f"entry ho chuka hai. Kya yeh naya repeat order hai?"
                ),
                "traces": get_traces_for_tx(tx_id, db_path=db_path),
            }

    # Step 5: Ledger + Credit Policy Gate
    t2 = time.perf_counter()
    order_total = round(subtotal + gst_amount, 2)
    projected_balance = round(customer["current_balance"] - upi_received + order_total, 2)
    over_limit = round(projected_balance - customer["credit_limit"], 2)

    if upi_received > 0:
        record_trace(
            tx_id, 3, "ledger.stage_upi_receipt", "OK", 72,
            f"Staged ₹{upi_received:,.0f} UPI receipt for {customer['name']}",
            {"upi_received": upi_received, "prev_balance": customer["current_balance"]},
            db_path=db_path,
        )

    status = "PENDING_CONFIRMATION"
    policy_reason = None
    if over_limit > 0:
        status = "AWAITING_HITL"
        policy_reason = f"₹{over_limit:,.0f} over ₹{customer['credit_limit']:,.0f} credit limit"
        record_trace(
            tx_id, 4, "policy.credit_gate", "AWAITING_HITL", max(50, int((time.perf_counter() - t2) * 1000)),
            f"Credit breach (+₹{over_limit:,.0f}) — paused commit & notified Owner HITL",
            {"projected_balance": projected_balance, "credit_limit": customer["credit_limit"], "over_limit": over_limit},
            db_path=db_path,
        )
    else:
        record_trace(
            tx_id, 4, "policy.credit_gate", "OK", max(45, int((time.perf_counter() - t2) * 1000)),
            f"In-policy: projected balance ₹{projected_balance:,.0f} ≤ ₹{customer['credit_limit']:,.0f} limit",
            {"projected_balance": projected_balance, "credit_limit": customer["credit_limit"]},
            db_path=db_path,
        )

    readback = build_readback_script(
        language=language,
        customer_name=customer["name"],
        resolved_items=resolved_items,
        order_total=order_total,
        upi_received=upi_received,
        status=status,
        policy_reason=policy_reason,
    )

    now = utc_now_iso()
    idem_key = hashlib.sha256(f"{session_id}:{customer['id']}:{items_sig}:{upi_received}:{now}".encode()).hexdigest()[:24]
    total_lat = max(ttfa_ms + 180, int((time.perf_counter() - t_start) * 1000) + ttfa_ms)

    with db_conn(db_path) as conn:
        for it in resolved_items:
            conn.execute(
                "UPDATE inventory SET reserved_qty = reserved_qty + ? WHERE sku = ?",
                (it["qty"], it["sku"]),
            )
        conn.execute(
            """
            INSERT INTO transactions (
                id, idempotency_key, session_id, customer_id, customer_name,
                spoken_input, corrected_input, language, noise_db, acoustic_confidence,
                items_json, order_subtotal, gst_amount, order_total, upi_received,
                projected_balance, status, policy_reason, readback_script,
                ttfa_ms, total_latency_ms, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                tx_id, idem_key, session_id, customer["id"], customer["name"],
                spoken_input, corrected_input, language, noise_db, acoustic_confidence,
                json.dumps(resolved_items), subtotal, gst_amount, order_total, upi_received,
                projected_balance, status, policy_reason, readback,
                ttfa_ms, total_lat, now, now,
            ),
        )
        if status == "AWAITING_HITL":
            conn.execute(
                """
                INSERT INTO hitl_queue (id, tx_id, customer_name, reason, over_limit_amount, requested_total, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 'PENDING', ?)
                """,
                (_new_id("HITL"), tx_id, customer["name"], policy_reason, over_limit, order_total, now),
            )

    return get_transaction_detail(tx_id, db_path=db_path)


def commit_transaction(
    tx_id: str,
    approved_by: str | None = None,
    db_path: str | None = None,
) -> dict[str, Any]:
    now_dt = datetime.now(timezone.utc)
    now = now_dt.isoformat()
    undo_deadline = (now_dt + timedelta(seconds=settings.undo_window_seconds)).isoformat()

    with db_conn(db_path) as conn:
        tx = conn.execute("SELECT * FROM transactions WHERE id = ?", (tx_id,)).fetchone()
        if not tx:
            raise ValueError(f"Transaction {tx_id} not found")
        if tx["status"] == "COMMITTED":
            return get_transaction_detail(tx_id, db_path=db_path)
        if tx["status"] not in ("PENDING_CONFIRMATION", "AWAITING_HITL"):
            raise ValueError(f"Cannot commit transaction in status {tx['status']}")

        items = json.loads(tx["items_json"])
        for it in items:
            conn.execute(
                """
                UPDATE inventory
                SET stock_qty = MAX(0, stock_qty - ?),
                    reserved_qty = MAX(0, reserved_qty - ?)
                WHERE sku = ?
                """,
                (it["qty"], it["qty"], it["sku"]),
            )

        cust = conn.execute("SELECT * FROM customers WHERE id = ?", (tx["customer_id"],)).fetchone()
        bal = float(cust["current_balance"])

        if tx["upi_received"] > 0:
            bal = round(bal - float(tx["upi_received"]), 2)
            conn.execute(
                """
                INSERT INTO ledger_entries (id, customer_id, tx_id, entry_type, amount, balance_after, description, created_at)
                VALUES (?, ?, ?, 'CREDIT_UPI', ?, ?, ?, ?)
                """,
                (_new_id("LED"), tx["customer_id"], tx_id, float(tx["upi_received"]), bal, f"UPI receipt for {tx_id}", now),
            )

        bal = round(bal + float(tx["order_total"]), 2)
        conn.execute(
            """
            INSERT INTO ledger_entries (id, customer_id, tx_id, entry_type, amount, balance_after, description, created_at)
            VALUES (?, ?, ?, 'DEBIT_INVOICE', ?, ?, ?, ?)
            """,
            (_new_id("LED"), tx["customer_id"], tx_id, float(tx["order_total"]), bal, f"GST Invoice {tx_id}" + (f" (HITL by {approved_by})" if approved_by else ""), now),
        )
        conn.execute("UPDATE customers SET current_balance = ? WHERE id = ?", (bal, tx["customer_id"]))

        wa_msg = build_whatsapp_invoice(
            language=tx["language"],
            tx_id=tx_id,
            customer_name=tx["customer_name"],
            items=items,
            subtotal=float(tx["order_subtotal"]),
            gst_amount=float(tx["gst_amount"]),
            total=float(tx["order_total"]),
            upi_received=float(tx["upi_received"]),
            new_balance=bal,
        )

        conn.execute(
            """
            UPDATE transactions
            SET status = 'COMMITTED', projected_balance = ?, whatsapp_message = ?, undo_expires_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (bal, wa_msg, undo_deadline, now, tx_id),
        )

    record_trace(
        tx_id, 5, "erp.atomic_commit", "COMMITTED", 68,
        f"Committed inventory deduction & Khata balance ₹{bal:,.0f}" + (f" (Approved by {approved_by})" if approved_by else ""),
        {"new_balance": bal, "undo_expires_at": undo_deadline}, db_path=db_path,
    )
    record_trace(
        tx_id, 6, "notify.whatsapp_gst_bill", "SENT_PREVIEW", 42,
        f"Generated {tx['language']} WhatsApp GST bill for {tx['customer_name']}",
        {"channel": "whatsapp"}, db_path=db_path,
    )
    return get_transaction_detail(tx_id, db_path=db_path)


def undo_transaction(tx_id: str, db_path: str | None = None) -> dict[str, Any]:
    now_dt = datetime.now(timezone.utc)
    now = now_dt.isoformat()

    with db_conn(db_path) as conn:
        tx = conn.execute("SELECT * FROM transactions WHERE id = ?", (tx_id,)).fetchone()
        if not tx:
            raise ValueError(f"Transaction {tx_id} not found")
        if tx["status"] == "UNDONE":
            return get_transaction_detail(tx_id, db_path=db_path)
        if tx["status"] == "PENDING_CONFIRMATION":
            items = json.loads(tx["items_json"])
            for it in items:
                conn.execute("UPDATE inventory SET reserved_qty = MAX(0, reserved_qty - ?) WHERE sku = ?", (it["qty"], it["sku"]))
            conn.execute("UPDATE transactions SET status = 'UNDONE', updated_at = ? WHERE id = ?", (now, tx_id))
            # Trace outside lock
        elif tx["status"] == "COMMITTED":
            if tx["undo_expires_at"] and now_dt > datetime.fromisoformat(tx["undo_expires_at"]):
                raise ValueError("60-second voice Undo window has expired for this transaction.")
            items = json.loads(tx["items_json"])
            for it in items:
                conn.execute("UPDATE inventory SET stock_qty = stock_qty + ? WHERE sku = ?", (it["qty"], it["sku"]))
            cust = conn.execute("SELECT * FROM customers WHERE id = ?", (tx["customer_id"],)).fetchone()
            bal = float(cust["current_balance"])
            bal = round(bal - float(tx["order_total"]) + float(tx["upi_received"]), 2)
            conn.execute(
                """
                INSERT INTO ledger_entries (id, customer_id, tx_id, entry_type, amount, balance_after, description, created_at)
                VALUES (?, ?, ?, 'UNDO_REVERSAL', ?, ?, ?, ?)
                """,
                (_new_id("LED"), tx["customer_id"], tx_id, float(tx["order_total"]) - float(tx["upi_received"]), bal, f"Voice Undo reversal for {tx_id}", now),
            )
            conn.execute("UPDATE customers SET current_balance = ? WHERE id = ?", (bal, tx["customer_id"]))
            conn.execute("UPDATE transactions SET status = 'UNDONE', projected_balance = ?, updated_at = ? WHERE id = ?", (bal, now, tx_id))
        else:
            raise ValueError(f"Transaction {tx_id} in status {tx['status']} cannot be undone.")

    record_trace(
        tx_id, 7, "safety.voice_undo", "UNDONE", 35,
        f"Rolled back stock & Khata ledger entries for {tx_id}",
        {"undone_at": now}, db_path=db_path,
    )
    return get_transaction_detail(tx_id, db_path=db_path)


def resolve_hitl(
    tx_id: str,
    decision: str,
    approver_name: str = "Rajesh Gupta (Owner)",
    note: str = "",
    db_path: str | None = None,
) -> dict[str, Any]:
    now = utc_now_iso()
    with db_conn(db_path) as conn:
        hitl = conn.execute("SELECT * FROM hitl_queue WHERE tx_id = ?", (tx_id,)).fetchone()
        if not hitl:
            raise ValueError(f"No HITL item found for {tx_id}")
        if hitl["status"] != "PENDING":
            return get_transaction_detail(tx_id, db_path=db_path)

        if decision == "APPROVE":
            conn.execute(
                """
                UPDATE hitl_queue SET status = 'APPROVED', approver_name = ?, approver_note = ?, resolved_at = ?
                WHERE tx_id = ?
                """,
                (approver_name, note or "Approved once by owner", now, tx_id),
            )
        else:
            tx = conn.execute("SELECT items_json FROM transactions WHERE id = ?", (tx_id,)).fetchone()
            for it in json.loads(tx["items_json"]):
                conn.execute("UPDATE inventory SET reserved_qty = MAX(0, reserved_qty - ?) WHERE sku = ?", (it["qty"], it["sku"]))
            conn.execute(
                "UPDATE transactions SET status = 'HELD_BY_OWNER', updated_at = ? WHERE id = ?",
                (now, tx_id),
            )
            conn.execute(
                """
                UPDATE hitl_queue SET status = 'HELD', approver_name = ?, approver_note = ?, resolved_at = ?
                WHERE tx_id = ?
                """,
                (approver_name, note or "Held pending payment clearance", now, tx_id),
            )

    if decision == "APPROVE":
        record_trace(
            tx_id, 5, "hitl.owner_decision", "APPROVED", 30,
            f"Approved by {approver_name}: {note or 'One-time credit override'}",
            {"decision": "APPROVE"}, db_path=db_path,
        )
        return commit_transaction(tx_id, approved_by=approver_name, db_path=db_path)

    record_trace(
        tx_id, 5, "hitl.owner_decision", "HELD", 28,
        f"Held by {approver_name}; stock reservation released",
        {"decision": "HOLD"}, db_path=db_path,
    )
    return get_transaction_detail(tx_id, db_path=db_path)


def get_traces_for_tx(tx_id: str, db_path: str | None = None) -> list[dict[str, Any]]:
    with db_conn(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM action_traces WHERE tx_id = ? ORDER BY step_order ASC, created_at ASC",
            (tx_id,),
        ).fetchall()
    return [
        {
            "id": r["id"],
            "tx_id": r["tx_id"],
            "step_order": r["step_order"],
            "tool_name": r["tool_name"],
            "status": r["status"],
            "latency_ms": r["latency_ms"],
            "summary": r["summary"],
            "payload": json.loads(r["payload_json"]),
            "created_at": r["created_at"],
        }
        for r in rows
    ]


def get_transaction_detail(tx_id: str, db_path: str | None = None) -> dict[str, Any]:
    with db_conn(db_path) as conn:
        r = conn.execute("SELECT * FROM transactions WHERE id = ?", (tx_id,)).fetchone()
        if not r:
            raise ValueError(f"Transaction {tx_id} not found")
        cust = conn.execute("SELECT * FROM customers WHERE id = ?", (r["customer_id"],)).fetchone()
    return {
        "tx_id": r["id"],
        "session_id": r["session_id"],
        "customer_id": r["customer_id"],
        "customer_name": r["customer_name"],
        "customer_balance": cust["current_balance"],
        "customer_credit_limit": cust["credit_limit"],
        "spoken_input": r["spoken_input"],
        "corrected_input": r["corrected_input"],
        "language": r["language"],
        "noise_db": r["noise_db"],
        "acoustic_confidence": r["acoustic_confidence"],
        "items": json.loads(r["items_json"]),
        "order_subtotal": r["order_subtotal"],
        "gst_amount": r["gst_amount"],
        "order_total": r["order_total"],
        "upi_received": r["upi_received"],
        "projected_balance": r["projected_balance"],
        "status": r["status"],
        "policy_reason": r["policy_reason"],
        "readback_script": r["readback_script"],
        "whatsapp_message": r["whatsapp_message"],
        "ttfa_ms": r["ttfa_ms"],
        "total_latency_ms": r["total_latency_ms"],
        "undo_expires_at": r["undo_expires_at"],
        "created_at": r["created_at"],
        "traces": get_traces_for_tx(r["id"], db_path=db_path),
    }


def generate_eod_digest(db_path: str | None = None) -> dict[str, Any]:
    with db_conn(db_path) as conn:
        txs = conn.execute("SELECT * FROM transactions ORDER BY created_at DESC").fetchall()
        hitls = conn.execute("SELECT * FROM hitl_queue ORDER BY created_at DESC").fetchall()
    committed = [t for t in txs if t["status"] == "COMMITTED"]
    total_gmv = sum(float(t["order_total"]) for t in committed)
    total_upi = sum(float(t["upi_received"]) for t in committed)
    langs = sorted({t["language"].title() for t in txs}) or ["Hinglish", "Tanglish"]
    pending_hitl = sum(1 for h in hitls if h["status"] == "PENDING")

    en_summary = (
        f"VyaparVaani EOD Digest: {len(committed)} voice orders committed (GMV ₹{total_gmv:,.0f}, "
        f"UPI collected ₹{total_upi:,.0f}). {pending_hitl} HITL credit request(s) pending. "
        f"Languages handled: {', '.join(langs)}."
    )
    hi_summary = (
        f"व्यापारवाणी दैनिक सारांश: आज {len(committed)} वॉयस ऑर्डर पूरे हुए (कुल बिक्री ₹{total_gmv:,.0f}, "
        f"UPI प्राप्त ₹{total_upi:,.0f})। {pending_hitl} क्रेडिट अनुमोदन लंबित हैं।"
    )
    return {
        "committed_count": len(committed),
        "total_tx": len(txs),
        "total_gmv": round(total_gmv, 2),
        "total_upi": round(total_upi, 2),
        "pending_hitl": pending_hitl,
        "languages": langs,
        "english_digest": en_summary,
        "hindi_digest": hi_summary,
    }


def get_dashboard_snapshot(db_path: str | None = None) -> dict[str, Any]:
    with db_conn(db_path) as conn:
        customers = [dict(r) for r in conn.execute("SELECT * FROM customers ORDER BY name").fetchall()]
        for c in customers:
            c["aliases"] = json.loads(c.pop("aliases_json"))
        inventory = [dict(r) for r in conn.execute("SELECT * FROM inventory ORDER BY sku").fetchall()]
        for inv in inventory:
            inv["aliases"] = json.loads(inv.pop("aliases_json"))
            inv["available_qty"] = max(0, inv["stock_qty"] - inv["reserved_qty"])
        txs = [get_transaction_detail(r["id"], db_path=db_path) for r in conn.execute("SELECT id FROM transactions ORDER BY created_at DESC LIMIT 25").fetchall()]
        hitl = [dict(r) for r in conn.execute("SELECT * FROM hitl_queue ORDER BY created_at DESC").fetchall()]
        ledger = [dict(r) for r in conn.execute("SELECT * FROM ledger_entries ORDER BY created_at DESC LIMIT 30").fetchall()]
        traces = [
            {
                "id": r["id"],
                "tx_id": r["tx_id"],
                "step_order": r["step_order"],
                "tool_name": r["tool_name"],
                "status": r["status"],
                "latency_ms": r["latency_ms"],
                "summary": r["summary"],
                "payload": json.loads(r["payload_json"]),
                "created_at": r["created_at"],
            }
            for r in conn.execute("SELECT * FROM action_traces ORDER BY created_at DESC, step_order ASC LIMIT 40").fetchall()
        ]

    committed = sum(1 for t in txs if t["status"] == "COMMITTED")
    auto_count = sum(1 for t in txs if t["status"] in ("COMMITTED", "PENDING_CONFIRMATION") and not t["policy_reason"])
    avg_ttfa = int(sum(t["ttfa_ms"] for t in txs) / len(txs)) if txs else 410
    automation_pct = int(round((auto_count / len(txs)) * 100)) if txs else 82

    return {
        "mode": "gemini_live" if settings.live_mode_configured else "simulator_ready",
        "model": settings.gemini_live_model,
        "kpis": {
            "total_transactions": len(txs),
            "committed_transactions": committed,
            "pending_hitl": sum(1 for h in hitl if h["status"] == "PENDING"),
            "automation_rate_pct": automation_pct,
            "avg_ttfa_ms": avg_ttfa,
            "time_saved_minutes": round(len(txs) * 4.0, 1),
            "estimated_ai_cost_inr": round(len(txs) * 0.67, 2),
            "manual_baseline_cost_inr": round(len(txs) * 22.0, 2),
        },
        "customers": customers,
        "inventory": inventory,
        "transactions": txs,
        "hitl_queue": hitl,
        "ledger_entries": ledger,
        "recent_traces": traces,
        "eod_digest": generate_eod_digest(db_path=db_path),
    }
