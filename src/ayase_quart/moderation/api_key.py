from datetime import datetime
import hashlib
import secrets
from typing import Iterable, Optional

from ..db import db_m
from .user import Permissions, get_permissions_from_string


API_KEY_PREFIX = 'aqk_'


def hash_api_key(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def normalize_api_key(key: dict) -> dict:
    key['is_admin'] = bool(key['is_admin'])
    key['is_active'] = bool(key['is_active'])
    key['permissions'] = set(Permissions) if key['is_admin'] else get_permissions_from_string(key['permissions'])
    return key


async def get_all_api_keys() -> list[dict]:
    sql = """
        select
            api_keys.*,
            users.username as created_by_username,
            group_concat(api_key_permissions.permission_name, ',') as permissions
        from api_keys
            left join users on users.user_id = api_keys.created_by_user_id
            left join api_key_permissions using (api_key_id)
        group by api_keys.api_key_id
        order by api_keys.created_at desc, api_keys.api_key_id desc
        ;"""
    if not (keys := await db_m.query_dict(sql)):
        return []
    return [normalize_api_key(key) for key in keys]


async def get_api_key_by_id(api_key_id: int) -> Optional[dict]:
    sql = """
        select
            api_keys.*,
            users.username as created_by_username,
            group_concat(api_key_permissions.permission_name, ',') as permissions
        from api_keys
            left join users on users.user_id = api_keys.created_by_user_id
            left join api_key_permissions using (api_key_id)
        where api_keys.api_key_id = ?
        group by api_keys.api_key_id
    ;"""
    if not (keys := await db_m.query_dict(sql, params=(api_key_id,))):
        return

    return normalize_api_key(keys[0])


async def get_api_key_by_name(name: str, exclude_api_key_id: int | None=None) -> Optional[dict]:
    sql = """
        select
            api_keys.*,
            users.username as created_by_username,
            group_concat(api_key_permissions.permission_name, ',') as permissions
        from api_keys
            left join users on users.user_id = api_keys.created_by_user_id
            left join api_key_permissions using (api_key_id)
        where api_keys.name = ?
    """
    params = [name.strip()]
    if exclude_api_key_id is not None:
        sql += ' and api_keys.api_key_id != ?'
        params.append(exclude_api_key_id)

    sql += ' group by api_keys.api_key_id;'
    if not (keys := await db_m.query_dict(sql, params=params)):
        return

    return normalize_api_key(keys[0])


async def get_api_key_by_token(token: str) -> Optional[dict]:
    sql = """
        select
            api_keys.*,
            users.username as created_by_username,
            group_concat(api_key_permissions.permission_name, ',') as permissions
        from api_keys
            left join users on users.user_id = api_keys.created_by_user_id
            left join api_key_permissions using (api_key_id)
        where api_keys.token_hash = ?
        group by api_keys.api_key_id
        ;"""
    if not (keys := await db_m.query_dict(sql, params=(hash_api_key(token),))):
        return

    return normalize_api_key(keys[0])


async def set_api_key_permissions(api_key_id: int, permissions: Iterable[Permissions]):
    sql = f'delete from api_key_permissions where api_key_id = {db_m.Phg()()};'
    await db_m.query_dict(sql, params=(api_key_id,), commit=True)
    if not permissions:
        return

    phg = db_m.Phg()
    sql = f'insert into api_key_permissions (api_key_id, permission_name) values ({phg()}, {phg()});'
    for permission in permissions:
        await db_m.query_dict(sql, params=(api_key_id, permission.name), commit=True)


async def create_api_key(
    name: str,
    permissions: Iterable[Permissions],
    is_admin: bool=False,
    is_active: bool=True,
    created_by_user_id: int | None=None,
) -> tuple[dict, str]:

    name = name.strip()
    if await get_api_key_by_name(name):
        raise ValueError(f"API key '{name}' already exists.")

    token = f'{API_KEY_PREFIX}{secrets.token_urlsafe(32)}'
    now = datetime.now()
    params = (name, hash_api_key(token), is_admin, is_active, now, created_by_user_id)

    sql = f"""
        insert into api_keys (name, token_hash, is_admin, is_active, created_at, created_by_user_id)
        values ({db_m.Phg().size(params)})
        returning api_key_id
    ;"""
    rows = await db_m.query_dict(sql, params=params, commit=True)
    if not rows:
        raise ValueError(rows)

    api_key_id = rows[0]['api_key_id']
    await set_api_key_permissions(api_key_id, set() if is_admin else permissions)
    key = await get_api_key_by_id(api_key_id)
    return key, token


async def update_api_key(api_key_id: int, permissions: Iterable[Permissions], is_admin: bool=False, is_active: bool=True) -> tuple[str, int]:
    if not await get_api_key_by_id(api_key_id):
        return 'API key not found.', 404

    sql = f"""
        update api_keys
        set is_admin = {db_m.Phg()()}, is_active = {db_m.Phg()()}
        where api_key_id = {db_m.Phg()()}
    ;"""
    await db_m.query_dict(sql, params=(is_admin, is_active, api_key_id), commit=True)
    await set_api_key_permissions(api_key_id, set() if is_admin else permissions)
    return 'API key updated.', 200


async def delete_api_key(api_key_id: int) -> tuple[str, int]:
    if not (key := await get_api_key_by_id(api_key_id)):
        return 'API key not found.', 404

    await db_m.query_dict(f'delete from api_key_permissions where api_key_id = {db_m.Phg()()};', params=(api_key_id,), commit=True)
    await db_m.query_dict(f'delete from api_keys where api_key_id = {db_m.Phg()()};', params=(api_key_id,), commit=True)
    return f'''API key '{key.name}' deleted.''', 200


async def touch_api_key_last_used(api_key_id: int) -> None:
    sql = f'update api_keys set last_used_at = {db_m.Phg()()} where api_key_id = {db_m.Phg()()};'
    await db_m.query_dict(sql, params=(datetime.now(), api_key_id), commit=True)
