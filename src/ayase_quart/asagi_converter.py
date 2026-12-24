import asyncio
import html
import json
from collections import defaultdict
from functools import cache
from itertools import batched
from textwrap import dedent

from async_lru import alru_cache
from coredis.exceptions import RedisError

from .configs import stats_conf
from .db import db_q
from .db.redis import get_redis
from .posts.capcodes import Capcode
from .posts.comments import html_comment, html_title
from .posts.quotelinks import (
    extract_quotelinks,
    get_quotelink_lookup,
    get_quotelink_lookup_raw
)
from .enums import DbType
from .utils.validation import validate_board, validate_boards
from .db.base_db import BasePlaceHolderGen


# these comments state the API field names, and descriptions, if applicable
# see the API docs for more info
# https://github.com/4chan/4chan-API/blob/master/pages/Threads.md
selector_columns = (
    'doc_id',
    'num', # `no` - The numeric post ID
    'thread_num', # an archiver construct. The OP post ID.
    'op', # whether or not the post is the thread op (1 == yes, 0 == no)
    'ts_unix', # `time` - UNIX timestamp the post was created
    'ts_expired', # an archiver construct. Could also be `archvied_on` - UNIX timestamp the post was archived
    'preview_orig', # an archiver construct. Thumbnail name, e.g. 1696291733998594s.jpg (an added 's')
    'preview_w', # `tn_w` - Thumbnail image width dimension
    'preview_h', # `tn_h` - Thumbnail image height dimension
    'media_filename', # `filename` - Filename as it appeared on the poster's device, e.g. IMG_3697.jpg
    'media_w', # `w` - Image width dimension
    'media_h', # `h` - Image height dimension
    'media_size', # `fsize` - Size of uploaded file in bytes
    'media_hash', # `md5` - 24 character, packed base64 MD5 hash of file
    'media_orig', # an archiver construct. Full media name, e.g. 1696291733998594.jpg
    'spoiler', # `spoiler` - If the image was spoilered or not
    'deleted', # `filedeleted` - if post had attachment and attachment is deleted
    'capcode', # `capcode` - The capcode identifier for a post
    'name', # `name` - Name user posted with. Defaults to Anonymous
    'trip', # `trip` - the user's tripcode, in format: !tripcode or !!securetripcode
    'title', # `sub` - OP Subject text
    'comment', # `com` - Comment (HTML escaped)
    'sticky', # `sticky`- If the thread is being pinned to the top of the page
    'locked', # `closed` - if the thread is closed to replies
    'poster_hash', # an archiver construct
    'poster_country', # country - Poster's ISO 3166-1 alpha-2 country code, https://en.wikipedia.org/wiki/ISO_3166-1_alpha-2
    'exif', # an archiver construct
    'board_shortname', # board acronym
    # 'tim', # `tim` - Unix timestamp + microtime that an image was uploaded. AQ does not use this.
)

# map aliases of cols in board table, back to real board table names
selector_columns_map = {
    'doc_id':           'doc_id',
    'num':              'num',
    'thread_num':       'thread_num',
    'op':               'op',
    'ts_unix' :         'timestamp',
    'ts_expired':       'timestamp_expired',
    'preview_orig':     'preview_orig',
    'preview_w':        'preview_w',
    'preview_h':        'preview_h',
    'media_filename':   'media_filename',
    'media_w':          'media_w',
    'media_h':          'media_h',
    'media_size':       'media_size',
    'media_hash':       'media_hash',
    'media_orig':       'media_orig',
    'spoiler':          'spoiler',
    'deleted':          'deleted',
    'capcode':          'capcode',
    'name':             'name',
    'trip':             'trip',
    'title':            'title',
    'comment':          'comment',
    'sticky':           'sticky',
    'locked':           'locked',
    'poster_hash':      'poster_hash',
    'poster_country':   'poster_country',
    'exif':             'exif',
}


post_has_file_keys = ('tim', 'ext', 'md5')
def post_has_file(post: dict) -> bool:
    return all(post.get(k) for k in post_has_file_keys)


def get_asagi_preview_orig(post: dict) -> str|None:
    if post_has_file(post):
        return f"{post.get('tim')}s.jpg"


def get_asagi_media_orig(post: dict) -> str|None:
    if post_has_file(post):
        return f"{post.get('tim')}{post.get('ext')}"


