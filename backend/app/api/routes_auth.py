from typing import Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.auth.keychain import (
    delete_client_credentials,
    get_google_credentials,
    save_client_credentials,
)
from app.auth.oauth import (
    auth_state,
    disconnect_gmail,
    start_oauth_flow,
)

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
    """Check the current authorization state."""
    return auth_state.get_status_summary()


@router.post("/google/disconnect")
async def disconnect_google():
    """Revoke tokens, delete secrets from keychain, and disconnect Gmail."""
    await disconnect_gmail()
    return {"message": "Disconnected successfully and tokens deleted."}
