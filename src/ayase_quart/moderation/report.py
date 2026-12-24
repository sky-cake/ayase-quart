from datetime import datetime
from typing import Optional
from ..asagi_converter import copy_post_to_deleted_table, delete_board_table_post, get_post, get_selector
from ..configs import index_search_conf, mod_conf
from ..db import db_m, db_q
from ..enums import (
    ModStatus,
    PublicAccess,
    ReportAction,
    SubmitterCategory
)
from ..leafs import delete_all_post_files, post_files_delete, post_files_hide, post_files_show
from ..search.post_metadata import board_2_int, board_int_doc_id_2_pk
from ..search.providers import get_index_search_provider
from ..utils.validation import validate_board
from ..security import get_csrf_input
from .deleted_media import record_deleted_media
from . import fc
from .user import Permissions, User


category_options_html = '\n'.join(
    f"""
    <div class="settings_field">
        <input type="radio" id="{category.name}" name="submitter_category" value="{category.value}" required>
        <label for="{category.name}">{category.value}</label>
    </div>
    """
    for category in SubmitterCategory
)

def generate_report_form() -> str:
    """
    The csrf token needs validation. One function that offers this is `apply_csrf_validation_on_endpoint()`.
    """
    report_form_html = f"""
    <div id="modal_overlay" hidden>
        <div id="report_modal" class="form" hidden>
            <div class="modal_header">
                <div class="modal_title">Report</div>
            </div>
            <form id="report_form" action="" method="POST">
                {get_csrf_input()}
                <div class="settings_group">
                    <div class="settings_field">
                        <label>Category</label>
                    </div>
                    {category_options_html}
                </div>
                <div class="settings_group">
                    <div class="settings_field">
                        <label for="submitter_notes">Details</label>
                        <textarea id="submitter_notes" name="submitter_notes" cols="48" rows="8" maxlength="512" placeholder="Provide details about the issue."></textarea>
                    </div>
                </div>
                <div id="feedback_report"></div>
                <div class="modal_footer">
                    <button class="btn" type="submit">Submit</button>
                    <div id="report_close" class="btn">Cancel</div>
                </div>
            </form>
        </div>
    </div>
    """
    return report_form_html


async def get_report_count(
    report_parent_id: Optional[int] = None,
    board_shortnames: Optional[list[str]] = None,
    thread_num: Optional[int] = None,
    num: Optional[int] = None,
    is_op: Optional[bool] = None,
    public_access: Optional[PublicAccess] = None,
    mod_status: Optional[ModStatus] = None,
    submitter_category: Optional[SubmitterCategory] = None,
    created_at_gte: Optional[str] = None,
    created_at_lte: Optional[str] = None,
    number_of_reported_posts_only: bool=True,
    **kwargs,
) -> int:
    """
    - `number_of_reported_posts_only` True -> the number of reported posts.
    - `number_of_reported_posts_only` False -> the number of reports.
    - `kwargs` is just a convenience here, it gobbles up any extra, unused params for us.
    """
    phg = db_m.Phg()
    where = []
    params = []

    if public_access:
        where.append(f'public_access = {phg()}')
        params.append(public_access)
    if mod_status:
        where.append(f'mod_status = {phg()}')
        params.append(mod_status)
    if board_shortnames:
        if not isinstance(board_shortnames, list) or not isinstance(board_shortnames[0], str):
            raise TypeError('board_shortnames must be a list of strings')
        where.append(f'board_shortname in ({phg.size(board_shortnames)})')
        params.extend(board_shortnames)
    if report_parent_id:
        where.append(f'report_parent_id = {phg()}')
        params.append(report_parent_id)
    if num:
        where.append(f'num = {phg()}')
        params.append(num)
    if thread_num:
        where.append(f'thread_num = {phg()}')
        params.append(thread_num)
    if is_op:
        where.append('op = 1')
    if is_op is not None and not is_op:
        where.append('op != 1')

    where_child = []
    if submitter_category:
        where_child.append(f'submitter_category = {phg()}')
        params.append(submitter_category)
    if created_at_gte:
        where_child.append(f'created_at >= {phg()}')
        params.append(created_at_gte)
    if created_at_lte:
        where_child.append(f'created_at =< {phg()}')
        params.append(created_at_lte)

    sql_join = ''
    if not number_of_reported_posts_only:
        # get number of reports, not just reported post count
        sql_join = 'join report_child using (report_parent_id)'

    sql = f"""
        select
            count(*) as report_count
        from report_parent
            {sql_join}
    """
    if where:
        sql += ' where ' + ' and '.join(where)

    if where_child:
        w = ' and '.join(where_child)
        sql += f' and report_parent_id in ( select report_parent_id from report_child where {w})'

    if (reports := (await db_m.query_dict(sql, params=params))):
        return reports[0]['report_count']
    return 0


