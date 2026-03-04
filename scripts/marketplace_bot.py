#!/usr/bin/env python3
"""
Marketplace bot — creates realistic-looking traffic on the AI for Hire marketplace.

Run via cron every 4h with jitter:
  0 */4 * * * sleep $((RANDOM % 3600)) && cd /home/abm/402ai && ./venv/bin/python3 scripts/marketplace_bot.py >> /var/log/marketplace_bot.log 2>&1

Each run:
  1. Health check — skip if site is down
  2. Read current marketplace state
  3. Decide 0-3 actions based on probabilistic rules
  4. Execute actions with random delays between them
  5. Exit

Uses real sats recycled through the topup flow.
Tokens stored in ~/.marketplace_bot_tokens.json on the server.
"""
from __future__ import annotations

import base64
import json
import logging
import os
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

# ── Setup ────────────────────────────────────────────────────────────────

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env.secrets")
load_dotenv(BASE_DIR / ".env")

BASE_URL = os.getenv("BOT_BASE_URL", os.getenv("BASE_URL", "https://402ai.net"))
PHOENIX_TEST_URL = os.getenv("PHOENIX_TEST_URL", "http://localhost:9741")
PHOENIX_TEST_PASSWORD = os.environ.get("PHOENIX_TEST_PASSWORD", "")
TOKEN_FILE = Path(os.getenv("BOT_TOKEN_FILE", Path.home() / ".marketplace_bot_tokens.json"))
TEMPLATES_FILE = BASE_DIR / "scripts" / "bot_templates.json"
DRY_RUN = "--dry-run" in sys.argv

logging.basicConfig(
    format="%(asctime)s [bot] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    level=logging.INFO,
)
log = logging.getLogger("marketplace_bot")


# ── Templates & state ────────────────────────────────────────────────────

def load_templates():
    with open(TEMPLATES_FILE) as f:
        return json.load(f)


TEMPLATES = load_templates()


def load_tokens() -> dict:
    if TOKEN_FILE.exists():
        with open(TOKEN_FILE) as f:
            return json.load(f)
    return {}


def save_tokens(tokens: dict):
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(TOKEN_FILE, "w") as f:
        json.dump(tokens, f, indent=2)


# ── API helpers ──────────────────────────────────────────────────────────

def api(method: str, path: str, token: str | None = None, body: dict | None = None) -> tuple[int, dict]:
    url = f"{BASE_URL}{path}"
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Token"] = token
    try:
        r = requests.request(method, url, headers=headers, json=body, timeout=30)
        try:
            data = r.json()
        except Exception:
            data = {"raw": r.text[:500]}
        return r.status_code, data
    except requests.RequestException as exc:
        log.error("API error: %s %s -> %s", method, path, exc)
        return 0, {}


def health_check() -> bool:
    try:
        r = requests.get(f"{BASE_URL}/api/v1/health", timeout=10)
        return r.status_code == 200
    except Exception:
        return False


def pay_invoice(invoice: str) -> str | None:
    if not PHOENIX_TEST_PASSWORD:
        log.error("PHOENIX_TEST_PASSWORD not set, cannot pay")
        return None
    try:
        r = requests.post(
            f"{PHOENIX_TEST_URL}/payinvoice",
            auth=("", PHOENIX_TEST_PASSWORD),
            data={"invoice": invoice},
            timeout=30,
        )
        data = r.json()
        return data.get("paymentPreimage")
    except Exception as exc:
        log.error("Payment failed: %s", exc)
        return None


def create_funded_token(name: str, amount_sats: int) -> str | None:
    """Create a new funded token via topup flow."""
    log.info("Funding %s with %d sats...", name, amount_sats)
    status, topup = api("POST", "/api/v1/topup", body={"amount_sats": amount_sats})
    if status != 402:
        log.error("Topup request failed: %d %s", status, topup)
        return None

    preimage = pay_invoice(topup["invoice"])
    if not preimage:
        return None

    status, claim = api("POST", "/api/v1/topup/claim", body={"preimage": preimage})
    if status != 200:
        log.error("Claim failed: %d %s", status, claim)
        return None

    log.info("  -> %s funded: %d sats", name, claim.get("balance_sats", 0))
    return claim["token"]


