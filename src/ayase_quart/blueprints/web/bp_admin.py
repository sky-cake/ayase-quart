from quart import Blueprint, flash, redirect, request, url_for
from html import escape

from ...asagi_converter import get_latest_ops_as_catalog
from ...boards import board_shortnames
from ...forms import APIKeyCreateForm, APIKeyEditForm, UserCreateForm, UserEditForm, CSRFForm
from ...media.sutra import annotate_media_availability
from ...moderation.api_key import (
    create_api_key,
    delete_api_key,
    get_all_api_keys,
    get_api_key_by_id,
    get_api_key_by_name,
    update_api_key
)
from ...moderation.auth_web import (
    current_web_usr,
    load_web_usr_data,
    login_web_usr_required,
    require_web_usr_is_active,
    require_web_usr_is_admin,
    web_usr_is_admin,
    web_usr_can_post_delete
)
from ...moderation.user import (
    create_user_if_not_exists,
    delete_user,
    edit_user,
    get_all_users,
    get_user_by_id,
    is_valid_creds,
    meets_active_admin_requirements
)
from ...posts.template_optimizer import render_catalog_card, wrap_post_t
from ...render import render_controller
from ...templates import (
    format_datetime_minute,
    template_api_keys_create,
    template_api_keys_delete,
    template_api_keys_edit,
    template_api_keys_index,
    template_api_keys_token,
    template_catalog,
    template_users_create,
    template_users_delete,
    template_users_edit,
    template_users_index,
    template_users_view
)
from ...security import get_csrf_input


bp = Blueprint('bp_web_admin', __name__)


@bp.get('/latest')
@login_web_usr_required
@load_web_usr_data
@require_web_usr_is_active
@web_usr_is_admin
@web_usr_can_post_delete
async def latest(is_admin: bool, can_post_delete: bool):
    catalog = await get_latest_ops_as_catalog(board_shortnames)
    csrf_input = get_csrf_input() if can_post_delete else None
    ops = [op for batch in catalog for op in batch['threads']]
    annotate_media_availability(ops)
    threads = ''.join(
        render_catalog_card(wrap_post_t(op), show_nuke_btn=can_post_delete, csrf_input=csrf_input)
        for op in ops
    )
    return await render_controller(
        template_catalog,
        threads=threads,
        title='Latest Threads',
        tab_title='Latest Threads',
        logged_in=True,
        is_admin=is_admin,
    )


def list_to_html_ul(items: list[str], klass=None) -> str:
    if not items:
        return ''
    klass = f'class={klass}' if klass else ''
    lis = ''.join(f'<li>{escape(item)}</li>' for item in items)
    return f"<ul {klass}>{lis}</ul>"


@bp.get('/api-keys')
@login_web_usr_required
@load_web_usr_data
@require_web_usr_is_active
@require_web_usr_is_admin
@web_usr_is_admin
async def api_keys_index(is_admin: bool):
    api_keys = await get_all_api_keys()
    ds = []
    for key in api_keys:
        d = {}
        d['Actions'] = f"""
            <a href="{url_for('bp_web_admin.api_keys_edit', api_key_id=key.api_key_id)}">Edit</a> |
            <a href="{url_for('bp_web_admin.api_keys_delete', api_key_id=key.api_key_id)}">Delete</a>
        """
        d['Name'] = key.name
        d['Is Admin'] = key.is_admin
        d['Permissions'] = list_to_html_ul(sorted([p.name for p in key.permissions] if key.permissions else []), klass='disc')
        d['Active'] = 'Yes' if key.is_active else 'No'
        d['Created By'] = key.created_by_username if key.created_by_username else ''
        d['Created At'] = format_datetime_minute(key.created_at)
        d['Last Used'] = format_datetime_minute(key.last_used_at)
        ds.append(d)

    return await render_controller(
        template_api_keys_index,
        api_keys=ds,
        is_admin=is_admin,
        title='API Keys',
        tab_title='API Keys',
        logged_in=True,
    )


