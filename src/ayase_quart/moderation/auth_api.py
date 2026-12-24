from functools import wraps
from typing import Iterable

from quart import g, request
from werkzeug.local import LocalProxy

from .api_key import API_KEY_PREFIX, get_api_key_by_token, touch_api_key_last_used
from .user import Permissions, User


def get_current_api_usr() -> User:
    user = getattr(g, 'api_usr', None)
    if user is None:
        user = User(None)
        g.api_usr = user
    return user


current_api_usr = LocalProxy(get_current_api_usr)


async def authenticate_api_key(token: str) -> User | None:
    if not token.startswith(API_KEY_PREFIX):
        return None

    key = await get_api_key_by_token(token)
    if not key or not key.is_active:
        return None

    await touch_api_key_last_used(key.api_key_id)

    api_usr = User(None)
    api_usr.username = key.name
    api_usr.is_admin = key.is_admin
    api_usr.is_active = key.is_active
    api_usr.permissions = set(key.permissions)
    api_usr.audit_user_id = int(key.created_by_user_id or 0)
    g.api_usr = api_usr
    return api_usr


def login_api_usr_required(func):
    @wraps(func)
    async def decorated_function(*args, **kwargs):
        bearer_token = request.headers.get('Authorization')

        if not bearer_token:
            return {'error': 'Missing Authorization header'}, 400

        if not bearer_token.lower().startswith('bearer '):
            return {'error': 'Authorization header should be "bearer <token>"'}, 400

        token = bearer_token[7:]

        if not token:
            return {'error': 'Empty token'}, 400

        if not await authenticate_api_key(token):
            return {'error': 'Bad token'}, 401

        return await func(*args, **kwargs)

    return decorated_function


def load_api_usr_data(func):
    @wraps(func)
    async def wrapper(*args, **kwargs):
        return await func(*args, **kwargs)
    return wrapper


def require_api_usr_is_admin(func):
    @wraps(func)
    async def wrapper(*args, **kwargs):
        if not current_api_usr.is_admin:
            return {'error': 'User not admin'}, 401
        return await func(*args, **kwargs)
    return wrapper


def require_api_usr_is_active(func):
    @wraps(func)
    async def wrapper(*args, **kwargs):
        if not current_api_usr.is_active:
            return {'error': 'User not active'}, 401
        return await func(*args, **kwargs)
    return wrapper


def require_api_usr_permissions(permissions: Iterable[Permissions]):
    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            if not current_api_usr.has_permissions(permissions):
                return {'error': 'User not permitted'}, 401
            return await func(*args, **kwargs)
        return wrapper
    return decorator


def api_usr_authenticated(func):
    @wraps(func)
    async def wrapper(*args, **kwargs):
        authenticated = False
        bearer_token = request.headers.get('Authorization', '')

        if bearer_token.lower().startswith('bearer '):
            token = bearer_token[7:]
            if token:
                api_usr = await authenticate_api_key(token)
                if api_usr:
                    kwargs['current_api_usr_id'] = api_usr.audit_user_id
                    authenticated = True

        return await func(*args, authenticated=authenticated, **kwargs)

    return wrapper