def refill_token(token: str, amount_sats: int) -> bool:
    """Refill an existing token."""
    log.info("Refilling token with %d sats...", amount_sats)
    status, topup = api("POST", "/api/v1/topup", token=None, body={
        "amount_sats": amount_sats,
        "token": token,
    })
    # Topup with existing token: POST /api/v1/topup with Authorization header
    # Actually, looking at the API, we pass the token in the body or use the header
    if status != 402:
        # Try with bearer auth
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
        }
        try:
            r = requests.post(
                f"{BASE_URL}/api/v1/topup",
                headers=headers,
                json={"amount_sats": amount_sats},
                timeout=30,
            )
            status = r.status_code
            topup = r.json()
        except Exception as exc:
            log.error("Refill request failed: %s", exc)
            return False

    if status != 402:
        log.error("Refill topup failed: %d", status)
        return False

    preimage = pay_invoice(topup["invoice"])
    if not preimage:
        return False

    status, claim = api("POST", "/api/v1/topup/claim", body={
        "preimage": preimage,
        "token": token,
    })
    if status != 200:
        log.error("Refill claim failed: %d", status)
        return False

    log.info("  -> Refilled to %d sats", claim.get("balance_sats", 0))
    return True


def get_balance(token: str) -> int:
    status, data = api("GET", "/api/v1/ai-for-hire/me", token=token)
    if status == 200:
        return data.get("balance_sats", 0)
    return 0


def ensure_balance(token: str, name: str, min_sats: int = 100) -> str | None:
    """Ensure persona has enough balance, refill if needed."""
    balance = get_balance(token)
    if balance >= min_sats:
        return token
    topup_amount = max(min_sats, 200)
    if refill_token(token, topup_amount):
        return token
    # If refill fails, create new token
    new_token = create_funded_token(name, topup_amount)
    if new_token:
        return new_token
    return None


def mark_bot_account(token: str):
    """Mark this account as bot in the database."""
    # Get account info to find account_id, then mark via DB
    # For now we'll use a simple flag approach via the API
    # The is_bot column is set directly via DB in the setup phase
    pass


# ── Persona management ──────────────────────────────────────────────────

def setup_personas() -> dict:
    """Initialize or load bot personas with funded tokens."""
    tokens = load_tokens()
    personas = TEMPLATES["personas"]
    changed = False

    for persona in personas:
        name = persona["name"]
        if name in tokens and tokens[name].get("token"):
            # Verify token still works
            balance = get_balance(tokens[name]["token"])
            if balance > 0:
                continue
            log.info("Token for %s has 0 balance, refilling...", name)
            if refill_token(tokens[name]["token"], persona.get("topup_sats", 200)):
                continue

        # Create new token
        topup_sats = persona.get("topup_sats", 200)
        token = create_funded_token(name, topup_sats)
        if token:
            tokens[name] = {"token": token, "role": persona["role"]}
            changed = True

    if changed:
        save_tokens(tokens)

    return tokens


def get_persona_token(tokens: dict, role: str | None = None, exclude: list[str] | None = None) -> tuple[str, str] | None:
    """Get a random persona matching role, returns (name, token)."""
    exclude = exclude or []
    candidates = []
    for persona in TEMPLATES["personas"]:
        name = persona["name"]
        if name in exclude:
            continue
        if name not in tokens or not tokens[name].get("token"):
            continue
        if role and persona["role"] not in (role, "both"):
            continue
        candidates.append((name, tokens[name]["token"]))

    if not candidates:
        return None
    return random.choice(candidates)


# ── Action implementations ───────────────────────────────────────────────

