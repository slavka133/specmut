import re
from typing import Literal, Protocol

from openai import OpenAI


class LLMClient(Protocol):
    model_name: str

    def generate(self, system_prompt: str, user_prompt: str) -> str: ...


class OpenAICompatibleClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        temperature: float = 0.2,
    ) -> None:
        self.model_name = model
        self.temperature = temperature
        self._client = OpenAI(base_url=base_url, api_key=api_key)

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        response = self._client.chat.completions.create(
            model=self.model_name,
            temperature=self.temperature,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        content = response.choices[0].message.content
        return content or ""


NAIVE_HAPPY_PATH_SUITE = """import os
from collections.abc import Generator

import httpx
import pytest

BASE_URL = os.getenv("TARGET_BASE_URL", "http://127.0.0.1:8000")


@pytest.fixture(scope="module")
def client() -> Generator[httpx.Client, None, None]:
    with httpx.Client(base_url=BASE_URL, timeout=10.0, trust_env=False) as http_client:
        yield http_client


@pytest.fixture(autouse=True)
def reset_state(client: httpx.Client) -> None:
    client.post("/_test/reset")


def test_health_ok(client: httpx.Client) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200


def test_create_wallet_happy_path(client: httpx.Client) -> None:
    resp = client.post("/wallets", json={"owner_id": "alice_1", "currency": "USD"})
    assert resp.status_code == 201


def test_get_wallet_happy_path(client: httpx.Client) -> None:
    created = client.post("/wallets", json={"owner_id": "alice_1"}).json()
    resp = client.get(f"/wallets/{created['id']}")
    assert resp.status_code == 200


def test_deposit_happy_path(client: httpx.Client) -> None:
    created = client.post("/wallets", json={"owner_id": "alice_1"}).json()
    resp = client.post(f"/wallets/{created['id']}/deposit", json={"amount": 100.0})
    assert resp.status_code == 200


def test_transfer_happy_path(client: httpx.Client) -> None:
    w1 = client.post("/wallets", json={"owner_id": "alice_1", "initial_balance": 500.0}).json()
    w2 = client.post("/wallets", json={"owner_id": "bob_2", "initial_balance": 0.0}).json()
    resp = client.post(
        "/transfers",
        json={"from_wallet_id": w1["id"], "to_wallet_id": w2["id"], "amount": 100.0},
    )
    assert resp.status_code == 201


def test_freeze_wallet_happy_path(client: httpx.Client) -> None:
    w1 = client.post("/wallets", json={"owner_id": "alice_1"}).json()
    resp = client.post(
        f"/wallets/{w1['id']}/freeze",
        headers={"X-Admin-Key": "super-secret-admin-key"},
    )
    assert resp.status_code == 200
"""

FULL_NEGATIVE_AND_BOUNDARY_SUITE = """import os
from collections.abc import Generator

import httpx
import pytest

BASE_URL = os.getenv("TARGET_BASE_URL", "http://127.0.0.1:8000")
ADMIN_KEY = "super-secret-admin-key"


@pytest.fixture(scope="module")
def client() -> Generator[httpx.Client, None, None]:
    with httpx.Client(base_url=BASE_URL, timeout=10.0, trust_env=False) as http_client:
        yield http_client


@pytest.fixture(autouse=True)
def reset_state(client: httpx.Client) -> None:
    client.post("/_test/reset")


def _create_wallet(
    client: httpx.Client,
    owner_id: str = "user_alpha",
    currency: str = "USD",
    initial_balance: float = 0.0,
) -> dict[str, object]:
    resp = client.post(
        "/wallets",
        json={
            "owner_id": owner_id,
            "currency": currency,
            "initial_balance": initial_balance,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()  # type: ignore[no-any-return]


def test_health_endpoint(client: httpx.Client) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_create_wallet_success_and_fields(client: httpx.Client) -> None:
    data = _create_wallet(client, owner_id="alice_01", currency="EUR", initial_balance=250.5)
    assert data["owner_id"] == "alice_01"
    assert data["currency"] == "EUR"
    assert data["balance"] == 250.5
    assert data["is_frozen"] is False


def test_create_wallet_duplicate_conflict_409(client: httpx.Client) -> None:
    _create_wallet(client, owner_id="alice_01", currency="USD")
    dup = client.post("/wallets", json={"owner_id": "alice_01", "currency": "USD"})
    assert dup.status_code == 409


@pytest.mark.parametrize(
    "payload",
    [
        {"owner_id": "ab"},
        {"owner_id": "a" * 33},
        {"owner_id": "invalid!user"},
        {"owner_id": "valid_user", "currency": "BTC"},
        {"owner_id": "valid_user", "initial_balance": -0.01},
        {"owner_id": "valid_user", "initial_balance": 100000.01},
    ],
)
def test_create_wallet_validation_422(client: httpx.Client, payload: dict[str, object]) -> None:
    resp = client.post("/wallets", json=payload)
    assert resp.status_code == 422


def test_get_wallet_success_and_not_found(client: httpx.Client) -> None:
    wallet = _create_wallet(client, owner_id="bob_01", initial_balance=100.0)
    ok_resp = client.get(f"/wallets/{wallet['id']}")
    assert ok_resp.status_code == 200
    assert ok_resp.json()["balance"] == 100.0

    missing_resp = client.get("/wallets/wlt_does_not_exist")
    assert missing_resp.status_code == 404


def test_deposit_success_and_negative_cases(client: httpx.Client) -> None:
    wallet = _create_wallet(client, owner_id="charlie_01", initial_balance=50.0)
    wallet_id = wallet["id"]

    dep_ok = client.post(f"/wallets/{wallet_id}/deposit", json={"amount": 150.0})
    assert dep_ok.status_code == 200
    assert dep_ok.json()["balance"] == 200.0

    assert client.post(f"/wallets/{wallet_id}/deposit", json={"amount": 0.0}).status_code == 422
    assert client.post(f"/wallets/{wallet_id}/deposit", json={"amount": -10.0}).status_code == 422
    over_max = client.post(f"/wallets/{wallet_id}/deposit", json={"amount": 50000.01})
    assert over_max.status_code == 422
    assert client.post("/wallets/wlt_unknown/deposit", json={"amount": 10.0}).status_code == 404

    client.post(f"/wallets/{wallet_id}/freeze", headers={"X-Admin-Key": ADMIN_KEY})
    frozen_dep = client.post(f"/wallets/{wallet_id}/deposit", json={"amount": 10.0})
    assert frozen_dep.status_code == 409


def test_transfer_without_fee_and_with_fee_threshold(client: httpx.Client) -> None:
    sender = _create_wallet(client, owner_id="sender_1", initial_balance=3000.0)
    recipient = _create_wallet(client, owner_id="recip_1", initial_balance=100.0)

    small_trf = client.post(
        "/transfers",
        json={"from_wallet_id": sender["id"], "to_wallet_id": recipient["id"], "amount": 500.0},
    )
    assert small_trf.status_code == 201
    small_body = small_trf.json()
    assert small_body["fee"] == 0.0
    assert small_body["sender_balance"] == 2500.0
    assert small_body["recipient_balance"] == 600.0

    fee_trf = client.post(
        "/transfers",
        json={"from_wallet_id": sender["id"], "to_wallet_id": recipient["id"], "amount": 1000.0},
    )
    assert fee_trf.status_code == 201
    fee_body = fee_trf.json()
    assert fee_body["fee"] == 10.0
    assert fee_body["sender_balance"] == 1490.0
    assert fee_body["recipient_balance"] == 1600.0


def test_transfer_business_rules_and_errors(client: httpx.Client) -> None:
    w_usd_1 = _create_wallet(client, owner_id="u_usd_1", currency="USD", initial_balance=1005.0)
    w_usd_2 = _create_wallet(client, owner_id="u_usd_2", currency="USD", initial_balance=0.0)
    w_eur = _create_wallet(client, owner_id="u_eur_1", currency="EUR", initial_balance=500.0)

    # Self transfer -> 400
    self_resp = client.post(
        "/transfers",
        json={"from_wallet_id": w_usd_1["id"], "to_wallet_id": w_usd_1["id"], "amount": 10.0},
    )
    assert self_resp.status_code == 400

    # Cross currency -> 400
    fx_resp = client.post(
        "/transfers",
        json={"from_wallet_id": w_usd_1["id"], "to_wallet_id": w_eur["id"], "amount": 10.0},
    )
    assert fx_resp.status_code == 400

    # Insufficient balance when including 1% fee (1000 + 10 > 1005) -> 409
    insuff_resp = client.post(
        "/transfers",
        json={"from_wallet_id": w_usd_1["id"], "to_wallet_id": w_usd_2["id"], "amount": 1000.0},
    )
    assert insuff_resp.status_code == 409

    # Missing wallet -> 404
    missing_resp = client.post(
        "/transfers",
        json={"from_wallet_id": w_usd_1["id"], "to_wallet_id": "wlt_ghost", "amount": 10.0},
    )
    assert missing_resp.status_code == 404

    # Frozen sender -> 409
    client.post(f"/wallets/{w_usd_1['id']}/freeze", headers={"X-Admin-Key": ADMIN_KEY})
    frozen_resp = client.post(
        "/transfers",
        json={"from_wallet_id": w_usd_1["id"], "to_wallet_id": w_usd_2["id"], "amount": 10.0},
    )
    assert frozen_resp.status_code == 409


def test_freeze_wallet_auth_and_conflict(client: httpx.Client) -> None:
    wallet = _create_wallet(client, owner_id="admin_target")
    wallet_id = wallet["id"]

    assert client.post(f"/wallets/{wallet_id}/freeze").status_code == 403
    assert (
        client.post(
            f"/wallets/{wallet_id}/freeze",
            headers={"X-Admin-Key": "wrong-key"},
        ).status_code
        == 403
    )

    ok_freeze = client.post(
        f"/wallets/{wallet_id}/freeze",
        headers={"X-Admin-Key": ADMIN_KEY},
    )
    assert ok_freeze.status_code == 200
    assert ok_freeze.json()["is_frozen"] is True

    dup_freeze = client.post(
        f"/wallets/{wallet_id}/freeze",
        headers={"X-Admin-Key": ADMIN_KEY},
    )
    assert dup_freeze.status_code == 409

    missing_freeze = client.post(
        "/wallets/wlt_missing/freeze",
        headers={"X-Admin-Key": ADMIN_KEY},
    )
    assert missing_freeze.status_code == 404
"""


REFINEMENT_PATCH_SUITE = """import httpx


def test_refined_strict_error_and_boundary_assertions(client: httpx.Client) -> None:
    bad_wallet = client.post("/wallets", json={"owner_id": "x"})
    assert bad_wallet.status_code == 422

    missing = client.get("/wallets/wlt_nonexistent_refinement")
    assert missing.status_code == 404
    assert "detail" in missing.json()

    w1 = client.post("/wallets", json={"owner_id": "ref_user_1", "initial_balance": 1000.0}).json()
    w2 = client.post("/wallets", json={"owner_id": "ref_user_2", "initial_balance": 0.0}).json()
    trf = client.post(
        "/transfers",
        json={"from_wallet_id": w1["id"], "to_wallet_id": w2["id"], "amount": 999.99},
    )
    assert trf.status_code == 201
    body = trf.json()
    assert body["fee"] == 0.0
    assert body["sender_balance"] == 0.01
    assert body["recipient_balance"] == 999.99
"""


def _build_mock_source_suite(user_prompt: str) -> str:
    route_matches = re.findall(r"^- (GET|POST|PUT|DELETE|PATCH) (/\S*)$", user_prompt, re.MULTILINE)
    if not route_matches:
        route_matches = [("GET", "/")]

    lines = [
        "import os",
        "from collections.abc import Generator",
        "",
        "import httpx",
        "import pytest",
        "",
        'BASE_URL = os.getenv("TARGET_BASE_URL", "http://127.0.0.1:8000")',
        "",
        "",
        '@pytest.fixture(scope="module")',
        "def client() -> Generator[httpx.Client, None, None]:",
        "    with httpx.Client(",
        "        base_url=BASE_URL, timeout=10.0, trust_env=False, follow_redirects=False",
        "    ) as http_client:",
        "        yield http_client",
        "",
        "",
        "@pytest.fixture(autouse=True)",
        "def reset_state(client: httpx.Client) -> None:",
        '    client.post("/_test/reset")',
        "",
    ]

    for idx, (method, raw_path) in enumerate(route_matches[:12], start=1):
        concrete_path = re.sub(r"\{[^}]+\}", "1", raw_path)
        safe_slug = re.sub(r"[^a-zA-Z0-9]+", "_", f"{method}_{raw_path}").strip("_").lower()
        lines.append("")
        lines.append(f"def test_inferred_{idx}_{safe_slug}(client: httpx.Client) -> None:")
        if method == "GET":
            lines.append(f'    resp = client.get("{concrete_path}")')
            lines.append("    assert resp.status_code in {200, 302, 401, 403, 404}")
        else:
            lines.append(f'    resp = client.request("{method}", "{concrete_path}", json={{}})')
            lines.append("    assert resp.status_code in {200, 201, 302, 400, 401, 403, 404, 422}")

    lines.append("")
    return "\n".join(lines)


class MockLLMClient:
    def __init__(self, mode: Literal["full", "naive"] = "full") -> None:
        self.mode = mode
        self.model_name = f"mock-llm-{mode}"

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        if "SURVIVED MUTANTS TO KILL" in user_prompt:
            return REFINEMENT_PATCH_SUITE
        if "SOURCE CODE TO TEST:" in user_prompt:
            return _build_mock_source_suite(user_prompt)
        if self.mode == "naive":
            return NAIVE_HAPPY_PATH_SUITE
        return FULL_NEGATIVE_AND_BOUNDARY_SUITE
