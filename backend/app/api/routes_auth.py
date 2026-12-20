from typing import Optional
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.auth.keychain import (
    add_pdf_password,
    delete_client_credentials,
    delete_imap_credentials,
    delete_pdf_password,
    get_google_credentials,
    get_imap_credentials,
    save_client_credentials,
    save_imap_credentials,
)
from app.db.connection import get_db
from app.auth.oauth import (
    auth_state,
    disconnect_gmail,
    start_oauth_flow,
)
from app.sync.imap_client import ImapClient
from app.sync.sync_engine import sync_engine

router = APIRouter(prefix="/api/auth", tags=["auth"])


class CredentialsRequest(BaseModel):
    client_id: str = Field(..., description="Google OAuth Client ID")
    client_secret: str = Field(..., description="Google OAuth Client Secret")


class CredentialsResponse(BaseModel):
    configured: bool
    source: Optional[str] = None
    client_id_preview: Optional[str] = None


class AuthStartResponse(BaseModel):
    status: str
    auth_url: str
    redirect_uri: str


class ImapCredentialsRequest(BaseModel):
    provider: str = Field("gmail", description="Provider name: gmail, outlook, yahoo, or custom")
    email: str = Field(..., description="Email address")
    password: str = Field(..., description="16-character App Password")
    server: Optional[str] = Field(None, description="Custom IMAP server address if provider is custom")
    port: int = Field(993, description="IMAP SSL Port (default 993)")


class ImapCredentialsResponse(BaseModel):
    configured: bool
    provider: Optional[str] = None
    email: Optional[str] = None
    source: Optional[str] = None


@router.get("/imap/credentials", response_model=ImapCredentialsResponse)
async def check_imap_credentials():
    """Check if IMAP App Password credentials have been configured."""
    prov, email, _, _, _, source = get_imap_credentials()
    if email:
        return ImapCredentialsResponse(
            configured=True,
            provider=prov,
            email=email,
            source=source,
        )
    return ImapCredentialsResponse(configured=False)


@router.post("/imap/credentials")
async def save_imap_login(payload: ImapCredentialsRequest):
    """Save IMAP App Password credentials securely in OS Keychain and verify connection."""
    prov = payload.provider.strip().lower()
    email_addr = payload.email.strip()
    app_pwd = payload.password.strip().replace(" ", "")

    if not email_addr or not app_pwd:
        raise HTTPException(status_code=400, detail="Email and App Password cannot be empty.")

    # Validate read-only connection
    client = ImapClient(provider=prov, username=email_addr, password=app_pwd, server=payload.server, port=payload.port)
    success, msg = client.test_connection()
    if not success:
        raise HTTPException(status_code=400, detail=f"IMAP Authentication failed: {msg}")

    # Store in keychain
    save_imap_credentials(prov, email_addr, app_pwd, payload.server, payload.port)
    return {"message": f"Successfully connected to {prov.capitalize()} ({email_addr}) via read-only IMAP."}


@router.delete("/imap/credentials")
async def clear_imap_login():
    """Remove IMAP credentials from Keychain."""
    delete_imap_credentials()
    return {"message": "IMAP credentials removed from Keychain."}


@router.get("/credentials", response_model=CredentialsResponse)
async def check_credentials():
    """Check if Google OAuth credentials have been configured."""
    client_id, client_secret, source = get_google_credentials()
    if client_id and client_secret:
        # Mask client_id preview for security
        preview = f"{client_id[:8]}...{client_id[-12:]}" if len(client_id) > 20 else client_id
        return CredentialsResponse(
            configured=True,
            source=source,
            client_id_preview=preview,
        )
    return CredentialsResponse(configured=False)


@router.post("/credentials")
async def store_credentials(payload: CredentialsRequest):
    """Store Google OAuth credentials securely in the OS keychain."""
    client_id = payload.client_id.strip()
    client_secret = payload.client_secret.strip()

    if not client_id or not client_secret:
        raise HTTPException(status_code=400, detail="Client ID and Client Secret cannot be empty.")

    save_client_credentials(client_id, client_secret)
    return {"message": "Credentials securely stored in OS keychain."}


@router.delete("/credentials")
async def clear_credentials():
    """Remove Google OAuth credentials from the OS keychain."""
    delete_client_credentials()
    return {"message": "Credentials removed from OS keychain."}


@router.post("/google/start", response_model=AuthStartResponse)
async def initiate_google_auth():
    """
    Start the OAuth 2.0 PKCE flow on a loopback redirect.
    Opens the default browser for consent.
    """
    try:
        auth_url, redirect_uri = await start_oauth_flow()
        return AuthStartResponse(
            status="in_progress",
            auth_url=auth_url,
            redirect_uri=redirect_uri,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to initiate OAuth flow: {str(e)}")


@router.get("/google/status")
async def get_google_auth_status():
    """Check the current authorization state (OAuth or IMAP)."""
    prov, imap_user, _, _, _, source = get_imap_credentials()
    if imap_user:
        return {
            "authenticated": True,
            "status": "connected",
            "auth_mode": "imap",
            "provider": prov or "gmail",
            "email": imap_user,
            "error_message": None,
            "auth_url": None,
        }
    oauth_summary = auth_state.get_status_summary()
    oauth_summary["auth_mode"] = "oauth"
    oauth_summary["provider"] = "gmail"
    return oauth_summary


@router.post("/google/disconnect")
async def disconnect_google():
    """Revoke tokens, delete secrets from keychain, and disconnect Gmail."""
    await disconnect_gmail()
    return {"message": "Disconnected successfully and tokens deleted."}


class PdfPasswordRequest(BaseModel):
    password: str = Field(..., min_length=1, max_length=256, description="PDF decryption password")


@router.post("/pdf-passwords")
async def add_stored_pdf_password(payload: PdfPasswordRequest):
    """Store a PDF decryption password in the OS keychain and requeue PASSWORD_PROTECTED candidates."""
    pwd = payload.password.strip()
    if not pwd:
        raise HTTPException(status_code=400, detail="PDF password cannot be empty.")

    count = add_pdf_password(pwd)
    with get_db() as conn:
        cursor = conn.execute(
            "UPDATE candidate_emails SET status = 'PENDING' WHERE status = 'PASSWORD_PROTECTED';"
        )
        requeued = cursor.rowcount if cursor.rowcount is not None and cursor.rowcount >= 0 else 0

    return {
        "count": count,
        "requeued": requeued,
        "message": f"PDF password stored in OS keychain. {requeued} item(s) queued for reprocessing.",
    }


@router.delete("/pdf-passwords")
async def clear_stored_pdf_passwords(password: Optional[str] = Query(default=None)):
    """Remove a specific PDF password or clear all stored PDF passwords from the OS keychain."""
    remaining = delete_pdf_password(password)
    return {
        "count": remaining,
        "message": "PDF password(s) removed from OS keychain.",
    }
