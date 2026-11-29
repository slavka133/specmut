from dataclasses import dataclass
from datetime import datetime

from demo_app.models import Currency


@dataclass
class WalletRecord:
    id: str
    owner_id: str
    currency: Currency
    balance: float
    is_frozen: bool
    created_at: datetime


_WALLETS: dict[str, WalletRecord] = {}


def reset_storage() -> None:
    _WALLETS.clear()


def get_wallet(wallet_id: str) -> WalletRecord | None:
    return _WALLETS.get(wallet_id)


def save_wallet(wallet: WalletRecord) -> WalletRecord:
    _WALLETS[wallet.id] = wallet
    return wallet


def list_wallets() -> list[WalletRecord]:
    return list(_WALLETS.values())