@bp.get('/api-keys/create')
@bp.post('/api-keys/create')
@login_web_usr_required
@load_web_usr_data
@require_web_usr_is_active
@require_web_usr_is_admin
@web_usr_is_admin
async def api_keys_create(is_admin: bool):
    form: APIKeyCreateForm = await APIKeyCreateForm.create_form()

    if request.method == 'POST' and (await form.validate_on_submit()):
        if await get_api_key_by_name(form.name.data):
            await flash(f"API key '{form.name.data}' already exists.", 'warning')
        else:
            key, token = await create_api_key(
                form.name.data,
                form.permissions.data or set(),
                is_admin=form.is_admin.data,
                is_active=form.is_active.data,
                created_by_user_id=int(current_web_usr.auth_id),
            )
            return await render_controller(
                template_api_keys_token,
                api_key=key,
                token=token,
                is_admin=is_admin,
                title='API Key Created',
                tab_title='API Key Created',
                logged_in=True,
            )

    return await render_controller(
        template_api_keys_create,
        form=form,
        is_admin=is_admin,
        title='Create API Key',
        tab_title='Create API Key',
        logged_in=True,
    )


@bp.get('/api-keys/<int:api_key_id>/edit')
@bp.post('/api-keys/<int:api_key_id>/edit')
@login_web_usr_required
@load_web_usr_data
@require_web_usr_is_active
@require_web_usr_is_admin
@web_usr_is_admin
async def api_keys_edit(is_admin: bool, api_key_id: int):
    api_key = await get_api_key_by_id(api_key_id)
    if not api_key:
        await flash('That API key does not exist.')
        return redirect(url_for('bp_web_admin.api_keys_index'))

    form: APIKeyEditForm = await APIKeyEditForm.create_form()

    if request.method == 'POST' and (await form.validate_on_submit()):
        flash_msg, code = await update_api_key(
            api_key_id,
            form.permissions.data or set(),
            is_admin=form.is_admin.data,
            is_active=form.is_active.data,
        )
        await flash(flash_msg)
        return redirect(url_for('bp_web_admin.api_keys_edit', api_key_id=api_key_id))

    form.is_admin.data = api_key.is_admin
    form.permissions.data = [p.name for p in api_key.permissions]
    form.is_active.data = api_key.is_active
    return await render_controller(
        template_api_keys_edit,
        form=form,
        api_key=api_key,
        is_admin=is_admin,
        title='Edit API Key',
        tab_title='Edit API Key',
        logged_in=True,
    )


@bp.get('/api-keys/<int:api_key_id>/delete')
@bp.post('/api-keys/<int:api_key_id>/delete')
@login_web_usr_required
@load_web_usr_data
@require_web_usr_is_active
@require_web_usr_is_admin
@web_usr_is_admin
async def api_keys_delete(is_admin: bool, api_key_id: int):
    api_key = await get_api_key_by_id(api_key_id)
    if not api_key:
        await flash('That API key does not exist.')
        return redirect(url_for('bp_web_admin.api_keys_index'))

    form: CSRFForm = await CSRFForm.create_form()

    if request.method == 'POST' and (await form.validate_on_submit()):
        flash_msg, code = await delete_api_key(api_key_id)
        await flash(flash_msg)
        return redirect(url_for('bp_web_admin.api_keys_index'))

    return await render_controller(
        template_api_keys_delete,
        api_key=api_key,
        is_admin=is_admin,
        form=form,
        title='Delete API Key',
        tab_title='Delete API Key',
        logged_in=True,
    )


@bp.get('/users')
@login_web_usr_required
@load_web_usr_data
@require_web_usr_is_active
@require_web_usr_is_admin
@web_usr_is_admin
async def users_index(is_admin: bool):
    users = await get_all_users()
    ds = []
    for u in users:
        actions = [f'<a href="{url_for("bp_web_admin.users_edit", user_id=u.user_id)}">View</a>']

        if await meets_active_admin_requirements(u.user_id):
            actions.append(f'<a href="{url_for("bp_web_admin.users_delete", user_id=u.user_id)}">Delete</a>')
        else:
            actions.append(
                '<span class="disabled" aria-disabled="true" '
                'title="There must always be at least one active admin."><s>Delete</s></span>'
            )

        d = {}
        d['Actions'] = ' | '.join(actions)
        d['Username'] = u['username']
        d['Is Admin'] = u['is_admin']
        d['Permissions'] = list_to_html_ul(sorted([p.name for p in u['permissions']] if u['permissions'] else []), klass='disc')
        d['Active'] = 'Yes' if u['is_active'] else 'No'
        d['Notes'] = u['notes'] if u['notes'] else ''
        ds.append(d)

    # fields rendered in table() macro which escapes all columns by default
    return await render_controller(
        template_users_index,
        users=ds,
        is_admin=is_admin,
        title='Users',
        tab_title='Users',
        logged_in=True,
    )


