from ..configs import mod_conf
from ..db import db_m
from ..utils import make_src_path, read_file
from .filter_cache import BaseFilterCache, get_filter_cache
from .user import Permissions, create_user_if_not_exists


async def migrate_moderation():
    obsolete_permissions = """
        'archive_stats_view',
        'archive_latest_view',
        'archive_configs_view',
        'messages_view',
        'user_create',
        'user_read',
        'user_update',
        'user_delete',
        'report_update'
    """
    await db_m.query_dict(
        f"""
        delete from user_permissions
        where permission_name in ({obsolete_permissions})
        ;""",
        commit=True,
    )

    # admins will always have all permissions, so they don't need stored permission rows.
    await db_m.query_dict(
        """
        delete from user_permissions
        where user_id in (select user_id from users where is_admin=1)
        ;""",
        commit=True,
    )


async def init_moderation():
    moderation_scripts = ['users.sql', 'user_permissions.sql', 'api_keys.sql', 'api_key_permissions.sql', 'report_parent.sql', 'report_child.sql', 'message.sql', 'deleted_media.sql']
    for script in moderation_scripts:
        await db_m.run_script(read_file(make_src_path('moderation', 'sql', script)))

    await migrate_moderation()

    user_count = (await db_m.query_dict('select count(*) user_count from users'))[0].user_count
    if not user_count:
        admin_username = mod_conf.admin_user
        admin_password = mod_conf.admin_password

        await create_user_if_not_exists(admin_username, admin_password, True, True, set([p for p in Permissions]), notes=None)


fc: BaseFilterCache = get_filter_cache(mod_conf)