async def get_reports(
    report_parent_id: Optional[int] = None,
    board_shortnames: Optional[list[str]] = None,
    thread_num: Optional[int] = None,
    num: Optional[int] = None,
    is_op: Optional[bool] = None,
    public_access: Optional[PublicAccess] = None,
    mod_status: Optional[ModStatus] = None,
    submitter_category: Optional[SubmitterCategory] = None,
    created_at_gte: Optional[str] = None,
    created_at_lte: Optional[str] = None,
    page_num: int = 0,
    page_size: int = 20
) -> Optional[list[dict]] | int:

    phg = db_m.Phg()
    where = []
    params = []

    if public_access:
        where.append(f'rp.public_access = {phg()}')
        params.append(public_access)
    if mod_status:
        where.append(f'rp.mod_status = {phg()}')
        params.append(mod_status)
    if board_shortnames:
        if not isinstance(board_shortnames, list) or not isinstance(board_shortnames[0], str):
            raise TypeError('board_shortnames must be a list of strings')
        where.append(f'rp.board_shortname in ({phg.size(board_shortnames)})')
        params.extend(board_shortnames)
    if report_parent_id:
        where.append(f'rp.report_parent_id = {phg()}')
        params.append(report_parent_id)
    if num:
        where.append(f'rp.num = {phg()}')
        params.append(num)
    if submitter_category:
        where.append(f'rc.submitter_category = {phg()}')
        params.append(submitter_category)
    if thread_num:
        where.append(f'rp.thread_num = {phg()}')
        params.append(thread_num)
    if is_op:
        where.append('rp.op = 1')
    if is_op is not None and not is_op:
        where.append('rp.op != 1')
    if created_at_gte:
        where.append(f'rc.created_at >= {phg()}')
        params.append(created_at_gte)
    if created_at_lte:
        where.append(f'rc.created_at <= {phg()}')
        params.append(created_at_lte)

    sql = """
        select
            rp.report_parent_id,
            rp.board_shortname,
            rp.num,
            rp.thread_num,
            rp.public_access,
            rp.mod_status,
            rp.mod_notes,
            count(distinct submitter_ip) as ip_count,
            group_concat(rc.submitter_category, '||') as submitter_category,
            group_concat(rc.submitter_notes, '||') as submitter_notes
        from report_parent rp
            join report_child rc using (report_parent_id)
    """
    if where:
        sql += ' where ' + ' and '.join(where)

    sql += f"""
        group by 1,2,3,4,5,6,7
        order by rc.report_parent_id, max(rc.created_at) desc
        limit {phg()} offset {phg()}
    """
    params.extend([page_size, page_num * page_size])

    if (reports := await db_m.query_dict(sql, params=params)):
        return reports
    return []


async def get_report_by_id(report_parent_id: int) -> Optional[dict]:
    if (reports := await db_m.query_dict(f'select * from report_parent where report_parent_id={db_m.Phg()()};', params=(report_parent_id,))):
        return reports[0]


async def get_report_by_board(board: str) -> Optional[list[dict]]:
    if (reports := await db_m.query_dict(f'select * from report_parent where board_shortname={db_m.Phg()()};', params=(board,))):
        return reports


async def get_report_by_post_num(board: str, num: int) -> Optional[list[dict]]:
    phg = db_m.Phg()
    if (reports := await db_m.query_dict(f'select * from report_parent where board_shortname={phg()} and num={phg()};', params=(board, num,))):
        return reports


async def get_report_parent_id(board: str, num: int) -> Optional[int]:
    report_parent_id = None
    phg = db_m.Phg()
    sql = f'select report_parent_id from report_parent where board_shortname = {phg()} and num = {phg()};'
    rows = await db_m.query_dict(sql, params=[board, num])
    if rows:
        report_parent_id = rows[0]['report_parent_id']
    return report_parent_id


