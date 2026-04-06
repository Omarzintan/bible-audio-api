"""
Firebase Auth + API key authentication for the FastAPI.

Supports two mechanisms (tried in order):
  1. X-API-Key header  — for local testing / server-to-server calls
  2. Authorization: Bearer <firebase_id_token>  — for app users

Required environment variables:
  FIREBASE_PROJECT_ID  — your Firebase project ID
  API_SECRET_KEY       — secret key for X-API-Key header auth
"""

import os
import time

import jwt
import requests
from cryptography.x509 import load_pem_x509_certificate
from fastapi import Header, HTTPException
from typing import Optional

GOOGLE_CERTS_URL = (
    "https://www.googleapis.com/robot/v1/metadata/x509/"
    "securetoken@system.gserviceaccount.com"
)

_key_cache: dict = {}
_key_cache_expiry: float = 0.0


def _firebase_project_id() -> str:
    return os.environ.get("FIREBASE_PROJECT_ID", "")


def _api_secret_key() -> str:
    return os.environ.get("API_SECRET_KEY", "")


def _get_google_public_keys() -> dict:
    global _key_cache, _key_cache_expiry
    if time.time() < _key_cache_expiry:
        return _key_cache

    resp = requests.get(GOOGLE_CERTS_URL, timeout=5)
    resp.raise_for_status()

    cache_control = resp.headers.get("Cache-Control", "max-age=3600")
    max_age = 3600
    for part in cache_control.split(","):
        part = part.strip()
        if part.startswith("max-age="):
            try:
                max_age = int(part[len("max-age="):])
            except ValueError:
                pass

    _key_cache = resp.json()
    _key_cache_expiry = time.time() + max_age
    return _key_cache


def _verify_firebase_token(id_token: str) -> dict:
    project_id = _firebase_project_id()
    if not project_id:
        raise ValueError("FIREBASE_PROJECT_ID environment variable is not set")

    keys = _get_google_public_keys()
    header = jwt.get_unverified_header(id_token)
    kid = header.get("kid")
    if not kid or kid not in keys:
        raise jwt.InvalidTokenError("Unknown key ID in token header")

    cert = load_pem_x509_certificate(keys[kid].encode("utf-8"))
    public_key = cert.public_key()
    return jwt.decode(
        id_token,
        public_key,
        algorithms=["RS256"],
        audience=project_id,
        issuer=f"https://securetoken.google.com/{project_id}",
    )


async def require_auth(
    x_api_key: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
):
    """FastAPI dependency: allow request if it passes API key or Firebase token check."""
    # 1. API key auth (testing / server-to-server)
    if _api_secret_key() and x_api_key == _api_secret_key():
        return

    # 2. Firebase Bearer token auth
    if authorization and authorization.startswith("Bearer "):
        try:
            _verify_firebase_token(authorization[7:])
            return
        except Exception:
            pass

    raise HTTPException(status_code=401, detail="Unauthorized")
