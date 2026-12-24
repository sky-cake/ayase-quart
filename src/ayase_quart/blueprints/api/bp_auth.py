from datetime import timedelta

from msgspec import Struct
from quart import Blueprint
from quart_rate_limiter import rate_limit
from quart_schema import validate_request, validate_response

from ...configs import app_conf
from ...moderation.auth_api import auth_api
from ...moderation.user import is_valid_creds, set_user_last_login_at

bp = Blueprint("bp_api_auth", __name__, url_prefix='/api/v1')


class Credentials(Struct):
    username: str
    password: str


class Token(Struct):
    token: str
    error: str | None


@bp.post(app_conf.login_endpoint)
@rate_limit(3, timedelta(days=1))
@validate_request(Credentials)
@validate_response(Token)
async def login(data: Credentials):
    """There is no token "logout". The app's secret key must be changed if you want to invalidate a token before its expiration.
    """
    username = data.username.strip()
    password = data.password.strip()

    if username and password:
        user = await is_valid_creds(username, password)
        if user:
            await set_user_last_login_at(user.user_id)
            return Token(token=auth_api.dump_token(str(user.user_id)), error=None), 200
        return Token(token=None, error='Bad credentials'), 401
    return Token(token=None, error='Bad request'), 400