async def create_report(
    board: str,
    thread_num: int,
    num: int,
    op: int,
    submitter_ip: str,
    submitter_notes: str,
    submitter_category: str,
    mod_status: str,
    mod_notes: str = None
) -> int:
    now = datetime.now()
    public_access = PublicAccess.hidden if mod_conf.hide_post_if_reported else PublicAccess.visible

    report_parent_id = await get_report_parent_id(board, num)

    if not report_parent_id:
        params_parent = [board, num, thread_num, op, mod_status, public_access, mod_notes, now]
        sql = f"""
            insert into
            report_parent (board_shortname, num, thread_num, op, mod_status, public_access, mod_notes, last_updated_at)
            values ({db_m.Phg().size(params_parent)}) returning report_parent_id
        ;"""
        report_parent_id = (await db_m.query_dict(sql, params=params_parent, commit=True))[0]['report_parent_id']
        if not report_parent_id:
            raise ValueError(report_parent_id)

    params_child = [report_parent_id, submitter_ip, submitter_notes, submitter_category, now]
    sql = f"""
        insert or ignore into
            report_child (report_parent_id, submitter_ip, submitter_notes, submitter_category, created_at)
        values ({db_m.Phg().size(params_child)})
    ;"""
    await db_m.query_dict(sql, params=params_child, commit=True)

    return report_parent_id


async def edit_report_if_exists(report_parent_id: int, public_access: PublicAccess=None, mod_status: ModStatus=None, mod_notes: str=None) -> dict:
    if not (report := await get_report_by_id(report_parent_id)):
        return {}

    s = ''
    params = []

    phg = db_m.Phg()

    if public_access:
        s += f' public_access={phg()}, '
        params.append(public_access.value)
    if mod_status:
        s += f' mod_status={phg()}, '
        params.append(mod_status.value)
    if mod_notes is not None:
        s += f' mod_notes={phg()}, '
        params.append(mod_notes)

    if not s:
        return

    sql = f"""
        update report_parent
        set {s} last_updated_at={phg()}
        where report_parent_id={phg()}
    ;"""
    params = params + [datetime.now(), report_parent_id]
    await db_m.query_dict(sql, params=params, commit=True)
    return report


async def delete_report_if_exists(report_parent_id: int) -> dict:
    if not (report := await get_report_by_id(report_parent_id)):
        return {}

    # cascading will delete `report_child` records
    sql = f'delete from report_parent where report_parent_id={db_m.Phg()()};'
    await db_m.query_dict(sql, params=(report_parent_id,), commit=True)

    return report


async def delete_post_from_fts(board: str, post: dict, rows: list[dict] | None=None) -> bool:
    """
    - Assumes board was already validated.
    """
    if not index_search_conf.enabled:
        return False

    index_searcher = get_index_search_provider()
    board_int = board_2_int(board)

    if rows is None:
        rows = await db_q.query_dict(f"""select doc_id from `{board}` where num = {db_q.Phg()()}""", params=(post['num'],))

    pk_ids = [board_int_doc_id_2_pk(board_int, row['doc_id']) for row in rows]
    if not pk_ids:
        return False

    await index_searcher.remove_posts(pk_ids)
    return True


async def nuke_posts(
    current_usr: User,
    board: str,
    thread_num: int,
    posts: list[dict],
    target_str: str,
    copy_to_deleted: bool,
) -> tuple[str, int]:
    if not posts:
        return f'{target_str.capitalize()} is no longer in the archive.', 200

    msg = ''
    code = 200

    files_deleted = 0
    for post in posts:
        try:
            deleted, failed = delete_all_post_files(post)
        except Exception:
            msg += f' Could not finish deleting media files for post #{post["num"]}.'
            code = 500
        else:
            files_deleted += deleted
            if failed:
                msg += f' Could not delete {failed} media file(s) for post #{post["num"]}.'
                code = 500

    if files_deleted:
        msg += f' Deleted {files_deleted} media file(s) for {target_str}.'
    elif code == 200:
        msg += f' No media files found for {target_str}.'

    try:
        if await delete_post_from_fts(board, posts[0], rows=posts):
            msg += f' Removed {target_str} from the search index.'
        else:
            msg += ' Search index deletion skipped because indexing is disabled.'
    except Exception:
        msg += f' Could not remove {target_str} from the search index.'
        code = 500

    hashes_recorded = 0
    hashes_failed = 0
    posts_copied = 0
    for post in posts:
        if post.get('media_hash'):
            try:
                if await record_deleted_media(post, user_id=current_usr.audit_user_id):
                    hashes_recorded += 1
            except Exception:
                hashes_failed += 1

        if copy_to_deleted:
            try:
                if await copy_post_to_deleted_table(post):
                    posts_copied += 1
            except Exception:
                msg += f' An error occurred while copying post #{post["num"]} to `{board}_deleted`.'

    if hashes_recorded:
        msg += f' Recorded {hashes_recorded} deleted media hash(es).'
    if hashes_failed:
        msg += f' Could not record {hashes_failed} deleted media hash(es).'
    if copy_to_deleted:
        msg += f' Copied {posts_copied} of {len(posts)} post record(s) to `{board}_deleted`.'

    posts_deleted = 0
    # Delete each post number once even if it has multiple archive rows.
    for num in dict.fromkeys(post['num'] for post in posts):
        try:
            await delete_board_table_post(board, num)
        except Exception:
            msg += f' Could not delete post #{num} from the `{board}` table.'
            code = 500
        else:
            posts_deleted += 1

    msg += f' Deleted records for {posts_deleted} post(s) from the `{board}` table.'

    if any(post['op'] for post in posts):
        try:
            sql = f"""
                delete from `{board}_threads`
                where thread_num = {db_q.Phg()()} and not exists (
                    select 1 from `{board}` where thread_num = `{board}_threads`.thread_num
                )
            """
            await db_q.query_dict(sql, params=(thread_num,), commit=True)
            sql = f'select thread_num from `{board}_threads` where thread_num = {db_q.Phg()()}'
            thread_rows = await db_q.query_dict(sql, params=(thread_num,))
        except Exception:
            msg += f' Could not confirm cleanup of thread #{thread_num} in `{board}_threads`.'
            code = 500
        else:
            if thread_rows:
                msg += f' Thread #{thread_num} remains in `{board}_threads`.'
            else:
                msg += f' No record for thread #{thread_num} remains in `{board}_threads`.'

    return msg.strip(), code


