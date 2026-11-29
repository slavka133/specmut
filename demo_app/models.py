from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Currency = Literal["USD", "EUR", "RUB"]


class WalletCreateRequest(BaseModel):
    owner_id: str = Field(
        ...,
        min_length=3,
        max_length=32,
        pattern=r"^[a-zA-Z0-9_-]+$",
        description="Unique owner identifier (alphanumeric, underscore, hyphen)",
    )
    currency: Currency = Field(default="USD", description="Wallet currency code")
    initial_balance: float = Field(
        default=0.0,
        ge=0.0,
        le=100_000.0,
        description="Initial balance between 0 and 100,000",
    )


class WalletResponse(BaseModel):
    id: str
    owner_id: str
    currency: Currency
    balance: float
    is_frozen: bool
    created_at: datetime


class DepositRequest(BaseModel):
    amount: float = Field(
        ...,
        gt=0.0,
        le=50_000.0,
        description="Deposit amount (> 0 and <= 50,000)",
    )


class TransferRequest(BaseModel):
    from_wallet_id: str = Field(..., min_length=1, description="Source wallet ID")
    to_wallet_id: str = Field(..., min_length=1, description="Destination wallet ID")
    amount: float = Field(
        ...,
        gt=0.0,
        le=25_000.0,
        description="Transfer amount (> 0 and <= 25,000)",
    )


class TransferResponse(BaseModel):
    transfer_id: str
    from_wallet_id: str
    to_wallet_id: str
    amount: float
    fee: float
    sender_balance: float
    recipient_balance: float


class ErrorResponse(BaseModel):
    detail: str