"""Authentication helpers for the app's loopback HTTP listener."""

import hmac
import re
import secrets


def generate_open_tool_callback_key() -> str:
    """Generate a fresh in-memory key for one AppKit subscription."""
    return secrets.token_hex(32)


def compute_open_tool_proof(callback_key: str, challenge: str) -> str:
    """Compute X-AgentOS-Proof for HEAD <basePath>/version."""
    if not all(re.fullmatch(r"[0-9a-f]{64}", value) for value in (callback_key, challenge)):
        raise ValueError("Expected a 64-character lowercase hex key and challenge")
    return hmac.digest(callback_key.encode("ascii"), challenge.encode("ascii"), "sha256").hex()
