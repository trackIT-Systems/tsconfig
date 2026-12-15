"""OIDC authentication handler."""

import base64
import hashlib
import json
import secrets
import time
from typing import Any
from urllib.parse import urlencode

import httpx

from app.auth.oidc_config import oidc_config
from app.logging_config import get_logger

logger = get_logger(__name__)

# Only asymmetric signatures: a token signed with "none" or an HMAC algorithm (keyed with the public
# key, the classic confusion attack) is rejected.
ALLOWED_JWT_ALGORITHMS = ["RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "ES512"]
# The provider's keys are fetched again after this, and at most this often on an unknown key id
JWKS_TTL_S = 3600
JWKS_MIN_REFETCH_S = 60


class OIDCHandler:
    """OIDC authentication handler."""

    def __init__(self):
        # Lazy import of itsdangerous to avoid import errors when the server extra is not installed
        try:
            from itsdangerous import URLSafeTimedSerializer
        except ImportError:
            raise ImportError("Auth dependencies are not installed. Install them with: pip install 'tsconfig[server]'")

        # Secret for signing state parameters (CSRF protection)
        # In production, this should be loaded from an environment variable
        self.state_secret = secrets.token_urlsafe(32)
        self.state_serializer = URLSafeTimedSerializer(self.state_secret)
        self._jwks_cache: dict[str, Any] | None = None
        self._jwks_fetched_at = 0.0

    def generate_state(self) -> str:
        """Generate a secure state parameter for CSRF protection."""
        state_data = {"nonce": secrets.token_urlsafe(16)}
        return self.state_serializer.dumps(state_data)

    def validate_state(self, state: str, max_age: int = 600) -> bool:
        """
        Validate the state parameter.

        Args:
            state: State parameter from callback
            max_age: Maximum age in seconds (default 10 minutes)

        Returns:
            bool: True if state is valid
        """
        try:
            self.state_serializer.loads(state, max_age=max_age)
            return True
        except Exception as e:
            logger.warning("State validation failed: %s", e)
            logger.debug("State validation traceback", exc_info=True)
            return False

    def generate_pkce_pair(self) -> tuple[str, str]:
        """
        Generate PKCE code verifier and challenge.

        Returns:
            tuple: (code_verifier, code_challenge)
        """
        # Generate code verifier (43-128 characters)
        code_verifier = secrets.token_urlsafe(32)  # 43 characters base64url

        # S256 (RFC 7636): the challenge is the base64url SHA-256 of the verifier, without padding
        digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
        code_challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")

        return code_verifier, code_challenge

    async def initiate_login(self, return_to: str | None = None) -> tuple[str, str, str]:
        """
        Initiate OIDC authorization code flow.

        Args:
            return_to: Optional URL to return to after authentication

        Returns:
            tuple: (authorization_url, state, code_verifier)
        """
        if not oidc_config.is_configured():
            raise ValueError("OIDC is not configured")

        # Generate state and PKCE parameters
        state = self.generate_state()
        code_verifier, code_challenge = self.generate_pkce_pair()

        # Build authorization URL
        auth_endpoint = await oidc_config.get_authorization_endpoint()

        params = {
            "client_id": oidc_config.client_id,
            "response_type": "code",
            "scope": oidc_config.scopes,
            "redirect_uri": oidc_config.redirect_uri,
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }

        authorization_url = f"{auth_endpoint}?{urlencode(params)}"

        logger.debug("Generated authorization URL for OIDC login")
        return authorization_url, state, code_verifier

    async def handle_callback(self, code: str, state: str, code_verifier: str) -> dict[str, Any]:
        """
        Handle OIDC callback and exchange code for tokens.

        Args:
            code: Authorization code from callback
            state: State parameter from callback
            code_verifier: PKCE code verifier

        Returns:
            dict: Token response containing access_token, id_token, etc.

        Raises:
            ValueError: If state validation fails or token exchange fails
        """
        # Validate state
        if not self.validate_state(state):
            raise ValueError("Invalid or expired state parameter")

        # Exchange code for tokens
        token_endpoint = await oidc_config.get_token_endpoint()

        data = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": oidc_config.redirect_uri,
            "client_id": oidc_config.client_id,
            "code_verifier": code_verifier,
        }

        # Add client_secret if configured
        if oidc_config.client_secret:
            data["client_secret"] = oidc_config.client_secret

        logger.debug("Exchanging authorization code for tokens")

        async with httpx.AsyncClient() as client:
            response = await client.post(
                token_endpoint,
                data=data,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                timeout=10.0,
            )

            if response.status_code != 200:
                logger.error("Token exchange failed: %s %s", response.status_code, response.text)
                raise ValueError(f"Token exchange failed: {response.status_code}")

            token_response = response.json()

        logger.debug("Exchanged the authorization code for tokens")
        return token_response

    async def refresh_access_token(self, refresh_token: str) -> dict[str, Any]:
        """
        Exchange refresh token for new access/ID tokens.

        Args:
            refresh_token: Refresh token from previous authentication

        Returns:
            dict: Token response containing new access_token, id_token, etc.

        Raises:
            ValueError: If refresh token is invalid or refresh fails
        """
        if not refresh_token:
            raise ValueError("Refresh token is required")

        token_endpoint = await oidc_config.get_token_endpoint()

        data = {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": oidc_config.client_id,
        }

        # Add client_secret if configured
        if oidc_config.client_secret:
            data["client_secret"] = oidc_config.client_secret

        logger.debug("Refreshing access token using refresh token")

        async with httpx.AsyncClient() as client:
            response = await client.post(
                token_endpoint,
                data=data,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                timeout=10.0,
            )

            if response.status_code != 200:
                logger.warning("Token refresh failed: %s %s", response.status_code, response.text)
                raise ValueError(f"Token refresh failed: {response.status_code}")

            token_response = response.json()

        logger.debug("Refreshed the access token")
        return token_response

    async def _get_jwks(self, refresh: bool = False) -> dict[str, Any]:
        """Fetch JWKS (JSON Web Key Set) from the issuer, cached for JWKS_TTL_S.

        refresh=True fetches again (after a key rotation: a token with an unknown key id), but not
        more often than every JWKS_MIN_REFETCH_S, so bad tokens can't make us hammer the provider.
        """
        age = time.monotonic() - self._jwks_fetched_at
        if self._jwks_cache is not None and age < JWKS_TTL_S and (not refresh or age < JWKS_MIN_REFETCH_S):
            return self._jwks_cache

        jwks_uri = await oidc_config.get_jwks_uri()
        logger.debug("Fetching JWKS from %s", jwks_uri)

        async with httpx.AsyncClient() as client:
            response = await client.get(jwks_uri, timeout=10.0)
            response.raise_for_status()
            self._jwks_cache = response.json()
            self._jwks_fetched_at = time.monotonic()

        return self._jwks_cache

    def clear_jwks_cache(self):
        """Clear the cached JWKS."""
        self._jwks_cache = None
        self._jwks_fetched_at = 0.0

    @staticmethod
    def _token_kid(token: str) -> str | None:
        """The key id in the token's header, without verifying anything."""
        try:
            header = token.split(".", 1)[0]
            return json.loads(base64.urlsafe_b64decode(header + "=" * (-len(header) % 4))).get("kid")
        except (ValueError, AttributeError):
            return None

    async def validate_token(self, token: str) -> dict[str, Any]:
        """
        Validate JWT token.

        Args:
            token: JWT token to validate

        Returns:
            dict: Decoded token claims

        Raises:
            ValueError: If token validation fails
        """
        # Lazy import of authlib to avoid import errors when auth group is not installed
        try:
            from authlib.jose import JsonWebKey, JsonWebToken
            from authlib.jose.errors import JoseError
        except ImportError:
            raise ValueError("Auth dependencies are not installed. Install them with: pip install 'tsconfig[server]'")

        try:
            # Get JWKS for signature validation
            jwks_data = await self._get_jwks()
            kid = self._token_kid(token)
            if kid and kid not in {key.get("kid") for key in jwks_data.get("keys", [])}:
                # the provider may have rotated its keys since we fetched them
                jwks_data = await self._get_jwks(refresh=True)
            jwks = JsonWebKey.import_key_set(jwks_data)

            # Decode and validate token, with asymmetric algorithms only
            claims = JsonWebToken(ALLOWED_JWT_ALGORITHMS).decode(token, jwks)

            # Validate claims
            claims.validate()

            # Additional validation
            if claims.get("iss") != oidc_config.issuer_url:
                raise ValueError(f"Invalid issuer: {claims.get('iss')}")

            if claims.get("aud") != oidc_config.client_id:
                # Some providers use array for aud
                if isinstance(claims.get("aud"), list):
                    if oidc_config.client_id not in claims.get("aud"):
                        raise ValueError(f"Invalid audience: {claims.get('aud')}")
                else:
                    raise ValueError(f"Invalid audience: {claims.get('aud')}")

            logger.debug("Validated the token of user %s", claims.get("sub"))
            return dict(claims)

        except JoseError as e:
            logger.warning("Token validation failed: %s", e)
            raise ValueError(f"Invalid token: {e}")
        except Exception as e:
            logger.warning("Token validation failed: %s", e)
            logger.debug("Token validation traceback", exc_info=True)
            raise ValueError(f"Token validation failed: {e}")

    def extract_user_claims(self, token_claims: dict[str, Any]) -> dict[str, Any]:
        """
        Extract user information from token claims.

        Args:
            token_claims: Decoded token claims

        Returns:
            dict: User information
        """
        return {
            "sub": token_claims.get("sub"),
            "email": token_claims.get("email"),
            "name": token_claims.get("name"),
            "preferred_username": token_claims.get("preferred_username"),
            "given_name": token_claims.get("given_name"),
            "family_name": token_claims.get("family_name"),
            "groups": token_claims.get("groups", []),
        }

    def validate_user_groups(self, user_info: dict[str, Any], required_groups: list[str]) -> tuple[bool, str | None]:
        """
        Validate that user belongs to at least one of the required groups.

        Args:
            user_info: User information containing groups
            required_groups: List of group names that grant access

        Returns:
            tuple: (is_authorized, error_message)
        """
        user_groups = user_info.get("groups", [])

        if not user_groups:
            return False, "User has no groups assigned"

        # Check if user is in any of the required groups
        for group in user_groups:
            if group in required_groups:
                logger.debug("User authorized via group: %s", group)
                return True, None

        return False, f"User is not in any required groups. Required: {required_groups}, User has: {user_groups}"


# Global instance - only created in server mode
_oidc_handler_instance: OIDCHandler | None = None


def get_oidc_handler() -> OIDCHandler | None:
    """
    Get the OIDC handler instance.

    Returns None in tracker mode, or the handler instance in server mode.
    """
    global _oidc_handler_instance

    if _oidc_handler_instance is None:
        from app.config_loader import config_loader

        if config_loader.is_server_mode():
            _oidc_handler_instance = OIDCHandler()

    return _oidc_handler_instance


# For backward compatibility, provide oidc_handler that can be None
# This allows existing code to check `if oidc_handler:` before using it
oidc_handler: OIDCHandler | None = None