def get_asagi_defaults_from_post(post: dict) -> dict:
    return {
            # 'doc_id': post.get('doc_id'), # autoincremented
            'media_id': post.get('media_id', 0),
            'poster_ip': post.get('poster_ip', '0'),
            'num': post.get('num', 0), # this is 'no' in Ritual and had to be changed
            'subnum': post.get('subnum', 0),
            'thread_num': post.get('thread_num'),
            'op': post.get('op', 0),
            'timestamp': post.get('time', 0),
            'timestamp_expired': post.get('archived_on', 0),
            'preview_orig': get_asagi_preview_orig(post),
            'preview_w': post.get('preview_w', 0),
            'preview_h': post.get('preview_h', 0),
            'media_filename': post.get('media_filename'),
            'media_w': post.get('media_w', 0),
            'media_h': post.get('media_h', 0),
            'media_size': post.get('media_size', 0),
            'media_hash': post.get('media_hash'),
            'media_orig': get_asagi_media_orig(post),
            'spoiler': post.get('spoiler', 0),
            'deleted': post.get('filedeleted', 0),
            'capcode': post.get('capcode', 'N'),
            'email': post.get('email'),
            'name': html.unescape(post.get('name')) if post.get('name') else None,
            'trip': post.get('trip'),
            'title': html.unescape(post.get('sub')) if post.get('sub') else None,
            'comment': post.get('com', None),
            'delpass': post.get('delpass'),
            'sticky': post.get('sticky', 0),
            'locked': post.get('closed', 0),
            'poster_hash': post.get('id'),
            'poster_country': post.get('country_name'),
            'exif': json.dumps({'uniqueIps': int(post.get('unique_ips'))}) if post.get('unique_ips') else None,
        }


@cache
def get_selector(board: str) -> str:
    """Remember to update `selector_columns` variable above when you modify these selectors.
    """
    selector = f"""
    select
    doc_id,
    num,
    `{board}`.thread_num,
    op as op,
    timestamp as ts_unix,
    timestamp_expired as ts_expired,
    preview_orig,
    preview_w,
    preview_h,
    media_filename,
    media_w,
    media_h,
    media_size,
    `{board}`.media_hash,
    media_orig,
    spoiler,
    deleted,
    capcode,
    name,
    trip,
    coalesce(title, '') as title,
    coalesce(comment, '') as comment,
    `{board}`.sticky,
    `{board}`.locked,
    poster_hash,
    poster_country,
    exif,
    '{board}' as board_shortname
    """

    return dedent(selector)


# Temporary, needs testing before removing old get_posts_filtered
# TODO: transfer all of this (validate_and_generate_params, search_posts) to search/providers/sql.py
LIKE_ESCAPE = "escape '!'"


def escape_like_value(field_val: str) -> str:
    return field_val.replace('!', '!!').replace('%', '!%').replace('_', '!_')


def get_like_pattern(field_val: str) -> str:
    if '"' not in field_val:
        pattern = '%'.join(escape_like_value(word) for word in field_val.split())
        return f'%{pattern}%'
    if field_val.startswith('"') and field_val.endswith('"') and '"' not in field_val[1:-1]:
        field_val = field_val[1:-1]
    return f'%{escape_like_value(field_val)}%'


def get_like_or_empty(field_val: str | None) -> str:
    return f'%{escape_like_value(field_val)}%' if field_val else ''