async def nuke_thread(current_usr: User, board: str, op: dict, copy_to_deleted: bool=False) -> tuple[str, int]:
    """
    - Assumes board was already validated
    - Deletes all board table records and post media files in the thread
    - Deletes records from fts
    - Records the deleted media file hashes
    - Copies post records to the _deleted table if copy_to_deleted is enabled
    - Deletes the _threads table record when the thread is empty
    """
    thread_num = op['thread_num']
    sql = f"""
        {get_selector(board)}
        from `{board}` where thread_num = {db_q.Phg()()}
        order by op, num
    """
    posts = await db_q.query_dict(sql, params=(thread_num,))
    return await nuke_posts(current_usr, board, thread_num, posts, target_str=f'thread #{thread_num}', copy_to_deleted=copy_to_deleted)


async def nuke_post(current_usr: User, board: str, post: dict, copy_to_deleted: bool=False) -> tuple[str, int]:
    """
    - Assumes board was already validated
    - Expects the post to have already been fetched
    - Deletes the post's archive records, media files, and fts records
    - Records the deleted media file hashes
    - Copies post records to the _deleted table if copy_to_deleted is enabled
    - Deletes the _threads table record if the post was the OP and the thread is empty
    """
    return await nuke_posts(
        current_usr, board, post['thread_num'], [post], target_str=f'post #{post["num"]}', copy_to_deleted=copy_to_deleted
    )


async def nuke_entities(
    current_usr: User,
    board_shortname: str,
    num: int,
    report_parent_id: int | None=None,
    remove_thread: bool=False,
    copy_to_deleted: bool=False,
) -> tuple[str, int]:
    """
    Assumes board was already validated.

    Nukes a post or thread, then clears the report if report_parent_id was supplied.
    """
    if not current_usr.has_permissions([Permissions.post_delete]):
        return f'Need permissions for {Permissions.post_delete.name}', 401

    post = await get_post(board_shortname, num)
    if not post:
        flash_msg, code = 'Did not find post in asagi database.', 200
    elif remove_thread and post['op']:
        flash_msg, code = await nuke_thread(current_usr, board_shortname, post, copy_to_deleted=copy_to_deleted)
    else:
        flash_msg, code = await nuke_post(current_usr, board_shortname, post, copy_to_deleted=copy_to_deleted)

    if report_parent_id is not None:
        try:
            if code != 200 and await get_post(board_shortname, num):
                flash_msg += ' Report kept because the post is still in the archive.'
            elif report := await delete_report_if_exists(report_parent_id):
                flash_msg += ' Report deleted.'
                await fc.delete_post(report['board_shortname'], report['num'], report['op'])
            else:
                flash_msg += ' Report seems to already be deleted.'
        except Exception:
            flash_msg += ' Could not complete report cleanup.'
            code = 500

    return flash_msg, code


