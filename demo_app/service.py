from datetime import UTC, datetime
from uuid import uuid4

from demo_app.models import (
    DepositRequest,
    TransferRequest,
    TransferResponse,
    WalletCreateRequest,
)
from demo_app.storage import WalletRecord, get_wallet, list_wallets, save_wallet

MAX_SINGLE_DEPOSIT = 50_000.0
FEE_THRESHOLD = 1_000.0
FEE_RATE = 0.01


class WalletNotFoundError(Exception):
    pass


class WalletConflictError(Exception):
    pass


class WalletValidationError(Exception):
    pass


def create_wallet(payload: WalletCreateRequest) -> WalletRecord:
    for existing in list_wallets():
        if existing.owner_id == payload.owner_id and existing.currency == payload.currency:
            raise WalletConflictError(
                f"Owner '{payload.owner_id}' already has a {payload.currency} wallet"
            )

    wallet = WalletRecord(
        id=f"wlt_{uuid4().hex[:10]}",
        owner_id=payload.owner_id,
        currency=payload.currency,
        balance=round(payload.initial_balance, 2),
        is_frozen=False,
        created_at=datetime.now(UTC),
    )
    return save_wallet(wallet)


def fetch_wallet(wallet_id: str) -> WalletRecord:
    wallet = get_wallet(wallet_id)
    if wallet is None:
        raise WalletNotFoundError(f"Wallet '{wallet_id}' not found")
    return wallet


def deposit_funds(wallet_id: str, payload: DepositRequest) -> WalletRecord:
    wallet = fetch_wallet(wallet_id)

    if wallet.is_frozen:
        raise WalletConflictError("Cannot deposit into a frozen wallet")

    # INTENTIONAL BUG #1 (off-by-one boundary):
    # OpenAPI schema allows amount <= 50,000, but `>=` rejects the exact upper boundary.
    if payload.amount >= MAX_SINGLE_DEPOSIT:
        raise WalletValidationError("Deposit exceeds maximum single transaction limit")

    wallet.balance = round(wallet.balance + payload.amount, 2)
    return save_wallet(wallet)


def transfer_funds(payload: TransferRequest) -> TransferResponse:
    if payload.from_wallet_id == payload.to_wallet_id:
        raise WalletValidationError("Source and destination wallets must be different")

    sender = fetch_wallet(payload.from_wallet_id)
    recipient = fetch_wallet(payload.to_wallet_id)

    if sender.currency != recipient.currency:
        raise WalletValidationError("Cross-currency transfers are not supported")

    if sender.is_frozen:
        raise WalletConflictError("Sender wallet is frozen")

    # INTENTIONAL BUG #2 (missing guard):
    # Forgot to check `if recipient.is_frozen:` — frozen wallets can still receive money.

    fee = round(payload.amount * FEE_RATE, 2) if payload.amount >= FEE_THRESHOLD else 0.0
    total_debit = round(payload.amount + fee, 2)

    if sender.balance < total_debit:
        raise WalletConflictError("Insufficient funds for transfer and fee")

    sender.balance = round(sender.balance - total_debit, 2)
    recipient.balance = round(recipient.balance + payload.amount, 2)
    save_wallet(sender)
    save_wallet(recipient)

    return TransferResponse(
        transfer_id=f"trf_{uuid4().hex[:10]}",
        from_wallet_id=sender.id,
        to_wallet_id=recipient.id,
        amount=round(payload.amount, 2),
        fee=fee,
        sender_balance=sender.balance,
        recipient_balance=recipient.balance,
    )


def freeze_wallet(wallet_id: str) -> WalletRecord:
    wallet = fetch_wallet(wallet_id)
    if wallet.is_frozen:
        raise WalletConflictError("Wallet is already frozen")
    wallet.is_frozen = True
    return save_wallet(wallet)