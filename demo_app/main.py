from fastapi import FastAPI, Header, HTTPException, status

from demo_app.models import (
    DepositRequest,
    ErrorResponse,
    TransferRequest,
    TransferResponse,
    WalletCreateRequest,
    WalletResponse,
)
from demo_app.service import (
    WalletConflictError,
    WalletNotFoundError,
    WalletValidationError,
    create_wallet,
    deposit_funds,
    fetch_wallet,
    freeze_wallet,
    transfer_funds,
)
from demo_app.storage import WalletRecord, reset_storage

ADMIN_API_KEY = "super-secret-admin-key"

app = FastAPI(
    title="Demo Wallet & Transfers API",
    version="0.1.0",
    description="Target REST API with business validation rules and intentional edge-case bugs.",
)


def _to_response(wallet: WalletRecord) -> WalletResponse:
    return WalletResponse(
        id=wallet.id,
        owner_id=wallet.owner_id,
        currency=wallet.currency,
        balance=wallet.balance,
        is_frozen=wallet.is_frozen,
        created_at=wallet.created_at,
    )


@app.get("/health", tags=["system"])
def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/_test/reset", status_code=status.HTTP_204_NO_CONTENT, include_in_schema=False)
def reset_state() -> None:
    reset_storage()


@app.post(
    "/wallets",
    response_model=WalletResponse,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"model": ErrorResponse, "description": "Wallet already exists for currency"}},
    tags=["wallets"],
)
def api_create_wallet(payload: WalletCreateRequest) -> WalletResponse:
    try:
        wallet = create_wallet(payload)
        return _to_response(wallet)
    except WalletConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@app.get(
    "/wallets/{wallet_id}",
    response_model=WalletResponse,
    responses={404: {"model": ErrorResponse, "description": "Wallet not found"}},
    tags=["wallets"],
)
def api_get_wallet(wallet_id: str) -> WalletResponse:
    try:
        wallet = fetch_wallet(wallet_id)
        return _to_response(wallet)
    except WalletNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@app.post(
    "/wallets/{wallet_id}/deposit",
    response_model=WalletResponse,
    responses={
        400: {"model": ErrorResponse, "description": "Deposit limit exceeded"},
        404: {"model": ErrorResponse, "description": "Wallet not found"},
        409: {"model": ErrorResponse, "description": "Wallet is frozen"},
    },
    tags=["wallets"],
)
def api_deposit(wallet_id: str, payload: DepositRequest) -> WalletResponse:
    try:
        wallet = deposit_funds(wallet_id, payload)
        return _to_response(wallet)
    except WalletNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except WalletConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except WalletValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@app.post(
    "/transfers",
    response_model=TransferResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        400: {"model": ErrorResponse, "description": "Invalid transfer parameters"},
        404: {"model": ErrorResponse, "description": "Source or destination wallet not found"},
        409: {"model": ErrorResponse, "description": "Insufficient funds or frozen wallet"},
    },
    tags=["transfers"],
)
def api_transfer(payload: TransferRequest) -> TransferResponse:
    try:
        return transfer_funds(payload)
    except WalletNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except WalletConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except WalletValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@app.post(
    "/wallets/{wallet_id}/freeze",
    response_model=WalletResponse,
    responses={
        403: {"model": ErrorResponse, "description": "Invalid or missing admin API key"},
        404: {"model": ErrorResponse, "description": "Wallet not found"},
        409: {"model": ErrorResponse, "description": "Wallet already frozen"},
    },
    tags=["admin"],
)
def api_freeze_wallet(
    wallet_id: str,
    x_admin_key: str | None = Header(default=None, alias="X-Admin-Key"),
) -> WalletResponse:
    if x_admin_key != ADMIN_API_KEY:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing X-Admin-Key header",
        )
    try:
        wallet = freeze_wallet(wallet_id)
        return _to_response(wallet)
    except WalletNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except WalletConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc