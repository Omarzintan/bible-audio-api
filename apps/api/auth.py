"""
Firebase Auth + API key authentication for the Flask API.

Supports two mechanisms (tried in order):
  1. X-API-Key header  — for local testing / server-to-server calls
  2. Authorization: Bearer <firebase_id_token>  — for app users

Required environment variables:
  FIREBASE_PROJECT_ID    — Firebase project ID for app 1
  FIREBASE_PROJECT_ID_2  — Firebase project ID for app 2 (optional)
  API_SECRET_KEY         — secret key for X-API-Key header auth
"""

import os
import time
from functools import wraps

import jwt
import requests
import logging
from cryptography.x509 import load_pem_x509_certificate
from flask import request, jsonify

GOOGLE_CERTS_URL = (
    "https://www.googleapis.com/robot/v1/metadata/x509/"
    "securetoken@system.gserviceaccount.com"
)

_key_cache: dict = {}
_key_cache_expiry: float = 0.0


def _firebase_project_ids() -> list:
    """Return all configured Firebase project IDs."""
    ids = []
    for key in ("FIREBASE_PROJECT_ID", "FIREBASE_PROJECT_ID_2"):
        val = os.environ.get(key, "").strip()
        if val:
            ids.append(val)
    return ids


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


def verify_firebase_token(id_token: str) -> dict:
    """Verify a Firebase ID token against any configured project. Returns decoded payload."""
    project_ids = _firebase_project_ids()
    if not project_ids:
        raise ValueError(
            "No Firebase project IDs configured (set FIREBASE_PROJECT_ID and/or FIREBASE_PROJECT_ID_2)")

    keys = _get_google_public_keys()
    header = jwt.get_unverified_header(id_token)
    kid = header.get("kid")
    if not kid or kid not in keys:
        raise jwt.InvalidTokenError("Unknown key ID in token header")

    cert = load_pem_x509_certificate(keys[kid].encode("utf-8"))
    public_key = cert.public_key()

    last_error = None
    for project_id in project_ids:
        try:
            return jwt.decode(
                id_token,
                public_key,
                algorithms=["RS256"],
                audience=project_id,
                issuer=f"https://securetoken.google.com/{project_id}",
            )
        except jwt.InvalidTokenError as e:
            last_error = e

    raise last_error


def require_auth(f):
    """Decorator: allow request if it passes API key or Firebase token check."""
    @wraps(f)
    def decorated(*args, **kwargs):
        # 1. API key auth (testing / server-to-server)
        secret = _api_secret_key()
        if secret:
            api_key = request.headers.get("X-API-Key", "")
            if api_key == secret:
                return f(*args, **kwargs)

        # 2. Firebase Bearer token auth
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            try:
                verify_firebase_token(auth_header[7:])
                return f(*args, **kwargs)
            except Exception as e:
                logging.warning(
                    f"Firebase token verification failed: {type(e).__name__}: {e}")

        return jsonify({"error": "Unauthorized"}), 401

    return decorated