def validate_and_generate_params(form_data: dict, phg1: BasePlaceHolderGen) -> tuple[str, list]:
    params = []
    where_parts = []

    if title_comment := form_data.get('title_comment'):
        pattern = get_like_pattern(title_comment)
        where_parts.append(f'(title like {phg1()} {LIKE_ESCAPE} or comment like {phg1()} {LIKE_ESCAPE})')
        params.extend([pattern, pattern])

    for field, column in (
        ('title', 'title'),
        ('comment', 'comment'),
        ('media_filename', 'media_filename'),
    ):
        if field_val := form_data.get(field):
            where_parts.append(f'{column} like {phg1()} {LIKE_ESCAPE}')
            params.append(get_like_pattern(field_val))

    for field, condition in (
        ('media_hash', 'media_hash ='),
        ('date_before', 'timestamp <='),
        ('date_after', 'timestamp >='),
    ):
        if field_val := form_data.get(field):
            where_parts.append(f'{condition} {phg1()}')
            params.append(field_val)

    for field, condition in (
        ('has_no_file', 'media_filename is null'),
        ('has_file', 'media_filename is not null'),
        ('is_op', 'op = 1'),
        ('is_not_op', 'op = 0'),
        ('is_deleted', 'deleted = 1'),
        ('is_not_deleted', 'deleted = 0'),
        ('is_sticky', 'sticky = 1'),
        ('is_not_sticky', 'sticky = 0'),
    ):
        if form_data.get(field):
            where_parts.append(condition)

    for field, column, operator_field in (
        ('width', 'media_w', 'wop'),
        ('height', 'media_h', 'hop'),
    ):
        if (field_val := form_data.get(field)) and field_val != 0:
            where_parts.append(f'{column} {form_data[operator_field]} {phg1()}')
            params.append(field_val)

    if (capcode := form_data.get('capcode')) and capcode != Capcode.any.value:
        where_parts.append(f'capcode = {phg1()}')
        params.append(capcode)

    if num := form_data.get('num'):
        where_parts.append(f'num = {phg1()}')
        params.append(num)

    if isinstance(thread_nums := form_data.get('thread_nums'), (list, tuple)) and thread_nums:
        where_parts.append(f'thread_num in ({phg1.size(thread_nums)})')
        params.extend(thread_nums)

    where_fragment = ' and '.join(where_parts)
    return where_fragment, params


def get_offset(page_num: int, hits_per_page: int) -> str:
    return f'offset {page_num * hits_per_page}' if page_num > 0 and hits_per_page > 0 else ''


def get_facet_filter_parts(form_data: dict, phg: BasePlaceHolderGen) -> tuple[str, list[str]]:
    conditions = []
    params = []

    if op_title := get_like_or_empty(form_data.get('op_title')):
        conditions.append(f'title like {phg()} {LIKE_ESCAPE}')
        params.append(op_title)

    if op_comment := get_like_or_empty(form_data.get('op_comment')):
        conditions.append(f'comment like {phg()} {LIKE_ESCAPE}')
        params.append(op_comment)

    if op_title_comment := get_like_or_empty(form_data.get('op_title_comment')):
        conditions.append(f'(title like {phg()} {LIKE_ESCAPE} or comment like {phg()} {LIKE_ESCAPE})')
        params.extend([op_title_comment, op_title_comment])

    return ' and '.join(conditions), params


def get_facet_where(board: str, where_query: str, form_data: dict, phg: BasePlaceHolderGen) -> tuple[str, list[str]]:
    condition, params = get_facet_filter_parts(form_data, phg)
    if not condition:
        return '', []

    pre = ' and' if where_query else ' where '
    return f'''{pre} thread_num in (select thread_num from `{board}` where op = 1 and {condition})''', params


def get_board_2_nums_where(board: str, where_query: str, form_data: dict, phg: BasePlaceHolderGen) -> tuple[str, list]:
    board_2_nums = form_data.get('board_2_nums')

    pre = ' and' if where_query else ' where '

    if board_2_nums and (nums := board_2_nums[board]):
        if not isinstance(nums, set):
            raise TypeError(type(nums), nums)

        return f'''{pre} num in ({phg.size(nums)})''', list(nums)

    return '', []


def get_board_specific_where_clause(board: str, where_query: str, form_data: dict, phg: BasePlaceHolderGen) -> tuple[str, list]:
    """Additional where filters MUST come after `where_query` for Postgresql param counting.
    Returns the extended where clause and any extra params the caller must append to its own params."""
    where_query += get_tl_where(where_query, form_data)
    where_query += get_cl_where(where_query, form_data)

    facet_where, facet_params = get_facet_where(board, where_query, form_data, phg)
    where_query += facet_where

    board_2_nums_where, board_2_nums_params = get_board_2_nums_where(board, where_query, form_data, phg)
    where_query += board_2_nums_where

    return where_query, facet_params + board_2_nums_params