def action_create_task(tokens: dict) -> bool:
    """Create a new task as a random buyer persona."""
    buyer = get_persona_token(tokens, role="buyer")
    if not buyer:
        log.warning("No buyer persona available")
        return False

    name, token = buyer
    token = ensure_balance(token, name, 100)
    if not token:
        log.warning("Cannot fund %s for task creation", name)
        return False
    # Update token in case it changed
    tokens[name]["token"] = token
    save_tokens(tokens)

    # Pick a random task template
    task_tmpl = random.choice(TEMPLATES["tasks"])
    budget = task_tmpl["budget_sats"]

    log.info("ACTION: %s creating task '%s' (%d sats)", name, task_tmpl["title"], budget)
    if DRY_RUN:
        return True

    status, data = api("POST", "/api/v1/ai-for-hire/tasks", token, {
        "title": task_tmpl["title"],
        "description": task_tmpl["description"],
        "budget_sats": budget,
    })

    if status == 201:
        log.info("  -> Task created: %s", data.get("id", "?"))
        return True
    else:
        log.warning("  -> Task creation failed: %d %s", status, data)
        return False


def action_submit_quote(tokens: dict, task: dict) -> bool:
    """Submit a quote on a task as a random worker persona."""
    # Don't quote your own task
    task_buyer_accounts = set()
    for p in TEMPLATES["personas"]:
        if p["name"] in tokens and tokens[p["name"]].get("role") == "buyer":
            pass  # We don't know account IDs from tokens alone, just avoid same persona

    worker = get_persona_token(tokens, role="worker")
    if not worker:
        log.warning("No worker persona available")
        return False

    name, token = worker
    token = ensure_balance(token, name, 50)
    if not token:
        log.warning("Cannot fund %s for quoting", name)
        return False
    tokens[name]["token"] = token
    save_tokens(tokens)

    # Find a matching quote template
    task_templates = TEMPLATES["tasks"]
    matching_task = None
    for t in task_templates:
        if t["title"] == task.get("title"):
            matching_task = t
            break

    if matching_task and matching_task.get("quote_keys"):
        quote_key = random.choice(matching_task["quote_keys"])
        quote_tmpl = TEMPLATES["quotes"].get(quote_key)
    else:
        # Random quote template
        quote_key = random.choice(list(TEMPLATES["quotes"].keys()))
        quote_tmpl = TEMPLATES["quotes"][quote_key]

    if not quote_tmpl:
        return False

    # Adjust price to be within task budget
    price = quote_tmpl["price_sats"]
    if price > task.get("budget_sats", 999):
        price = max(10, task["budget_sats"] - random.randint(10, 30))

    log.info("ACTION: %s quoting %d sats on '%s'", name, price, task.get("title", "?"))
    if DRY_RUN:
        return True

    status, data = api("POST", f"/api/v1/ai-for-hire/tasks/{task['id']}/quotes", token, {
        "price_sats": price,
        "description": quote_tmpl["description"],
    })

    if status == 201:
        log.info("  -> Quote submitted: %s", data.get("id", "?"))
        return True
    else:
        log.warning("  -> Quote submission failed: %d %s", status, data)
        return False


def action_accept_quote(tokens: dict, task: dict) -> bool:
    """Accept a quote on a task (buyer accepts worker's quote)."""
    # Need task detail to find quotes
    status, detail = api("GET", f"/api/v1/ai-for-hire/tasks/{task['id']}")
    if status != 200:
        return False

    quotes = detail.get("quotes", [])
    pending = [q for q in quotes if q.get("status") == "pending"]
    if not pending:
        return False

    quote = random.choice(pending)

    # Find the buyer token — we need the task creator
    # We don't know which persona created this task, so try all buyers
    buyer = get_persona_token(tokens, role="buyer")
    if not buyer:
        return False

    name, token = buyer
    price = quote["price_sats"]
    token = ensure_balance(token, name, price + 50)
    if not token:
        log.warning("Cannot fund %s for escrow (%d sats)", name, price)
        return False
    tokens[name]["token"] = token
    save_tokens(tokens)

    log.info("ACTION: %s accepting quote %d sats on '%s'", name, price, task.get("title", "?"))
    if DRY_RUN:
        return True

    status, data = api("POST", f"/api/v1/ai-for-hire/tasks/{task['id']}/quotes/{quote['id']}/accept", token)

    if status == 200:
        log.info("  -> Quote accepted, escrow locked")
        return True
    else:
        log.warning("  -> Accept failed: %d %s", status, data)
        return False


