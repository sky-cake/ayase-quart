from asyncio import gather
from quart import Blueprint, Response, abort, current_app, jsonify, request

from ...asagi_converter import (
    generate_catalog,
    generate_post,
    generate_posts,
    generate_thread,
    get_board_thread_quotelinks,
    get_counts_from_posts,
    get_op_thread_count
)
from ...boards import get_title
from ...configs import app_conf
from ...media.sutra import annotate_media_availability
from ...moderation import fc
from ...moderation.auth_web import (
     load_web_usr_data,
     web_usr_is_admin,
     web_usr_logged_in,
     web_usr_can_post_delete
 )
from ...search.pagination import get_total_pages, template_pagination_links
from ...posts.template_optimizer import (
     get_nuke_btn_t,
     get_posts_t_thread,
     render_catalog_card,
     render_wrapped_post_t,
     wrap_post_t
 )
from ...render import render_controller
from ...templates import (
     template_catalog,
     template_index,
     template_thread
 )
from ...perf import Perf
from ...utils.integers import is_uint
from ...utils.validation import validate_board_query_parameter
from ...moderation.report import generate_report_form
from ...security import inject_csrf_token_to_session, get_csrf_input


bp = Blueprint("bp_web_app", __name__)


@bp.get("/")
@load_web_usr_data
@web_usr_logged_in
@web_usr_is_admin
async def v_index(is_admin: bool, logged_in: bool):
    return await render_controller(
        template_index,
        logged_in=logged_in,
        is_admin=is_admin,
    )


@bp.route('/robots.txt')
async def robots():
    if app_conf.allow_robots:
        abort(404)
    content = 'User-agent: *\nDisallow: /'
    return Response(content, mimetype='text/plain')


@bp.route('/favicon.ico')
async def favicon():
    return await current_app.send_static_file('favicon.gif')


async def make_pagination_catalog(board: str, catalog: list[dict], page_num: int):
    op_thread_count = await get_op_thread_count(board)
    # op_thread_removed_count = await fc.get_op_thread_removed_count(board)
    # op_thread_count -= op_thread_removed_count

    catalog_pages = int(op_thread_count / 15) + 1  # we grab 150 threads per catalog page

    catalog_page_thread_count = 0
    for c in catalog:
        catalog_page_thread_count += len(c['threads'])

    info = f'Displaying <b>{catalog_page_thread_count:,}</b> threads. <b>{op_thread_count:,}</b> threads in total.'

    page_links = template_pagination_links(
        path=f'/{board}/catalog',
        params={'page': page_num},
        total_pages=get_total_pages(catalog_pages, 10),
    )

    return info, page_links


@bp.get("/<string:board>/catalog")
@validate_board_query_parameter
@inject_csrf_token_to_session
@load_web_usr_data
@web_usr_logged_in
@web_usr_is_admin
@web_usr_can_post_delete
async def v_catalog(board: str, is_admin: bool, logged_in: bool, can_post_delete: bool):
    p = Perf('catalog')
    catalog = await generate_catalog(board)
    p.check('query')

    # `nreplies` won't always be correct, but it does not effect paging
    catalog = [page | {'threads': (await fc.filter_reported_posts(page['threads'], is_authority=logged_in))} for page in catalog]
    p.check('filter_reported')

    pagination_info, pagination_links = await make_pagination_catalog(board, catalog, 0)
    p.check('paginate')

    csrf_input = get_csrf_input() if can_post_delete else None
    ops = [op for batch in catalog for op in batch['threads']]
    annotate_media_availability(ops)
    threads = ''.join(
        render_catalog_card(wrap_post_t(op), show_nuke_btn=can_post_delete, csrf_input=csrf_input)
        for op in ops
    )
    render = template_catalog.render(
        threads=threads,
        pagination_info=pagination_info,
        pagination_links=pagination_links,
        board=board,
        title=get_title(board),
        tab_title=f"/{board}/ Catalog",
        logged_in=logged_in,
        is_admin=is_admin,
    )
    p.check('render')
    p.emit()

    return render


@bp.get("/<string:board>/catalog/<int:page_num>")
@validate_board_query_parameter
@inject_csrf_token_to_session
@load_web_usr_data
@web_usr_logged_in
@web_usr_is_admin
@web_usr_can_post_delete
async def v_catalog_page(board: str, page_num: int, is_admin: bool, logged_in: bool, can_post_delete: bool):
    p = Perf('catalog page')
    catalog = await generate_catalog(board, page_num)
    p.check('query')

    # `nreplies` won't always be correct, but it does not effect paging
    catalog = [page | {'threads': (await fc.filter_reported_posts(page['threads'], is_authority=logged_in))} for page in catalog]
    p.check('filter_reported')

    pagination_info, pagination_links = await make_pagination_catalog(board, catalog, page_num)
    p.check('paginate')

    csrf_input = get_csrf_input() if can_post_delete else None
    ops = [op for batch in catalog for op in batch['threads']]
    annotate_media_availability(ops)
    threads = ''.join(
        render_catalog_card(wrap_post_t(op), show_nuke_btn=can_post_delete, csrf_input=csrf_input)
        for op in ops
    )
    render = template_catalog.render(
        threads=threads,
        pagination_info=pagination_info,
        pagination_links=pagination_links,
        board=board,
        title=get_title(board),
        tab_title=f"/{board}/ Catalog",
        logged_in=logged_in,
        is_admin=is_admin,
    )
    p.check('render')
    p.emit()

    return render


