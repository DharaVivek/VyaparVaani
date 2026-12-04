import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator

from .config import settings


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_db_path() -> str:
    path = Path(settings.sqlite_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    return str(path)


@contextmanager
def db_conn(db_path: str | None = None) -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(db_path or get_db_path(), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS customers (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    aliases_json TEXT NOT NULL,
    phone TEXT NOT NULL,
    preferred_language TEXT NOT NULL,
    credit_limit REAL NOT NULL,
    current_balance REAL NOT NULL,
    city TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS inventory (
    sku TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    unit TEXT NOT NULL,
    aliases_json TEXT NOT NULL,
    unit_price REAL NOT NULL,
    gst_rate REAL NOT NULL,
    stock_qty INTEGER NOT NULL,
    reserved_qty INTEGER NOT NULL DEFAULT 0,
    alternate_sku TEXT
);

CREATE TABLE IF NOT EXISTS transactions (
    id TEXT PRIMARY KEY,
    idempotency_key TEXT UNIQUE NOT NULL,
    session_id TEXT NOT NULL,
    customer_id TEXT NOT NULL,
    customer_name TEXT NOT NULL,
    spoken_input TEXT NOT NULL,
    corrected_input TEXT,
    language TEXT NOT NULL,
    noise_db INTEGER NOT NULL,
    acoustic_confidence REAL NOT NULL,
    items_json TEXT NOT NULL,
    order_subtotal REAL NOT NULL,
    gst_amount REAL NOT NULL,
    order_total REAL NOT NULL,
    upi_received REAL NOT NULL DEFAULT 0,
    projected_balance REAL NOT NULL,
    status TEXT NOT NULL,
    policy_reason TEXT,
    readback_script TEXT NOT NULL,
    whatsapp_message TEXT,
    ttfa_ms INTEGER NOT NULL DEFAULT 410,
    total_latency_ms INTEGER NOT NULL DEFAULT 680,
    undo_expires_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (customer_id) REFERENCES customers(id)
);

CREATE TABLE IF NOT EXISTS ledger_entries (
    id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL,
    tx_id TEXT,
    entry_type TEXT NOT NULL,
    amount REAL NOT NULL,
    balance_after REAL NOT NULL,
    description TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (customer_id) REFERENCES customers(id)
);

CREATE TABLE IF NOT EXISTS hitl_queue (
    id TEXT PRIMARY KEY,
    tx_id TEXT UNIQUE NOT NULL,
    customer_name TEXT NOT NULL,
    reason TEXT NOT NULL,
    over_limit_amount REAL NOT NULL,
    requested_total REAL NOT NULL,
    status TEXT NOT NULL,
    approver_name TEXT,
    approver_note TEXT,
    created_at TEXT NOT NULL,
    resolved_at TEXT,
    FOREIGN KEY (tx_id) REFERENCES transactions(id)
);

CREATE TABLE IF NOT EXISTS action_traces (
    id TEXT PRIMARY KEY,
    tx_id TEXT NOT NULL,
    step_order INTEGER NOT NULL,
    tool_name TEXT NOT NULL,
    status TEXT NOT NULL,
    latency_ms INTEGER NOT NULL,
    summary TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def init_and_seed_db(db_path: str | None = None, force_reset: bool = False) -> None:
    with db_conn(db_path) as conn:
        if force_reset:
            for tbl in [
                "action_traces",
                "hitl_queue",
                "ledger_entries",
                "transactions",
                "inventory",
                "customers",
            ]:
                conn.execute(f"DROP TABLE IF EXISTS {tbl};")
        conn.executescript(SCHEMA_SQL)

        existing = conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
        if existing > 0:
            return

        customers = [
            (
                "CUST-SHARMA",
                "Sharma Kirana",
                json.dumps(["sharma kirana", "sharma", "sharma store", "sharma ji"]),
                "+91-9811045210",
                "hinglish",
                50000.0,
                42300.0,
                "Jaipur Mandi",
            ),
            (
                "CUST-LAKSHMI",
                "Lakshmi Stores",
                json.dumps(["lakshmi stores", "lakshmi", "lakshmi store", "lakshmi kadai"]),
                "+91-9840123456",
                "tanglish",
                40000.0,
                12500.0,
                "Chennai Koyambedu",
            ),
            (
                "CUST-PATEL",
                "Patel Provision",
                json.dumps(["patel provision", "patel", "patel mart", "patel bhai"]),
                "+91-9825011223",
                "hinglish",
                75000.0,
                18000.0,
                "Ahmedabad Kalupur",
            ),
            (
                "CUST-ANNAPURNA",
                "Annapurna Mart",
                json.dumps(["annapurna mart", "annapurna", "annapurna kirana"]),
                "+91-9849077889",
                "hinglish",
                30000.0,
                27500.0,
                "Hyderabad Begum Bazar",
            ),
        ]
        conn.executemany(
            """
            INSERT INTO customers (id, name, aliases_json, phone, preferred_language, credit_limit, current_balance, city)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            customers,
        )

        inventory = [
            (
                "SKU-OIL-01",
                "Fortune Mustard Oil 1L",
                "peti",
                json.dumps(["fortune oil", "fortune mustard oil", "oil", "tel", "peela tel", "sarson tel", "kadugu ennai", "ennai"]),
                1850.0,
                0.05,
                42,
                0,
                "SKU-OIL-ALT",
            ),
            (
                "SKU-OIL-ALT",
                "Dhara Kachi Ghani Oil 1L",
                "peti",
                json.dumps(["dhara oil", "dhara"]),
                1790.0,
                0.05,
                30,
                0,
                None,
            ),
            (
                "SKU-ATTA-02",
                "Aashirvaad Atta 10kg",
                "bora",
                json.dumps(["aashirvaad atta", "atta", "flour", "godhumai maavu", "maavu"]),
                680.0,
                0.0,
                65,
                0,
                None,
            ),
            (
                "SKU-RICE-03",
                "India Gate Basmati 25kg",
                "bag",
                json.dumps(["basmati rice", "basmati", "india gate", "chawal", "arisi", "rice"]),
                2400.0,
                0.05,
                18,
                0,
                None,
            ),
            (
                "SKU-SUGAR-04",
                "Madhur Sugar 50kg",
                "bora",
                json.dumps(["madhur sugar", "sugar", "cheeni", "shakkar", "sarkarai"]),
                2150.0,
                0.05,
                4,
                0,
                "SKU-SUGAR-ALT",
            ),
            (
                "SKU-SUGAR-ALT",
                "Parry Refined Sugar 50kg",
                "bora",
                json.dumps(["parry sugar", "refined sugar"]),
                2100.0,
                0.05,
                28,
                0,
                None,
            ),
            (
                "SKU-DAL-05",
                "Tata Sampann Toor Dal 30kg",
                "bag",
                json.dumps(["toor dal", "dal", "arhar dal", "thuvaram paruppu", "paruppu"]),
                3900.0,
                0.0,
                25,
                0,
                None,
            ),
        ]
        conn.executemany(
            """
            INSERT INTO inventory (sku, name, unit, aliases_json, unit_price, gst_rate, stock_qty, reserved_qty, alternate_sku)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            inventory,
        )

        # Seed a baseline historical transaction from 3 hours ago so dashboard looks alive
        past_ts = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat()
        conn.execute(
            """
            INSERT INTO ledger_entries (id, customer_id, tx_id, entry_type, amount, balance_after, description, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "LED-SEED-001",
                "CUST-SHARMA",
                None,
                "OPENING_BALANCE",
                42300.0,
                42300.0,
                "Brought-forward mandi khata balance",
                past_ts,
            ),
        )
        conn.execute(
            """
            INSERT INTO ledger_entries (id, customer_id, tx_id, entry_type, amount, balance_after, description, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "LED-SEED-002",
                "CUST-LAKSHMI",
                None,
                "OPENING_BALANCE",
                12500.0,
                12500.0,
                "Brought-forward Chennai stores khata balance",
                past_ts,
            ),
        )
