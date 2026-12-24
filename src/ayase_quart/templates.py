from datetime import datetime
from jinja2 import Environment, select_autoescape, PackageLoader
from quart import get_flashed_messages, request, url_for
from functools import cache

from .boards import board_objects
from .configs import (
    REPO_PKG,
    app_conf,
    archive_conf,
    index_search_conf,
    mod_conf,
    site_conf,
    stats_conf,
    vanilla_search_conf,
)
from .configs.conf_loader import load_asset_hashes
from .moderation.auth_web import can_web_usr, can_web_usr_post_delete, current_web_usr
from .moderation.user import Permissions
from .search import BEST_SEARCH_ENDPOINT
from .utils.timestamps import ts_2_formatted

@cache
def get_integrity(filename: str) -> str:
    if asset_hash := load_asset_hashes().get(filename):
        return f'integrity="{asset_hash}"'
    return ''


def format_datetime_minute(value) -> str:
    if not value:
        return 'Never'
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return value
    return f'{value:%B} {value.day}, {value.year} {value:%H:%M}'


render_constants = dict(
    site_name=site_conf.name,
    enable_board_index_web_routes=app_conf.enable_board_index_web_routes,
    vanilla_search_enabled=vanilla_search_conf.enabled,
    index_search_enabled=index_search_conf.enabled,
    moderation_enabled=mod_conf.enabled,
    can_web_usr=can_web_usr,
    can_web_usr_post_delete=can_web_usr_post_delete,
    current_web_usr=current_web_usr,
    Permissions=Permissions,
    stats_enabled=stats_conf.enabled,
    endpoint=lambda: request.endpoint,
    url_for=url_for,
    get_flashed_messages=get_flashed_messages,
    get_integrity=get_integrity,
    format_datetime_minute=format_datetime_minute,
    format_ts=ts_2_formatted,
    board_objects=board_objects,
    board_objects_d={b['shortname']:b for b in board_objects},
    testing=app_conf.testing,
    canonical_host=archive_conf.canonical_host,
    canonical_name=archive_conf.canonical_name,
    post_menu_search_endpoint=BEST_SEARCH_ENDPOINT,
    post_menu_thread_path=archive_conf.thread_path,
    post_menu_post_path=archive_conf.post_path,
)

env = Environment(
    loader=PackageLoader(REPO_PKG),
    autoescape=select_autoescape(["html", "xml"]),
    auto_reload=app_conf.autoreload,
)
env.globals.update(render_constants)

# Cache templates
template_index = env.get_template("index.html")
template_board_index = env.get_template("board_index.html")
template_catalog = env.get_template("catalog.html")

template_about = env.get_template("about.html")

template_stats = env.get_template("stats.html")
template_login = env.get_template('login.html')
template_configs = env.get_template('configs.html')

template_error_message = env.get_template("error_message.html")

template_search_info = env.get_template('search/info.html')
template_search = env.get_template('search/search.html')

template_users_index = env.get_template('users/index.html')
template_users_view = env.get_template('users/view.html')
template_users_edit = env.get_template('users/edit.html')
template_users_delete = env.get_template('users/delete.html')
template_users_create = env.get_template('users/create.html')
template_users_profile = env.get_template('users/profile.html')

template_api_keys_index = env.get_template('api_keys/index.html')
template_api_keys_create = env.get_template('api_keys/create.html')
template_api_keys_edit = env.get_template('api_keys/edit.html')
template_api_keys_delete = env.get_template('api_keys/delete.html')
template_api_keys_token = env.get_template('api_keys/token.html')

template_reports_index = env.get_template('reports/index.html')
template_reports_view = env.get_template('reports/view.html')
template_reports_edit = env.get_template('reports/edit.html')


safe_env = Environment(
    loader=PackageLoader(REPO_PKG),
    auto_reload=app_conf.autoreload,
    trim_blocks=True,
    lstrip_blocks=True,
    keep_trailing_newline=True,
    autoescape=False,
)
safe_env.globals.update(render_constants)
template_thread = safe_env.get_template("thread.html")