is_counter_db = 'counter' in db_q.Phg.__slots__
async def get_total_hits(form_data: dict, boards: list[str], max_hits: int, where_query: str, phg1: BasePlaceHolderGen, params: list):
    query_tuple_calls = []
    for board in boards:

        phg2 = db_q.Phg(start=phg1.counter) if hasattr(phg1, 'counter') else db_q.Phg()

        board_where_query, extra_params = get_board_specific_where_clause(board, where_query, form_data, phg2)
        board_params = params + extra_params

        sql = f"""
        select count(*)
        from `{board}`
        {board_where_query}
        ;"""

        query_tuple_calls.append(db_q.query_tuple(sql, params=tuple(board_params) if board_params else None))

    total_hits_per_board = await asyncio.gather(*query_tuple_calls)

    # what did we find across all board?
    total_hits = min(sum(n[0][0] for n in total_hits_per_board), max_hits)

    return total_hits, total_hits_per_board


def get_tl_where(where_query: str, form_data: dict) -> str:
    tl = form_data.get('tl')
    if tl:
        operator = form_data['tlop']
        pre = ' and' if where_query else ' where '
        return f'''{pre} {db_q.length_method}(title) {operator} {int(tl)}'''
    return ''


def get_cl_where(where_query: str, form_data: dict) -> str:
    cl = form_data.get('cl')
    if cl:
        operator = form_data['clop']
        pre = ' and' if where_query else ' where '
        return f'''{pre} {db_q.length_method}(comment) {operator} {int(cl)}'''
    return ''


def intersect_form_data(boards: list[str], form_data: dict) -> tuple[list[str], dict]:
    """
    We may avoid queries if form data contradicts itself.
    We perform such checks here.
    """
    board_2_nums: dict[str, set[int]] = form_data.get('board_2_nums', dict())

    # boards intersection
    if board_2_nums:
        boards = [b for b in boards if b in board_2_nums]

        for board in list(board_2_nums):
            if board not in boards:
                board_2_nums.pop(board)

        # just assign this and don't worry about possible states
        form_data['board_2_nums'] = board_2_nums

        if not boards or not board_2_nums:
            return None, None

    # consolidate nums - no more 'num' field in form_data
    if form_data.get('num') and board_2_nums:
        num = form_data.pop('num')
        for board in boards:
            nums = board_2_nums[board]
            if not isinstance(nums, set):
                raise TypeError(type(nums), nums)
            nums.add(num)

    return boards, form_data


async def search_posts(form_data: dict, max_hits: int) -> tuple[list[dict], int]:
    boards: list[str] | str = form_data.pop('boards')

    if not boards:
        return [], 0

    if boards and isinstance(boards, str):
        boards = [boards]

    if not isinstance(boards, list):
        raise TypeError(boards)

    boards, form_data = intersect_form_data(boards, form_data)
    if (not boards) or (form_data is None):
        return [], 0

    validate_boards(boards)

    # some extra validation since these variables are embedded into sql strings
    order_by: str = dict(asc='asc', desc='desc').get(form_data.get('order_by', 'desc'), 'desc')
    hits_per_page: int = int(form_data['hits_per_page'])
    page_num: int = int(form_data['page'])

    if max_hits and (page_num * hits_per_page > max_hits):
        page_num = int(max_hits / hits_per_page)

    phg1 = db_q.Phg()
    where_filters, params = validate_and_generate_params(form_data, phg1)
    where_query = f'where {where_filters}' if where_filters else ''

    offset = get_offset(page_num - 1, hits_per_page)

    total_hits, total_hits_per_board = await get_total_hits(form_data, boards, max_hits, where_query, phg1, params)

    if not total_hits:
        return [], 0

    # we only want <hits_per_page> in each search page's results
    hits_per_board_to_query: dict[str, int] = {}

    prev_page_hits = 0

    hits_for_this_page = 0
    for i, board in enumerate(boards):
        board_hits: int = total_hits_per_board[i][0][0]
        if not board_hits:
            continue

        # offset
        recs = board_hits - ((page_num - 1) * hits_per_page)
        if page_num > 1 and hits_per_page and (recs < prev_page_hits):
            prev_page_hits += board_hits
            continue
        prev_page_hits += board_hits

        if not hits_per_board_to_query or (hits_for_this_page < hits_per_page):
            hits_per_board_to_query[board] = min(hits_per_page - hits_for_this_page, board_hits)
            hits_for_this_page += hits_per_board_to_query[board]
        else:
            break

    if not hits_for_this_page or not hits_per_board_to_query:
        return [], 0

    calls = []
    for board in hits_per_board_to_query.keys():
        phg2 = db_q.Phg(start=phg1.counter) if hasattr(phg1, 'counter') else db_q.Phg()

        board_where_query, extra_params = get_board_specific_where_clause(board, where_query, form_data, phg2)
        board_params = params + extra_params

        sql = f"""
            {get_selector(board)}
            from `{board}`
            {board_where_query}
            order by ts_unix {order_by}
            limit {hits_per_board_to_query[board]}
            {offset}
        """

        calls.append(db_q.query_dict(sql, params=tuple(board_params) if board_params else None))

    board_posts = await asyncio.gather(*calls)

    if not board_posts:
        return [], 0

    posts = []

    # board_posts = [[post, post], ...] for each board, there is 1 sub-list
    for board_post in board_posts:
        posts.extend(board_post)

    board_quotelinks = await get_board_2_ql_lookup(posts)

    for post in posts:
        post['quotelinks'] = sorted(board_quotelinks.get(post['board_shortname'], {}).get(post['num'], set()))

    return posts, total_hits


