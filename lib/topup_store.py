from __future__ import annotations

import hashlib
import json
import logging
import os
import secrets
import uuid
from dataclasses import dataclass
from typing import Any, Dict, Optional
from urllib.parse import quote_plus, urlparse

import asyncpg

logger = logging.getLogger("topup_store")


class TopupError(Exception):
    pass


class TopupInvalidToken(TopupError):
    pass


class TopupInvalidPayment(TopupError):
    pass


class TopupInvoiceAlreadyClaimed(TopupError):
    pass


class TopupMissingToken(TopupError):
    pass


class TopupInsufficientBalance(TopupError):
    def __init__(
        self,
        balance_sats: int,
        required_sats: int,
        balance_usd_micros: int = 0,
        required_usd_micros: int = 0,
    ) -> None:
        super().__init__("insufficient balance")
        self.balance_sats = balance_sats
        self.required_sats = required_sats
        self.balance_usd_micros = balance_usd_micros
        self.required_usd_micros = required_usd_micros


@dataclass
class TopupClaimResult:
    token: str
    balance_sats: int
    balance_usd_micros: int = 0


class SupabaseTopupStore:
    def __init__(
        self,
        project_url: str,
        db_password: str,
        secret_key: str = "",
    ) -> None:
        self.project_url = project_url.strip()
        self.db_password = db_password.strip()
        self.secret_key = secret_key.strip()
        self.enabled = bool(self.project_url and self.db_password)
        self._dsn = ""
        self._dsn_candidates = (
            self._build_dsn_candidates(self.project_url, self.db_password)
            if self.enabled
            else []
        )
        self._pool: Optional[asyncpg.Pool] = None
        self.ready = False

    @classmethod
    def from_env(cls) -> "SupabaseTopupStore":
        return cls(
            project_url=os.getenv("FOURZEROTWOAI_SUPABASE_PROJECT_URL", ""),
            db_password=os.getenv("FOURZEROTWOAI_SUPABASE_PW", ""),
            secret_key=os.getenv("FOURZEROTWOAI_SUPABASE_SECRET_KEY", ""),
        )

    async def startup(self) -> None:
        if not self.enabled:
            return
        if not self._dsn_candidates:
            logger.warning("supabase_topup_disabled_invalid_project_url")
            return

        last_error: Optional[Exception] = None
        for name, dsn in self._dsn_candidates:
            try:
                self._pool = await asyncpg.create_pool(
                    dsn=dsn,
                    min_size=1,
                    max_size=5,
                    command_timeout=30,
                    statement_cache_size=0,
                )
                await self._ensure_schema()
                self._dsn = dsn
                self.ready = True
                logger.info("supabase_topup_connected_via_%s", name)
                return
            except Exception as exc:
                last_error = exc
                self.ready = False
                if self._pool is not None:
                    await self._pool.close()
                    self._pool = None

        logger.warning("supabase_topup_unavailable: %s", last_error)

    async def shutdown(self) -> None:
        self.ready = False
        if self._pool is not None:
            await self._pool.close()
            self._pool = None

    async def create_account(self) -> tuple[str, str]:
        """Create a new account with 0 balance. Returns (account_id, token)."""
        pool = self._require_pool()
        token = self._new_token()
        token_hash = self._hash_token(token)
        account_id = uuid.uuid4()
        async with pool.acquire() as conn:
            await conn.execute(
                "insert into accounts (id, token_hash, balance_sats) values ($1, $2, 0)",
                account_id,
                token_hash,
            )
        return str(account_id), token

    async def get_account_id_by_token(self, token: str) -> str:
        pool = self._require_pool()
        token_hash = self._hash_token(token)
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "select id from accounts where token_hash = $1",
                token_hash,
            )
        if row is None:
            raise TopupInvalidToken()
        return str(row["id"])

    async def debit_account_balance(
        self,
        account_id: str,
        amount_sats: int,
        endpoint: str,
        amount_usd_micros: int = 0,
        allow_debt: bool = False,
    ) -> int:
        pool = self._require_pool()
        required_sats = max(0, int(amount_sats))
        required_usd_micros = max(0, int(amount_usd_micros))
        account_uuid = uuid.UUID(str(account_id))
        async with pool.acquire() as conn:
            async with conn.transaction():
                account_row = await conn.fetchrow(
                    """
                    select id,
                           balance_sats,
                           coalesce(balance_usd_micros, 0) as balance_usd_micros,
                           coalesce(debt_sats, 0) as debt_sats,
                           coalesce(debt_usd_micros, 0) as debt_usd_micros
                    from accounts
                    where id = $1
                    for update
                    """,
                    account_uuid,
                )
                if account_row is None:
                    raise TopupInvalidToken()

                balance_sats = int(account_row["balance_sats"])
                balance_usd_micros = int(account_row["balance_usd_micros"] or 0)
                debt_sats = int(account_row["debt_sats"] or 0)
                debt_usd_micros = int(account_row["debt_usd_micros"] or 0)
                available_sats = max(balance_sats - debt_sats, 0)
                available_usd_micros = max(balance_usd_micros - debt_usd_micros, 0)

                if not allow_debt:
                    if required_usd_micros > 0 and available_usd_micros > 0:
                        if available_usd_micros < required_usd_micros:
                            raise TopupInsufficientBalance(
                                balance_sats=available_sats,
                                required_sats=required_sats,
                                balance_usd_micros=available_usd_micros,
                                required_usd_micros=required_usd_micros,
                            )
                    elif available_sats < required_sats:
                        raise TopupInsufficientBalance(
                            balance_sats=available_sats,
                            required_sats=required_sats,
                            balance_usd_micros=available_usd_micros,
                            required_usd_micros=required_usd_micros,
                        )

                debit_sats_from_balance = min(balance_sats, required_sats)
                debit_usd_from_balance = min(balance_usd_micros, required_usd_micros)
                extra_debt_sats = max(required_sats - debit_sats_from_balance, 0)
                extra_debt_usd_micros = max(required_usd_micros - debit_usd_from_balance, 0)

                if not allow_debt and (extra_debt_sats > 0 or extra_debt_usd_micros > 0):
                    raise TopupInsufficientBalance(
                        balance_sats=available_sats,
                        required_sats=required_sats,
                        balance_usd_micros=available_usd_micros,
                        required_usd_micros=required_usd_micros,
                    )

                updated_row = await conn.fetchrow(
                    """
                    update accounts
                    set balance_sats = balance_sats - $1,
                        balance_usd_micros = coalesce(balance_usd_micros, 0) - $2,
                        debt_sats = coalesce(debt_sats, 0) + $3,
                        debt_usd_micros = coalesce(debt_usd_micros, 0) + $4,
                        updated_at = now()
                    where id = $5
                    returning greatest(balance_sats - coalesce(debt_sats, 0), 0) as available_sats
                    """,
                    debit_sats_from_balance,
                    debit_usd_from_balance,
                    extra_debt_sats,
                    extra_debt_usd_micros,
                    account_uuid,
                )
                await conn.execute(
                    """
                    insert into usage_log (account_id, endpoint, amount_sats, amount_usd_micros)
                    values ($1, $2, $3, $4)
                    """,
                    account_uuid,
                    endpoint,
                    required_sats,
                    required_usd_micros,
                )
                return int(updated_row["available_sats"])

    async def credit_account_balance(
        self,
        account_id: str,
        amount_sats: int,
        reason: str,
        amount_usd_micros: int = 0,
    ) -> int:
        if amount_sats <= 0 and amount_usd_micros <= 0:
            return 0
        credit_sats = max(0, int(amount_sats))
        credit_usd_micros = max(0, int(amount_usd_micros))
        pool = self._require_pool()
        account_uuid = uuid.UUID(str(account_id))
        async with pool.acquire() as conn:
            async with conn.transaction():
                account_row = await conn.fetchrow(
                    """
                    select id,
                           coalesce(debt_sats, 0) as debt_sats,
                           coalesce(debt_usd_micros, 0) as debt_usd_micros
                    from accounts
                    where id = $1
                    for update
                    """,
                    account_uuid,
                )
                if account_row is None:
                    raise TopupInvalidToken()

                debt_sats = int(account_row["debt_sats"] or 0)
                debt_usd_micros = int(account_row["debt_usd_micros"] or 0)
                credit_to_debt_sats = min(debt_sats, credit_sats)
                credit_to_debt_usd_micros = min(debt_usd_micros, credit_usd_micros)
                balance_credit_sats = credit_sats - credit_to_debt_sats
                balance_credit_usd_micros = credit_usd_micros - credit_to_debt_usd_micros

                updated_row = await conn.fetchrow(
                    """
                    update accounts
                    set balance_sats = balance_sats + $1,
                        balance_usd_micros = coalesce(balance_usd_micros, 0) + $2,
                        debt_sats = greatest(coalesce(debt_sats, 0) - $3, 0),
                        debt_usd_micros = greatest(coalesce(debt_usd_micros, 0) - $4, 0),
                        updated_at = now()
                    where id = $5
                    returning greatest(balance_sats - coalesce(debt_sats, 0), 0) as available_sats
                    """,
                    balance_credit_sats,
                    balance_credit_usd_micros,
                    credit_to_debt_sats,
                    credit_to_debt_usd_micros,
                    account_uuid,
                )
                await conn.execute(
                    """
                    insert into usage_log (account_id, endpoint, amount_sats, amount_usd_micros)
                    values ($1, $2, $3, $4)
                    """,
                    account_uuid,
                    f"refund:{reason}",
                    credit_sats,
                    credit_usd_micros,
                )
                return int(updated_row["available_sats"])

    async def create_topup_invoice(
        self,
        payment_hash: str,
        amount_sats: int,
        account_id: Optional[str],
        amount_usd_micros: int = 0,
    ) -> None:
        pool = self._require_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                """
                insert into topup_invoices (payment_hash, account_id, amount_sats, amount_usd_micros, status)
                values ($1, $2, $3, $4, 'pending')
                on conflict (payment_hash) do update
                  set account_id = excluded.account_id,
                      amount_sats = excluded.amount_sats,
                      amount_usd_micros = excluded.amount_usd_micros,
                      status = 'pending',
                      created_at = now()
                """,
                payment_hash,
                account_id,
                amount_sats,
                max(0, int(amount_usd_micros)),
            )

    async def debit_token_balance(
        self,
        token: str,
        amount_sats: int,
        endpoint: str,
        amount_usd_micros: int = 0,
    ) -> int:
        account_id = await self.get_account_id_by_token(token)
        return await self.debit_account_balance(
            account_id=account_id,
            amount_sats=amount_sats,
            endpoint=endpoint,
            amount_usd_micros=amount_usd_micros,
            allow_debt=False,
        )

    async def credit_token_balance(
        self,
        token: str,
        amount_sats: int,
        reason: str,
        amount_usd_micros: int = 0,
    ) -> int:
        """Credit (refund) sats back to a token's account balance.

        Used by post-settlement to return the difference between estimated and
        actual usage costs. Atomic: SELECT FOR UPDATE → UPDATE balance → INSERT usage_log.
        Returns the new balance.
        """
        account_id = await self.get_account_id_by_token(token)
        return await self.credit_account_balance(
            account_id=account_id,
            amount_sats=amount_sats,
            reason=reason,
            amount_usd_micros=amount_usd_micros,
        )

    async def claim_topup_invoice(
        self,
        payment_hash: str,
        token: Optional[str],
    ) -> TopupClaimResult:
        pool = self._require_pool()
        async with pool.acquire() as conn:
            async with conn.transaction():
                invoice_row = await conn.fetchrow(
                    """
                    select payment_hash, account_id, amount_sats, coalesce(amount_usd_micros, 0) as amount_usd_micros, status
                    from topup_invoices
                    where payment_hash = $1
                    for update
                    """,
                    payment_hash,
                )
                if invoice_row is None:
                    raise TopupInvalidPayment()
                if str(invoice_row["status"]) != "pending":
                    raise TopupInvoiceAlreadyClaimed()

                account_id: Optional[uuid.UUID] = invoice_row["account_id"]
                issued_token = token.strip() if token else ""

                if issued_token:
                    token_hash = self._hash_token(issued_token)
                    account_row = await conn.fetchrow(
                        """
                        select id
                        from accounts
                        where token_hash = $1
                        for update
                        """,
                        token_hash,
                    )
                    if account_row is None:
                        raise TopupInvalidToken()
                    selected_account_id = account_row["id"]
                    if account_id is not None and account_id != selected_account_id:
                        raise TopupInvalidPayment()
                elif account_id is not None:
                    raise TopupMissingToken()
                else:
                    issued_token = self._new_token()
                    token_hash = self._hash_token(issued_token)
                    selected_account_id = uuid.uuid4()
                    await conn.execute(
                        """
                        insert into accounts (id, token_hash, balance_sats)
                        values ($1, $2, 0)
                        """,
                        selected_account_id,
                        token_hash,
                    )

                account_row = await conn.fetchrow(
                    """
                    select coalesce(debt_sats, 0) as debt_sats,
                           coalesce(debt_usd_micros, 0) as debt_usd_micros
                    from accounts
                    where id = $1
                    for update
                    """,
                    selected_account_id,
                )
                credit_sats = int(invoice_row["amount_sats"])
                credit_usd_micros = int(invoice_row["amount_usd_micros"] or 0)
                debt_sats = int(account_row["debt_sats"] or 0)
                debt_usd_micros = int(account_row["debt_usd_micros"] or 0)
                credit_to_debt_sats = min(debt_sats, credit_sats)
                credit_to_debt_usd_micros = min(debt_usd_micros, credit_usd_micros)
                balance_credit_sats = credit_sats - credit_to_debt_sats
                balance_credit_usd_micros = credit_usd_micros - credit_to_debt_usd_micros
                balance_row = await conn.fetchrow(
                    """
                    update accounts
                    set balance_sats = balance_sats + $1,
                        balance_usd_micros = coalesce(balance_usd_micros, 0) + $2,
                        debt_sats = greatest(coalesce(debt_sats, 0) - $3, 0),
                        debt_usd_micros = greatest(coalesce(debt_usd_micros, 0) - $4, 0),
                        updated_at = now()
                    where id = $5
                    returning greatest(balance_sats - coalesce(debt_sats, 0), 0) as balance_sats,
                              greatest(coalesce(balance_usd_micros, 0) - coalesce(debt_usd_micros, 0), 0) as balance_usd_micros
                    """,
                    balance_credit_sats,
                    balance_credit_usd_micros,
                    credit_to_debt_sats,
                    credit_to_debt_usd_micros,
                    selected_account_id,
                )
                await conn.execute(
                    """
                    update topup_invoices
                    set status = 'paid',
                        account_id = $1
                    where payment_hash = $2
                    """,
                    selected_account_id,
                    payment_hash,
                )

        return TopupClaimResult(
            token=issued_token,
            balance_sats=int(balance_row["balance_sats"]),
            balance_usd_micros=int(balance_row["balance_usd_micros"] or 0),
        )

    async def create_swap_topup(
        self,
        shift_id: str,
        payment_hash: str,
        deposit_coin: str,
        deposit_network: str,
        deposit_address: str,
        deposit_amount: Optional[str],
        refund_address: Optional[str],
        sideshift_raw: Optional[Dict[str, Any]],
    ) -> None:
        pool = self._require_pool()
        raw_json = json.dumps(sideshift_raw) if sideshift_raw else None
        async with pool.acquire() as conn:
            await conn.execute(
                """
                insert into swap_topups
                  (id, payment_hash, deposit_coin, deposit_network,
                   deposit_address, deposit_amount, refund_address, sideshift_raw)
                values ($1, $2, $3, $4, $5, $6, $7, $8::jsonb)
                """,
                shift_id,
                payment_hash,
                deposit_coin,
                deposit_network,
                deposit_address,
                deposit_amount,
                refund_address,
                raw_json,
            )

    async def get_swap_topup(self, shift_id: str) -> Optional[Dict[str, Any]]:
        pool = self._require_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "select * from swap_topups where id = $1",
                shift_id,
            )
        if row is None:
            return None
        result = dict(row)
        if result.get("sideshift_raw") and isinstance(result["sideshift_raw"], str):
            result["sideshift_raw"] = json.loads(result["sideshift_raw"])
        return result

    async def update_swap_topup_status(self, shift_id: str, status: str) -> None:
        pool = self._require_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                """
                update swap_topups
                set status = $1, updated_at = now()
                where id = $2
                """,
                status,
                shift_id,
            )

    async def _ensure_schema(self) -> None:
        pool = self._require_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                """
                create table if not exists accounts (
                  id uuid primary key,
                  token_hash text unique not null,
                  balance_sats bigint not null default 0 check (balance_sats >= 0),
                  balance_usd_micros bigint not null default 0 check (balance_usd_micros >= 0),
                  debt_sats bigint not null default 0 check (debt_sats >= 0),
                  debt_usd_micros bigint not null default 0 check (debt_usd_micros >= 0),
                  created_at timestamptz not null default now(),
                  updated_at timestamptz not null default now()
                );
                """
            )
            await conn.execute(
                """
                create table if not exists topup_invoices (
                  payment_hash text primary key,
                  account_id uuid references accounts(id),
                  amount_sats bigint not null check (amount_sats > 0),
                  amount_usd_micros bigint not null default 0 check (amount_usd_micros >= 0),
                  status text not null default 'pending'
                    check (status in ('pending', 'paid', 'expired')),
                  created_at timestamptz not null default now()
                );
                """
            )
            await conn.execute(
                """
                create table if not exists usage_log (
                  id bigserial primary key,
                  account_id uuid references accounts(id) not null,
                  endpoint text not null,
                  amount_sats bigint not null check (amount_sats >= 0),
                  amount_usd_micros bigint not null default 0 check (amount_usd_micros >= 0),
                  created_at timestamptz not null default now()
                );
                """
            )
            await conn.execute(
                "alter table accounts add column if not exists balance_usd_micros bigint not null default 0 check (balance_usd_micros >= 0);"
            )
            await conn.execute(
                "alter table accounts add column if not exists debt_sats bigint not null default 0 check (debt_sats >= 0);"
            )
            await conn.execute(
                "alter table accounts add column if not exists debt_usd_micros bigint not null default 0 check (debt_usd_micros >= 0);"
            )
            await conn.execute(
                "alter table topup_invoices add column if not exists amount_usd_micros bigint not null default 0 check (amount_usd_micros >= 0);"
            )
            await conn.execute(
                "alter table usage_log add column if not exists amount_usd_micros bigint not null default 0 check (amount_usd_micros >= 0);"
            )
            await conn.execute(
                "create index if not exists idx_usage_log_account_id on usage_log (account_id, created_at desc);"
            )
            await conn.execute(
                """
                create table if not exists swap_topups (
                  id text primary key,
                  payment_hash text references topup_invoices(payment_hash),
                  deposit_coin text not null,
                  deposit_network text not null,
                  deposit_address text not null,
                  deposit_amount text,
                  status text not null default 'waiting',
                  refund_address text,
                  sideshift_raw jsonb,
                  created_at timestamptz not null default now(),
                  updated_at timestamptz not null default now()
                );
                """
            )

    @property
    def pool(self) -> Optional[asyncpg.Pool]:
        return self._pool

    def _require_pool(self) -> asyncpg.Pool:
        if self._pool is None:
            raise RuntimeError("Topup store is not ready")
        return self._pool

    @staticmethod
    def _new_token() -> str:
        return f"abl_{secrets.token_urlsafe(32)}"

    @staticmethod
    def _hash_token(token: str) -> str:
        token = token.strip()
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    @staticmethod
    def _build_dsn_candidates(project_url: str, password: str) -> list[tuple[str, str]]:
        parsed = urlparse(project_url)
        host = parsed.netloc or project_url
        host = host.split("/")[0]
        project_ref = host.split(".", 1)[0]
        if not project_ref:
            return []

        quoted_pw = quote_plus(password)
        candidates: list[tuple[str, str]] = []

        # Direct DB host can be IPv6-only, but try it first for lowest latency.
        db_host = f"db.{project_ref}.supabase.co"
        candidates.append(
            (
                "direct-db",
                f"postgresql://postgres:{quoted_pw}@{db_host}:5432/postgres?sslmode=require",
            )
        )

        # IPv4 transaction/session poolers (works on hosts without IPv6 routes).
        preferred_pooler = os.getenv("FOURZEROTWOAI_SUPABASE_POOLER_HOST", "").strip()
        pooler_hosts = [
            preferred_pooler,
            "aws-0-us-west-2.pooler.supabase.com",
            "aws-0-us-east-1.pooler.supabase.com",
            "aws-0-us-east-2.pooler.supabase.com",
            "aws-0-us-west-1.pooler.supabase.com",
            "aws-0-eu-west-1.pooler.supabase.com",
            "aws-0-eu-central-1.pooler.supabase.com",
            "aws-0-ap-southeast-1.pooler.supabase.com",
            "aws-0-ap-northeast-1.pooler.supabase.com",
        ]
        pooler_user = f"postgres.{project_ref}"
        for pooler_host in pooler_hosts:
            if not pooler_host:
                continue
            for port in (6543, 5432):
                candidates.append(
                    (
                        f"pooler-{pooler_host}:{port}",
                        (
                            f"postgresql://{pooler_user}:{quoted_pw}"
                            f"@{pooler_host}:{port}/postgres?sslmode=require"
                        ),
                    )
                )

        deduped: list[tuple[str, str]] = []
        seen = set()
        for name, dsn in candidates:
            if dsn in seen:
                continue
            seen.add(dsn)
            deduped.append((name, dsn))
        return deduped