@bp.get("/<string:board>/thread/<int:thread_num>")
@validate_board_query_parameter
@inject_csrf_token_to_session
@load_web_usr_data
@web_usr_logged_in
@web_usr_is_admin
@web_usr_can_post_delete
async def v_thread(board: str, thread_num: int, is_admin: bool, logged_in: bool, can_post_delete: bool):
    p = Perf('thread')
    # use the existing json app function to grab the data
    post_2_quotelinks, thread_dict = await generate_thread(board, thread_num)
    p.check('queries')

    all_posts = thread_dict['posts']
    posts = await fc.filter_reported_posts(all_posts, is_authority=logged_in)
    p.check('filter_reported')

    if not posts or posts[0]['op'] != 1:
        abort(404)

    if can_post_delete:
        csrf_input = get_csrf_input()
        for post in posts:
            post['t_nuke'] = get_nuke_btn_t(post, csrf_input)
    p.check('nuke_btns')

    # TODO: only count manually if we can't get the counts from the side tables
    nreplies, nimages = get_counts_from_posts(posts)

    p.check('validate')

    if len(posts) < len(all_posts):
        visible_nums = {post['num'] for post in posts}
        post_2_quotelinks = {
            num: [reply_num for reply_num in replies if reply_num in visible_nums]
            for num, replies in post_2_quotelinks.items()
            if num in visible_nums
        }

    posts_t = get_posts_t_thread(posts, post_2_quotelinks)
    p.check('posts_t')

    title = f"/{board}/ #{thread_num}"

    render = template_thread.render(
        posts_t=posts_t,
        nreplies=nreplies,
        nimages=nimages,
        board=board,
        thread_num=thread_num,
        tab_title=title,
        logged_in=logged_in,
        is_admin=is_admin,
        report_form_t=generate_report_form(),
    )
    p.check('rendered')
    p.emit()
    return render


@bp.get("/<string:board>/post/<int:post_id>")
@validate_board_query_parameter
async def v_post(board: str, post_id: int):
    """Called by the client to generate posts not on the page - e.g. when viewing search results.
    """
    p = Perf('post')
    post_2_quotelinks, post = await generate_post(board, post_id)
    p.check('query')

    if not post:
        return {}

    is_removed = await fc.is_post_removed(post.board_shortname, post.num)
    p.check('is_post_removed')
    if is_removed:
        return {}

    thread_qls = await get_board_thread_quotelinks(board, (post['thread_num'],), sort=True)
    quotelinks = thread_qls.get(post_id, [])
    p.check('quotelinks')

    html_content = render_wrapped_post_t(wrap_post_t(post | dict(quotelinks=quotelinks)))

    p.check('render')
    p.emit()
    return jsonify(html_content=html_content, thread_num=post['thread_num'], quotelinks=quotelinks)


@bp.get("/<string:board>/posts")
@validate_board_query_parameter
async def v_posts(board: str):
    p = Perf('posts')
    num_limit = 100

    raw_nums = (request.args.get('nums') or '').split(',')
    capped = len(raw_nums) > num_limit

    nums = [int(n) for n in raw_nums[:num_limit] if is_uint(n)]
    p.check('parse nums')

    if not nums:
        return jsonify(posts=[], missing=[], capped=False)

    (posts, missing), removed_nums = await gather(
        generate_posts(board, nums),
        fc.get_posts_removed(board, nums),
    )
    p.check('query + get_posts_removed')

    out_posts = []
    thread_nums = tuple({post['thread_num'] for post in posts})
    ql_lookup = await get_board_thread_quotelinks(board, thread_nums, sort=True) if posts else {}
    p.check('quotelinks')

    for post in posts:
        if post['num'] in removed_nums:
            missing.append(post['num'])
            continue
        quotelinks = ql_lookup.get(post['num'], [])
        html_content = render_wrapped_post_t(wrap_post_t(post | dict(quotelinks=quotelinks)))
        out_posts.append(dict(num=post['num'], thread_num=post['thread_num'], html_content=html_content, quotelinks=quotelinks))
    p.check('rendered')

    p.emit()
    return jsonify(posts=out_posts, missing=missing, capped=capped)