def get_qls_and_posts(rows: list[dict], gather_qls: bool=True) -> tuple[dict, list]:
    post_2_quotelinks = defaultdict(list)
    posts = []
    for row in rows:
        row['comment'] = html_comment(row['comment'], row['thread_num'], row['board_shortname'])

        if gather_qls:
            row_quotelinks = extract_quotelinks(row['comment'])
            for row_quotelink in row_quotelinks:
                post_2_quotelinks[row_quotelink].append(row['num'])

        if row['title']:
            row['title'] = html.escape(row['title'])

        posts.append(row)

    return post_2_quotelinks, posts


async def get_board_2_ql_lookup(posts: list[dict]) -> dict[str, dict[int, list[int]]]:
    board_thread_nums = defaultdict(set)
    for post in posts:
        board_thread_nums[post['board_shortname']].add(post['thread_num'])

    board_thread_nums = [(board, tuple(thread_nums)) for board, thread_nums in board_thread_nums.items()]

    board_qls = await asyncio.gather(*(
        get_board_thread_quotelinks(board, thread_nums)
        for board, thread_nums in board_thread_nums
    ))

    return {board: ql_lookup for (board, _thread_nums), ql_lookup in zip(board_thread_nums, board_qls)}


async def get_board_thread_quotelinks(board: str, thread_nums: tuple[int], sort: bool=False):
    sql = f'''
        select num, comment
        from `{board}`
        where comment is not null
        and thread_num in ({db_q.Phg().size(thread_nums)})
    '''
    rows = await db_q.query_dict(sql, params=thread_nums)
    ql_lookup = get_quotelink_lookup(rows)
    if sort:
        for quotelinks in ql_lookup.values():
            quotelinks.sort()
    return ql_lookup


@alru_cache(ttl=60*2)
async def get_op_thread_count(board: str) -> int:
    rows = await db_q.query_tuple(f'select count(*) from `{board}_threads`;')
    return rows[0][0]


async def get_page_threads_normal(board: str, post_count: int, page_num: int=1) -> list[dict]:
    sql = f'''
    select thread_num, nreplies, nimages
    from `{board}_threads`
    order by time_bump desc limit {post_count}
    {get_offset(page_num - 1, post_count)};
    '''
    return await db_q.query_dict(sql)


async def get_page_threads_deferred(board: str, post_count: int, page_num: int=1) -> list[dict]:
    sql = f'''
    with thread_nums as (
        select thread_num from `{board}_threads`
        order by time_bump desc limit {post_count}
        {get_offset(page_num - 1, post_count)}
    ) select thread_num, nreplies, nimages
    from thread_nums
    left join `{board}_threads` using(thread_num);
    '''
    return await db_q.query_dict(sql)


get_page_threads = get_page_threads_deferred if db_q.db_type == DbType.mysql else get_page_threads_normal


