"""Private single-owner access for the prototype; no public sign-up."""
import hashlib
import hmac
import os
import secrets
import time
from collections import deque

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.middleware.sessions import SessionMiddleware
from backend.app.core.config import is_public_deployment, settings


class LoginRequest(BaseModel):
    password: str = Field(min_length=1, max_length=256)


def configured():
    return len(settings.AEGIS_PRIVATE_PASSWORD) >= 16 and len(settings.AEGIS_SESSION_SECRET) >= 32


def session_marker():
    return hmac.new(settings.AEGIS_SESSION_SECRET.encode(), settings.AEGIS_PRIVATE_PASSWORD.encode(), hashlib.sha256).hexdigest()


def install_private_access(app: FastAPI):
    # One process on the current Render service. This is not a distributed rate limiter.
    attempts = deque()
    active_sessions = set()

    def is_authenticated(request: Request):
        marker, sid = request.session.get('owner'), request.session.get('sid')
        return configured() and isinstance(marker, str) and isinstance(sid, str) and sid in active_sessions and hmac.compare_digest(marker, session_marker())

    @app.middleware('http')
    async def protect_api(request: Request, call_next):
        path = request.url.path
        if not path.startswith('/api/'):
            return await call_next(request)
        if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
            origin = request.headers.get('origin')
            if is_public_deployment():
                allowed = {os.environ.get('RENDER_EXTERNAL_URL', '').rstrip('/')}
            else:
                allowed = set(settings.CORS_ORIGINS)
            if origin not in allowed:
                return JSONResponse({'detail': 'Request origin is not allowed.'}, status_code=403)
        if path not in ('/api/health', '/api/private/status', '/api/private/login'):
            if not is_authenticated(request):
                return JSONResponse({'detail': 'Sign in required.'}, status_code=401)
        # The existing Google OAuth flow lacks verified state and secure user binding.
        if is_public_deployment() and path.startswith('/api/auth/google'):
            if path == '/api/auth/google/status':
                return JSONResponse({'authenticated': False, 'user_id': 'operator_1', 'granted_scopes': []})
            return JSONResponse({'detail': 'Google connection is disabled until its security review is complete.'}, status_code=503)
        return await call_next(request)

    @app.get('/api/private/status')
    async def private_status(request: Request):
        return {'configured': configured(), 'signed_in': is_authenticated(request)}

    @app.post('/api/private/login')
    async def private_login(payload: LoginRequest, request: Request):
        if not configured():
            return JSONResponse({'detail': 'Private access is not configured yet.'}, status_code=503)
        now = time.monotonic()
        while attempts and attempts[0] <= now - 60:
            attempts.popleft()
        if len(attempts) >= 10:
            return JSONResponse({'detail': 'Too many attempts. Try again in a minute.'}, status_code=429)
        attempts.append(now)
        if not hmac.compare_digest(payload.password.encode(), settings.AEGIS_PRIVATE_PASSWORD.encode()):
            return JSONResponse({'detail': 'Incorrect password.'}, status_code=401)
        attempts.clear()
        active_sessions.discard(request.session.get('sid'))
        if len(active_sessions) >= 100:
            active_sessions.pop()
        sid = secrets.token_urlsafe(32)
        active_sessions.add(sid)
        request.session.clear()
        request.session['owner'] = session_marker()
        request.session['sid'] = sid
        return {'signed_in': True}

    @app.post('/api/private/logout')
    async def private_logout(request: Request):
        active_sessions.discard(request.session.get('sid'))
        request.session.clear()
        return {'signed_in': False}

    app.add_middleware(SessionMiddleware, secret_key=settings.AEGIS_SESSION_SECRET or secrets.token_urlsafe(48), session_cookie='aegis_session', same_site='strict', https_only=is_public_deployment(), max_age=8 * 60 * 60)
