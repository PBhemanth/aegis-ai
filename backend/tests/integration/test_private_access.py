import pytest
from httpx import ASGITransport, AsyncClient
from backend.app.main import app
from backend.app.core.config import settings
from backend.app.services.google_auth import google_auth_service


@pytest.mark.asyncio
async def test_private_access_and_logout_block_replayed_cookie(db_session):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url='http://test', headers={'Origin': 'http://localhost:5173'}) as client:
        assert (await client.get('/api/tools')).status_code == 401
        assert (await client.post('/api/private/login', json={'password': 'incorrect-password'})).status_code == 401
        assert (await client.post('/api/private/login', json={'password': 'test-only-private-password'}, headers={'Origin':'https://evil.example'})).status_code == 403
        assert (await client.post('/api/private/login', json={'password': 'test-only-private-password'})).status_code == 200
        assert (await client.get('/api/tools')).status_code == 200
        cookie = client.cookies.get('aegis_session')
        assert cookie
        assert (await client.post('/api/private/logout')).status_code == 200
        client.cookies.set('aegis_session', cookie, domain='test.local', path='/')
        assert (await client.get('/api/tools')).status_code == 401


@pytest.mark.asyncio
async def test_google_credentials_disabled_in_production(db_session, monkeypatch):
    monkeypatch.setattr(settings, 'ENVIRONMENT', 'production')
    assert await google_auth_service.get_credentials('operator_1', db_session) is None


@pytest.mark.asyncio
async def test_google_connect_endpoint_is_disabled_online(client, monkeypatch):
    monkeypatch.setattr(settings, 'ENVIRONMENT', 'production')
    assert (await client.get('/api/auth/google/login')).status_code == 503
    status = await client.get('/api/auth/google/status')
    assert status.status_code == 200
    assert status.json()['authenticated'] is False


@pytest.mark.asyncio
async def test_missing_configuration_fails_closed(monkeypatch):
    monkeypatch.setattr(settings, 'AEGIS_PRIVATE_PASSWORD', '')
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url='http://test', headers={'Origin': 'http://localhost:5173'}) as client:
        assert (await client.get('/api/private/status')).json()['configured'] is False
        assert (await client.post('/api/private/login', json={'password':'anything'})).status_code == 503
        assert (await client.get('/api/tools')).status_code == 401


@pytest.mark.asyncio
async def test_frontend_fallback_does_not_serve_files_outside_dist():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url='http://test') as client:
        response = await client.get('/%2e%2e%2f%2e%2e%2fbackend%2frequirements.txt')
        assert response.status_code == 404


@pytest.mark.asyncio
async def test_production_https_login_and_google_block(monkeypatch):
    from backend.app.main import create_app
    monkeypatch.setattr(settings, 'ENVIRONMENT', 'production')
    monkeypatch.setenv('RENDER_EXTERNAL_URL', 'https://aegis.example')
    prod_app = create_app()
    async with AsyncClient(transport=ASGITransport(app=prod_app), base_url='https://aegis.example', headers={'Origin':'https://aegis.example'}) as client:
        assert (await client.get('/api/tools')).status_code == 401
        response = await client.post('/api/private/login', json={'password':'test-only-private-password'})
        assert response.status_code == 200
        cookie = response.headers['set-cookie'].lower()
        assert 'secure' in cookie and 'httponly' in cookie and 'samesite=strict' in cookie
        assert (await client.get('/api/tools')).status_code == 200
        assert (await client.get('/api/auth/google/login')).status_code == 503
        assert (await client.post('/api/private/logout', headers={'Origin':'https://evil.example'})).status_code == 403