async def generate_index(board: str, page_num: int=1):
    """
    - Generates the board index.
    - The index shows the OP and its 3 latest comments, if any.
    - The returned titles and comments are html escaped.

    Returns the dict:

    ```
    {'threads': [
        {'posts': [{OP1}, {reply1}, {reply2}, ...]},
        {'posts': [{OP2}, {reply1}, {reply2}, ...]},
    ]}
    ```

    OPs have these extra fields added to them:
        - nreplies: int
        - nimages: int
        # - omitted_posts: int (to be implemented)
        # - omitted_images: int (to be implemented)
    """
    index_post_count = 10
    if not (threads := await get_page_threads(board, index_post_count, page_num)):
        return {'threads': []}, {}

    phg_size = db_q.Phg().size(threads)

    op_query = f'''
    {get_selector(board)}
    from `{board}`
    where
        op = 1
        and thread_num in ({phg_size})
    '''

    replies_query = f'''
    with latest_replies as (
        select
            num as reply_num,
            row_number() over (
                partition by `{board}`.thread_num order by `{board}`.num desc
            ) as reply_number
        from `{board}`
        where
            op = 0
            and thread_num in ({phg_size})
    )
    {get_selector(board)}
    from latest_replies
    left join `{board}` on
        latest_replies.reply_num = `{board}`.num
    where latest_replies.reply_number <= 3
    order by num asc
    '''

    thread_nums = tuple(t['thread_num'] for t in threads)
    thread_nums_d = {t['thread_num']:t for t in threads}

    ops, replies, ql_lookup = await asyncio.gather(
        db_q.query_dict(op_query, params=thread_nums),
        db_q.query_dict(replies_query, params=thread_nums),
        get_board_thread_quotelinks(board, thread_nums)
    )

    for reply in replies:
        reply['title'] = html_title(reply['title'])
        reply['comment'] = html_comment(reply['comment'], reply['thread_num'], board)

    thread_posts = defaultdict(list)
    for op in ops:
        thread_num = op['num']
        op['title'] = html_title(op['title'])
        op['comment'] = html_comment(op['comment'], thread_num, board)

        op.update(thread_nums_d[thread_num])
        thread_posts[thread_num].append(op)

    for reply in replies:
        thread_posts[reply['thread_num']].append(reply)

    threads = {
        'threads': [
            {'posts': thread_posts[thread['thread_num']]}
            for thread in threads
        ]
    }
    return threads, ql_lookup


def get_counts_from_posts(posts: list[dict]) -> tuple[int]:
    """Returns (nreplies, nimages)"""
    l = len(posts)
    nreplies = l - 1 if l else 0
    nimages = sum(1 for p in posts if p['media_filename'])
    return nreplies, nimages


async def generate_catalog(board: str, page_num: int=1, html_output: bool=True):
    """
    - Generates the catalog structure.
    - Returns html escaped titles and comments, unless html_output=False in which case the raw database values are returned.
    """
    catalog_post_count = 150
    if not (rows := await get_page_threads(board, catalog_post_count, page_num)):
        return []

    threads = {row['thread_num']: (row['nreplies'], row['nimages']) for row in rows}

    posts_query = f'''
        {get_selector(board)}
    from `{board}`
    where op = 1
    and thread_num in ({db_q.Phg().size(threads)})
    order by thread_num desc
    '''
    posts = await db_q.query_dict(posts_query, params=tuple(threads.keys()))
    if not posts:
        return []

    if html_output:
        for post in posts:
            post['title'] = html_title(post['title'])
            post['comment'] = html_comment(post['comment'], post['thread_num'], board)

    batch_size = 15
    return [
        {
            "page": i,
            'threads': [{
                    **post,
                    'quotelinks': [],
                    'nreplies': (thread:=threads[post['num']])[0],
                    'nimages': thread[1]
                }
                for post in batch
            ]
        }
        for i, batch in
        enumerate(batched(posts, batch_size))
    ]


async def generate_thread(board: str, thread_num: int, html_output: bool=True) -> tuple[dict]:
    """Generates a thread.

    The post tuple is tuple[1]:
    ```
        {'posts': [{...}, {...}, {...}, ...]},
    ```

    OPs have these extra fields added to them compared to comments:
        - nreplies: int
        - nimages: int

    With html_output=False the raw database values for title and comment
    are returned instead of html escaped ones.
    """

    thread_query = f'''
        select
            nreplies,
            nimages
        from `{board}_threads`
        where thread_num = {db_q.Phg()()}
    ;'''

    posts_query = f'''
        {get_selector(board)}
        from `{board}`
        where thread_num = {db_q.Phg()()}
        order by num asc
    ;'''
    threads_details, posts = await asyncio.gather(
        db_q.query_dict(thread_query, params=(thread_num,)),
        db_q.query_dict(posts_query, params=(thread_num,)),
    )
    if not threads_details or not posts:
        return {}, {'posts': []}

    # post_2_quotelinks, posts = get_qls_and_posts(posts)
    post_2_quotelinks = get_quotelink_lookup_raw(posts)
    for post in posts:
        if not (comment := post['comment']):
            continue

        if html_output:
            post['title'] = html_title(post['title'])
            post['comment'] = html_comment(comment, thread_num, board)

    posts[0].update(threads_details[0])
    results = {'posts': posts}

    return post_2_quotelinks, results