@bp.get('/users/<int:user_id>')
@login_web_usr_required
@load_web_usr_data
@require_web_usr_is_active
@require_web_usr_is_admin
@web_usr_is_admin
async def users_view(is_admin: bool, user_id: str):
    user = await get_user_by_id(user_id)
    if not user:
        await flash('That user does not exist.')
        return redirect(url_for('bp_web_admin.users_index'))

    delete_allowed = await meets_active_admin_requirements(user_id)
    return await render_controller(
        template_users_view,
        user=user,
        delete_allowed=delete_allowed,
        is_admin=is_admin,
        title='Users',
        tab_title='Users',
        logged_in=True,
    )


@bp.get('/users/create')
@bp.post('/users/create')
@login_web_usr_required
@load_web_usr_data
@require_web_usr_is_active
@require_web_usr_is_admin
@web_usr_is_admin
async def users_create(is_admin: bool):
    form: UserCreateForm = await UserCreateForm.create_form()

    if request.method == 'POST' and (await form.validate_on_submit()):
        username = form.username.data
        password = form.password.data
        permissions = form.permissions.data
        target_is_admin = form.is_admin.data
        is_active = form.is_active.data
        notes = form.notes.data
        message = await create_user_if_not_exists(username, password, is_active, target_is_admin, permissions, notes)
        await flash(message)
        return redirect(url_for('bp_web_admin.users_index'))

    return await render_controller(
        template_users_create,
        form=form,
        title='Create User',
        tab_title='Create User',
        is_admin=is_admin,
        logged_in=True,
    )


@bp.get('/users/<int:user_id>/edit')
@bp.post('/users/<int:user_id>/edit')
@login_web_usr_required
@load_web_usr_data
@require_web_usr_is_active
@require_web_usr_is_admin
@web_usr_is_admin
async def users_edit(is_admin: bool, user_id: str):
    form: UserEditForm = await UserEditForm.create_form()

    user = await get_user_by_id(user_id)
    if not user:
        await flash('That user does not exist.')
        return redirect(url_for('bp_web_admin.users_index'))

    if request.method == 'POST' and (await form.validate_on_submit()):
        password_cur = form.password_cur.data

        if not (await is_valid_creds(user['username'], password_cur)):
            await flash('Bad credentials.')
            return redirect(url_for('bp_web_admin.users_edit', user_id=user_id))

        password_new = form.password_new.data
        target_is_admin = form.is_admin.data
        permissions = form.permissions.data
        is_active = form.is_active.data
        notes = form.notes.data

        flash_msg, code = await edit_user(user.get('user_id'), password=password_new, is_admin=target_is_admin, is_active=is_active, notes=notes, permissions=permissions)

        await flash(flash_msg)

        return redirect(url_for('bp_web_admin.users_edit', user_id=user_id))

    form.is_admin.data = user.is_admin
    form.permissions.data = [p.name for p in user.permissions]
    form.is_active.data = user.is_active
    form.notes.data = user.notes
    return await render_controller(
        template_users_edit,
        form=form,
        user=user,
        title='Edit User',
        tab_title='Edit User',
        is_admin=is_admin,
        logged_in=True,
    )


@bp.get('/users/<int:user_id>/delete')
@bp.post('/users/<int:user_id>/delete')
@login_web_usr_required
@load_web_usr_data
@require_web_usr_is_active
@require_web_usr_is_admin
@web_usr_is_admin
async def users_delete(is_admin: bool, user_id: str):
    user = await get_user_by_id(user_id)
    if not user:
        await flash('That user does not exist.')
        return redirect(url_for('bp_web_admin.users_index'))

    if not await meets_active_admin_requirements(user_id):
        await flash('User not deleted. There must always be at least one active admin.')
        return redirect(url_for('bp_web_admin.users_index'))

    form: CSRFForm = await CSRFForm.create_form()

    if request.method == 'POST' and (await form.validate_on_submit()):
        flash_msg, code = await delete_user(user_id)
        await flash(flash_msg)
        return redirect(url_for('bp_web_admin.users_index'))

    return await render_controller(
        template_users_delete,
        user=user,
        user_id=user_id,
        title='Delete User',
        tab_title='Delete User',
        is_admin=is_admin,
        form=form,
        logged_in=True,
    )