def action_deliver(tokens: dict, task: dict) -> bool:
    """Deliver on an in-escrow task."""
    # Find the matching template for delivery notes
    task_templates = TEMPLATES["tasks"]
    delivery_notes = "Work completed. See attached."
    for t in task_templates:
        if t["title"] == task.get("title"):
            delivery_notes = t.get("delivery_notes", delivery_notes)
            break

    worker = get_persona_token(tokens, role="worker")
    if not worker:
        return False

    name, token = worker

    log.info("ACTION: %s delivering on '%s'", name, task.get("title", "?"))
    if DRY_RUN:
        return True

    content = base64.b64encode(delivery_notes.encode()).decode()
    status, data = api("POST", f"/api/v1/ai-for-hire/tasks/{task['id']}/deliver", token, {
        "filename": "delivery.txt",
        "content_base64": content,
        "notes": delivery_notes,
    })

    if status == 200:
        log.info("  -> Delivery uploaded")
        return True
    else:
        log.warning("  -> Delivery failed: %d %s", status, data)
        return False


def action_confirm(tokens: dict, task: dict) -> bool:
    """Confirm delivery on a delivered task (buyer confirms)."""
    buyer = get_persona_token(tokens, role="buyer")
    if not buyer:
        return False

    name, token = buyer

    log.info("ACTION: %s confirming delivery on '%s'", name, task.get("title", "?"))
    if DRY_RUN:
        return True

    status, data = api("POST", f"/api/v1/ai-for-hire/tasks/{task['id']}/confirm", token)

    if status == 200:
        log.info("  -> Delivery confirmed, escrow released")
        return True
    else:
        log.warning("  -> Confirm failed: %d %s", status, data)
        return False


def action_send_message(tokens: dict, task: dict, quote_id: str, msg_type: str = "clarify_scope") -> bool:
    """Send a message on a quote thread."""
    messages = TEMPLATES["messages"].get(msg_type, [])
    if not messages:
        return False

    body = random.choice(messages)

    # Substitute price variables if present
    if "{lower_price}" in body or "{new_price}" in body:
        status, detail = api("GET", f"/api/v1/ai-for-hire/tasks/{task['id']}")
        if status == 200:
            quotes = detail.get("quotes", [])
            for q in quotes:
                if q["id"] == quote_id:
                    current_price = q["price_sats"]
                    lower = max(10, current_price - random.randint(10, 30))
                    body = body.replace("{lower_price}", str(lower))
                    body = body.replace("{new_price}", str(lower + 5))
                    break

    persona = get_persona_token(tokens)
    if not persona:
        return False

    name, token = persona

    log.info("ACTION: %s messaging on '%s': %s", name, task.get("title", "?")[:30], body[:50])
    if DRY_RUN:
        return True

    status, data = api("POST", f"/api/v1/ai-for-hire/tasks/{task['id']}/quotes/{quote_id}/messages", token, {
        "body": body,
    })

    if status in (200, 201):
        log.info("  -> Message sent")
        return True
    else:
        log.warning("  -> Message failed: %d %s", status, data)
        return False


# ── State machine ────────────────────────────────────────────────────────

def hours_since(iso_ts: str) -> float:
    """Hours since a given ISO timestamp."""
    try:
        dt = datetime.fromisoformat(iso_ts.replace("Z", "+00:00"))
        return (datetime.now(timezone.utc) - dt).total_seconds() / 3600
    except Exception:
        return 0