async def generate_post(board: str, post_id: int) -> tuple[dict]:
    """Returns {thread_num: 123, comment: 'hello', ...} with quotelinks"""

    sql = f"""
        {get_selector(board)}
        from `{board}`
        where num = {db_q.Phg()()}
    ;"""
    posts = await db_q.query_dict(sql, params=(post_id,))

    if not posts:
        return None, None

    # escapes title and comment for us
    post_2_quotelinks, posts = get_qls_and_posts(posts)
    return post_2_quotelinks, posts[0]


async def generate_posts(board: str, nums: list[int]) -> tuple[list[dict], list[int]]:
    if not nums:
        return [], []

    placeholders = db_q.Phg().size(nums)
    sql = f"""
        {get_selector(board)}
        from `{board}`
        where num in ({placeholders})
    ;"""
    found_posts = await db_q.query_dict(sql, params=tuple(nums))

    found_nums = {post['num'] for post in found_posts}
    missing = [num for num in nums if num not in found_nums]

    # escapes title and comment
    _, posts = get_qls_and_posts(found_posts, gather_qls=False)
    posts.sort(key=lambda post: post['num'])

    return posts, missing


async def get_post(board: str, post_id: int) -> dict:
    """Returns {thread_num: 123, comment: 'hello', ...} without quotelinks"""

    sql = f"""
        {get_selector(board)}
        from `{board}`
        where num = {db_q.Phg()()}
    ;"""
    posts = await db_q.query_dict(sql, params=(post_id,))

    if not posts:
        return dict()

    return posts[0]


async def get_post_with_doc_id(board: str, post_id: int) -> dict:
    """Returns {thread_num: 123, comment: 'hello', ...} without quotelinks"""

    sql = f"""
        {get_selector(board)}
        from `{board}`
        where num = {db_q.Phg()()}
    ;"""
    posts = await db_q.query_dict(sql, params=(post_id,))

    if not posts:
        return dict()

    return posts[0]


async def copy_post_to_deleted_table(post: dict) -> bool:
    board = post['board_shortname']

    post_for_insert = {selector_columns_map[k]: v for k, v in post.items() if k in selector_columns_map}
    post_for_insert = post_for_insert | {'media_id': 0, 'poster_ip': '0', 'subnum': post.get('subnum', 0)}
    del post_for_insert['doc_id']

    phg = db_q.Phg()

    sql_cols = ','.join(post_for_insert)
    sql_values = phg.size(post_for_insert)
    sql = f"""insert into `{board}_deleted` ({sql_cols}) values ({sql_values});"""

    values = list(post_for_insert.values())

    try:
        await db_q.query_dict(sql, params=values, commit=True)
    except Exception:
        return False
    return True


async def delete_board_table_post(board: str, num: int) -> None:
    if not num:
        return

    sql = f"""delete from `{board}` where num = {db_q.Phg()()};"""
    await db_q.query_dict(sql, params=(int(num),), commit=True)


async def get_deleted_ops_by_board(board: str) -> list[int]:
    """Returns op post nums marked as deleted by upstream imageboard staff."""

    sql = f"""select num from `{board}` where deleted = 1 and op = 1"""
    rows = await db_q.query_tuple(sql)
    if not rows:
        return []
    return [(row[0], row[1]) for row in rows]


async def get_deleted_non_ops_by_board(board: str) -> list[int]:
    """Returns non-op post nums marked as deleted by upstream imageboard staff."""

    sql = f"""select num from `{board}` where deleted = 1 and op = 0;"""
    rows = await db_q.query_tuple(sql)
    if not rows:
        return []
    return [(row[0], row[1]) for row in rows]


