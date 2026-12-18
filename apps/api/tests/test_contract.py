"""The committed API contract (packages/api-contract/openapi.json) must match the API, so the web and mobile clients
are never built against a stale description. Fix a failure with:  python -m app.contract"""
from app import contract


def test_committed_contract_matches_the_api():
    assert contract.PATH.exists(), "run: python -m app.contract"
    assert contract.PATH.read_text(encoding="utf-8") == contract.render(), "API changed: run python -m app.contract"


def test_contract_covers_native_sign_in():
    doc = contract.document()
    assert "refresh_token" in doc["components"]["schemas"]["TokenOut"]["properties"]
    assert "/api/v1/auth/refresh" in doc["paths"]