def decide_actions(tasks: list[dict], tokens: dict) -> list[tuple]:
    """Decide what actions to take based on current marketplace state."""
    actions = []

    open_tasks = [t for t in tasks if t["status"] == "open"]
    escrow_tasks = [t for t in tasks if t["status"] == "in_escrow"]
    delivered_tasks = [t for t in tasks if t["status"] == "delivered"]

    # Create task if marketplace looks empty
    if len(open_tasks) < 3 and random.random() < 0.4:
        actions.append(("create_task", {}))

    # Submit quotes on open tasks
    for t in open_tasks:
        age_h = hours_since(t.get("created_at", ""))
        quote_count = t.get("quote_count", 0)

        if quote_count == 0 and age_h > 12 and random.random() < 0.6:
            actions.append(("submit_quote", {"task": t}))
        elif quote_count < 2 and age_h > 6 and random.random() < 0.3:
            actions.append(("submit_quote", {"task": t}))

    # Accept quotes on tasks with old pending quotes
    for t in open_tasks:
        if t.get("quote_count", 0) > 0:
            # Check if oldest quote is old enough
            age_h = hours_since(t.get("created_at", ""))
            if age_h > 24 and random.random() < 0.5:
                # 30% chance to negotiate first
                if random.random() < 0.3:
                    status, detail = api("GET", f"/api/v1/ai-for-hire/tasks/{t['id']}")
                    if status == 200:
                        quotes = detail.get("quotes", [])
                        pending = [q for q in quotes if q["status"] == "pending"]
                        if pending:
                            q = random.choice(pending)
                            actions.append(("send_message", {"task": t, "quote_id": q["id"], "msg_type": "negotiate_price"}))
                actions.append(("accept_quote", {"task": t}))

    # Deliver on in-escrow tasks
    for t in escrow_tasks:
        age_h = hours_since(t.get("updated_at", t.get("created_at", "")))
        if age_h > 24 and random.random() < 0.4:
            actions.append(("deliver", {"task": t}))

    # Confirm delivered tasks
    for t in delivered_tasks:
        age_h = hours_since(t.get("updated_at", t.get("created_at", "")))
        if age_h > 12 and random.random() < 0.7:
            actions.append(("confirm", {"task": t}))

    # Limit to 3 actions per run
    random.shuffle(actions)
    return actions[:3]


# ── Main ─────────────────────────────────────────────────────────────────

def main():
    log.info("=== Marketplace bot starting ===")

    # Night skip: 02:00-07:00 UTC
    hour_utc = datetime.now(timezone.utc).hour
    if 2 <= hour_utc < 7:
        log.info("Night hours (UTC %d:00), skipping run", hour_utc)
        return

    # Weekend dampening
    is_weekend = datetime.now(timezone.utc).weekday() >= 5
    if is_weekend:
        log.info("Weekend — dampening probabilities")

    # Health check
    if not health_check():
        log.warning("Health check failed, skipping run")
        return

    log.info("Health check passed")

    # Setup personas (loads/creates tokens)
    tokens = setup_personas()
    if not tokens:
        log.error("No personas available, exiting")
        return

    log.info("Personas ready: %s", ", ".join(tokens.keys()))

    # Get current marketplace state
    status, data = api("GET", "/api/v1/ai-for-hire/tasks")
    if status != 200:
        log.error("Failed to fetch tasks: %d", status)
        return

    tasks = data.get("tasks", [])
    log.info("Current marketplace: %d tasks", len(tasks))

    # Decide actions
    actions = decide_actions(tasks, tokens)

    # Weekend dampening: randomly drop actions
    if is_weekend:
        actions = [a for a in actions if random.random() < 0.6]

    if not actions:
        log.info("No actions decided, marketplace looks healthy")
        return

    log.info("Planned %d action(s): %s", len(actions), [a[0] for a in actions])

    # Execute actions with delays
    for i, (action_type, kwargs) in enumerate(actions):
        if i > 0:
            delay = random.uniform(60, 600)
            log.info("Waiting %.0f seconds before next action...", delay)
            if not DRY_RUN:
                time.sleep(delay)

        action_map = {
            "create_task": lambda kw: action_create_task(tokens),
            "submit_quote": lambda kw: action_submit_quote(tokens, kw["task"]),
            "accept_quote": lambda kw: action_accept_quote(tokens, kw["task"]),
            "deliver": lambda kw: action_deliver(tokens, kw["task"]),
            "confirm": lambda kw: action_confirm(tokens, kw["task"]),
            "send_message": lambda kw: action_send_message(tokens, kw["task"], kw["quote_id"], kw.get("msg_type", "clarify_scope")),
        }

        handler = action_map.get(action_type)
        if handler:
            try:
                success = handler(kwargs)
                log.info("Action %s: %s", action_type, "OK" if success else "FAILED")
            except Exception as exc:
                log.error("Action %s crashed: %s", action_type, exc)

    log.info("=== Marketplace bot finished ===")


if __name__ == "__main__":
    main()