async def is_post_op(board: str, num: int) -> bool:

    sql = f"""select num, op from `{board}` where num = {db_q.Phg()()}"""
    rows = await db_q.query_tuple(sql, params=[num])
    if not rows:
        return False
    return rows[0][1]


STATS_CACHE_SECONDS = 60 * 60 * 24
stats_redis_lock = asyncio.Lock()


@alru_cache(ttl=STATS_CACHE_SECONDS)
async def _get_post_counts_per_month_by_board(board: str):
    validate_board(board)
    match db_q.db_type:
        case DbType.mysql:
            month_sql = "date_format(date_add('1970-01-01 00:00:00', interval `timestamp` second), '%Y-%m')"
            table = f'`{board}`'
        case DbType.postgres:
            month_sql = """to_char(to_timestamp("timestamp") at time zone 'UTC', 'YYYY-MM')"""
            table = f'"{board}"'
        case _:
            month_sql = "strftime('%Y-%m', `timestamp`, 'unixepoch')"
            table = f'`{board}`'

    rows = await db_q.query_dict(
        f"""
        select
            {month_sql} as year_month,
            min(num) as min_post_num,
            max(num) as max_post_num,
            count(*) as post_count
        from {table}
        group by 1
        order by 1
        ;"""
    )
    counts = []
    for row in rows:
        if row['year_month'] is None:
            continue
        span = row['max_post_num'] - row['min_post_num'] + 1
        fraction = min(row['post_count'] / span, 1.0) if span > 1 else None
        counts.append(dict(row, board=board, fraction=fraction))
    return counts


async def get_post_counts_per_month_by_board(board: str) -> str:
    redis = None
    if stats_conf.redis:
        redis = get_redis(stats_conf.redis_db)
        key = f'post_counts_{board}'
        try:
            async with stats_redis_lock, redis:
                # Old coverage values were cached without an expiration.
                if await redis.ttl(key) >= 0:
                    if cached := await redis.get(key):
                        return cached
        except (RedisError, RuntimeError):
            redis = None

    post_counts = json.dumps(await _get_post_counts_per_month_by_board(board))
    if redis is not None:
        try:
            async with stats_redis_lock, redis:
                await redis.set(key, post_counts, ex=STATS_CACHE_SECONDS)
        except (RedisError, RuntimeError):
            pass
    return post_counts


async def get_latest_ops_as_catalog(boards: list[str]):
    if not boards:
        return [{'page': 1, 'threads': []}]

    board_queries = '\nunion all\n'.join(
        f"""
        select * from (
            {get_selector(board)},
            {i} as board_order
            from `{board}`
            where op = 1
            order by num desc
            limit 1
        ) as t{i}"""
        for i, board in enumerate(boards)
    )

    latest_ops = await db_q.query_dict(f"""
        select *
        from (
            {board_queries}
        ) as latest_ops
        order by board_order, num desc;
    """)

    return [{
        "page": 1,
        'threads': [
            {k: v for k, v in thread.items() if k != 'board_order'} | dict(nreplies='?', nimages='?', quotelinks={})
            for thread in latest_ops
        ],
    }]


async def get_board_2_nums_from_board_2_filenames(board_2_filenames: dict[str, list[str]]) -> dict[str, tuple[int]]:
    sql_calls = [
        db_q.query_tuple(f"""select num from `{board}` where media_orig in ({db_q.Phg().size(filenames)})""", params=filenames)
        for board, filenames in board_2_filenames.items()
        if filenames
    ]
    rows = await asyncio.gather(*sql_calls) if sql_calls else None

    if not rows and not any(rows):
        return {}

    board_2_nums = dict()
    for board, row in zip(board_2_filenames, rows):
        if row:
            board_2_nums[board] = row[0]
    return board_2_nums


async def get_pk_and_media_orig(board: str, page: int, per_page: int):
    sql = f'select doc_id, media_orig from `{board}` where media_orig is not null order by doc_id limit {int(per_page)} offset {int(page)}'
    rows = await db_q.query_tuple(sql)
    return rows


async def get_pk_and_media_orig_count(board: str) -> int:
    sql = f'select count(*) from `{board}` where media_orig is not null'
    rows = await db_q.query_tuple(sql)
    return int(rows[0][0])