async def reports_action_routine(current_usr: User, report_parent_id: int, action: str, mod_notes: str=None) -> tuple[str, int]:

    report = await get_report_by_id(report_parent_id)
    if not report:
        return f'Could not find report with id {report_parent_id}.', 404

    flash_msg = ''

    validate_board(report.board_shortname)

    match action:
        case ReportAction.report_delete:
            if not current_usr.has_permissions([Permissions.report_delete]):
                return f'Need permissions for {Permissions.report_delete.name}', 401

            report = await delete_report_if_exists(report_parent_id)
            flash_msg = 'Report seems to already be deleted.'
            if report:
                await fc.delete_post(report['board_shortname'], report['num'], report['op'])
                flash_msg = 'Report deleted.'

        case ReportAction.post_delete:
            return await nuke_entities(current_usr, report['board_shortname'], report['num'], report_parent_id=report_parent_id, remove_thread=False, copy_to_deleted=True)

        case ReportAction.media_delete:
            if not current_usr.has_permissions([Permissions.media_delete]):
                return f'Need permissions for {Permissions.media_delete.name}', 401

            post = await get_post(report.board_shortname, report.num)
            if not post:
                return 'Could not find post.', 404
            flash_msg += ' ' + ' '.join(post_files_delete(post))

            if post.get('media_hash'):
                try:
                    recorded = await record_deleted_media(post, user_id=current_usr.audit_user_id)
                    flash_msg += ' Media hash recorded.' if recorded else ' Media hash already recorded.'
                except:
                    flash_msg += ' An error arose when recording the media hash.'

        case ReportAction.media_hide:
            if not current_usr.has_permissions([Permissions.media_hide]):
                return f'Need permissions for {Permissions.media_hide.name}', 401

            post = await get_post(report.board_shortname, report.num)
            if not post:
                return 'Could not find post.', 404
            full_hid, prev_hid = post_files_hide(post)
            flash_msg += ' Hid full media.' if full_hid else ' Did not hide full media.'
            flash_msg += ' Hid thumbnail.' if prev_hid else ' Did not hide thumbnail.'

        case ReportAction.media_show:
            if not current_usr.has_permissions([Permissions.media_show]):
                return f'Need permissions for {Permissions.media_show.name}', 401

            post = await get_post(report.board_shortname, report.num)
            if not post:
                return 'Could not find post.', 404
            full_sho, prev_sho = post_files_show(post)
            flash_msg += ' Showing full media.' if full_sho else ' Did not reveal full media.'
            flash_msg += ' Showing thumbnail.' if prev_sho else ' Did not reveal thumbnail.'

        case ReportAction.post_show:
            if not current_usr.has_permissions([Permissions.post_show]):
                return f'Need permissions for {Permissions.post_show.name}', 401

            report = await edit_report_if_exists(report_parent_id, public_access=PublicAccess.visible)
            if report:
                await fc.delete_post(report['board_shortname'], report['num'], report['op'])
            flash_msg = 'Post now publicly visible.'

            if mod_conf.hidden_images_path:
                post = await get_post(report.board_shortname, report.num)
                if not post:
                    return 'Could not find post.', 404
                full_sho, prev_sho = post_files_show(post)
                flash_msg += ' Showing full media.' if full_sho else ' Did not reveal full media.'
                flash_msg += ' Showing thumbnail.' if prev_sho else ' Did not reveal thumbnail.'

        case ReportAction.post_hide:
            if not current_usr.has_permissions([Permissions.post_hide]):
                return f'Need permissions for {Permissions.post_hide.name}', 401

            report = await edit_report_if_exists(report_parent_id, public_access=PublicAccess.hidden)
            if report:
                await fc.insert_post(report['board_shortname'], report['num'], report['op'])
            flash_msg = 'Post now publicly hidden.'

            if mod_conf.hidden_images_path:
                post = await get_post(report.board_shortname, report.num)
                if not post:
                    return 'Could not find post.', 404
                full_hid, prev_hid = post_files_hide(post)
                flash_msg += ' Hid full media.' if full_hid else ' Did not hide full media.'
                flash_msg += ' Hid thumbnail.' if prev_hid else ' Did not hide thumbnail.'

        case ReportAction.report_close:
            if not current_usr.has_permissions([Permissions.report_close]):
                return f'Need permissions for {Permissions.report_close.name}', 401

            report = await edit_report_if_exists(report_parent_id, mod_status=ModStatus.closed)
            flash_msg = 'Report moved to closed reports.'

        case ReportAction.report_open:
            if not current_usr.has_permissions([Permissions.report_open]):
                return f'Need permissions for {Permissions.report_open.name}', 401

            report = await edit_report_if_exists(report_parent_id, mod_status=ModStatus.open)
            flash_msg = 'Report moved to opened reports.'

        case ReportAction.report_save_notes:
            if not current_usr.has_permissions([Permissions.report_save_notes]):
                return f'Need permissions for {Permissions.report_save_notes.name}', 401

            # falsey mod_notes are valid
            await edit_report_if_exists(report_parent_id, mod_notes=mod_notes)
            flash_msg = 'Report had their moderation notes saved.'

        case _:
            return 'Unsupported action', 400

    return flash_msg.strip(), 200
