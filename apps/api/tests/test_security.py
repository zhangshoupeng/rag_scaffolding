from rag_scaffolding.core.config import Settings
from rag_scaffolding.core.security import (
    SecretCipher,
    create_access_token,
    decode_access_token,
    generate_api_key,
    hash_api_key,
    hash_password,
    verify_password,
)


def test_password_token_and_api_key_primitives() -> None:
    password_hash = hash_password("a-secure-password")
    assert verify_password("a-secure-password", password_hash)
    assert not verify_password("wrong-password", password_hash)

    settings = Settings(secret_key="unit-test-secret-key-that-is-long-enough")
    token = create_access_token(settings, user_id="user", tenant_id="tenant", role="owner")
    payload = decode_access_token(settings, token)
    assert payload["sub"] == "user"
    assert payload["tenant_id"] == "tenant"

    api_key = generate_api_key()
    assert api_key.startswith("rag_")
    assert hash_api_key(api_key) != api_key


def test_secret_cipher_round_trip() -> None:
    cipher = SecretCipher(Settings(secret_key="another-unit-test-secret-key-long-enough"))
    encrypted = cipher.encrypt("provider-secret")
    assert encrypted != "provider-secret"
    assert cipher.decrypt(encrypted) == "provider-secret"
