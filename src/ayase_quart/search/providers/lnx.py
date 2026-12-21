from typing import Any

import re
from orjson import dumps, loads

from ...configs import index_search_conf
from . import POST_PK, IndexSearchQuery, SearchIndexField, search_index_fields
from .baseprovider import BaseSearch

pk = POST_PK

# LNX's fuzzy query is the only path that provides prefix matching.
# Raising both thresholds disables edit-distance typo matching, leaving exact prefix matching.
PREFIX_ONLY_FUZZY_CONFIG = {
    'min_length_distance1': 1_000_000,
    'min_length_distance2': 1_000_000,
}


def sanitize_free_text(text: str) -> str:
    """
    - Avoid error responses from LNX, try to give the user some results.
    - Note: LNX 0.9.0 uses tantivy 0.18 https://docs.rs/tantivy/0.18.1/tantivy/query/struct.QueryParser.html
    """
    opt_in_lnx_chars = '+-"'
    opt_out_lnx_chars = ':`^{}()[]'

    # double quotes must balance
    if text.count('"') % 2 == 1:
        text = text.replace('"', ' ')

    text = ''.join(' ' if char in opt_out_lnx_chars else char for char in text)

    tokens = []
    for token in text.split():
        # allow a single + or - on the lhs of tokens, but remove multiples
        token = re.sub(r'^[+-]{2,}', '', token)

        # remove all lhs < and >
        token = token.lstrip('<>')

        if token:
            tokens.append(token)

    text = ' '.join(tokens).strip()
    text = text.lstrip('-')

    # need something to query aside from semantic chars
    lnx_char_count = sum(text.count(char) for char in opt_in_lnx_chars)
    if lnx_char_count >= len(text):
        return ''

    return text


def split_free_text_tokens(text: str) -> list[str]:
    tokens = []
    token = []
    in_quotes = False
    for char in text:
        if char == '"':
            in_quotes = not in_quotes
            token.append(char)
        elif char.isspace() and not in_quotes:
            if token:
                tokens.append(''.join(token))
                token = []
        else:
            token.append(char)
    if token:
        tokens.append(''.join(token))
    return tokens


def scope_free_text_to_field(fieldname: str, text: str) -> str:
    """Prefix every literal token in sanitized free text with an LNX field."""
    scoped = []
    has_literal = False
    for token in split_free_text_tokens(text):
        if token in ('AND', 'OR', 'NOT'):
            scoped.append(token)
            continue
        sign = ''
        if token[0] in '+-':
            sign = token[0]
            token = token[1:]
        if token:
            scoped.append(f'{sign}{fieldname}:{token}')
            has_literal = True

    return ' '.join(scoped) if has_literal else ''


def sanitize_filter_value(text: str) -> str:
    """Keep filter-field values as a single literal term, stripping LNX query syntax."""
    text = re.sub(r'[^A-Za-z0-9!+/=._-]', '', text)
    return text.lstrip('+-')


def get_text_queries(fieldnames: list[str], terms: str) -> list[dict]:
    terms = sanitize_free_text(terms)
    if not terms:
        return []
    tokens = split_free_text_tokens(terms)
    if not tokens:
        return []

    has_query_syntax = any(
        token in ('AND', 'OR', 'NOT') or token.startswith(('+', '-')) or '"' in token
        for token in tokens
    )
    if has_query_syntax:
        scoped = [scope_free_text_to_field(field, terms) for field in fieldnames]
        if not all(scoped):
            return []
        ctx = ' OR '.join(f'({s})' for s in scoped) if len(scoped) > 1 else scoped[0]
        return [{
            'occur': 'must',
            'normal': {
                'ctx': ctx,
            },
        }]

    return [
        {
            'occur': 'must',
            'fuzzy': {
                'ctx': token,
                'fields': fieldnames,
                **PREFIX_ONLY_FUZZY_CONFIG,
            },
        }
        for token in tokens
    ]


class LnxSearch(BaseSearch):
    def __init__(self, *arg, **kwargs):
        super().__init__(*arg, **kwargs)

    def _get_index_url(self, index: str):
        return f'{self.host}/indexes/{index}'

    async def _create_index(self, index: str):
        url = self.host + '/indexes'
        payload = {
            "override_if_exists": True,
            "index": {
                "name": index,
                "storage_type": "filesystem",
                'fields': {f.field: get_lnx_field(f) for f in search_index_fields},
                # https://github.com/miyachan/torako/blob/master/src/storage/search_lnx/posts.json
                # "fields": {
                #     "property1": {
                #         "type": "f64",
                #         "stored": True,
                #         "indexed": True,
                #         "multi": False,
                #         "fast": False
                #     }
                # },
                'search_fields': ['title', 'comment', 'media_filename'],
                "boost_fields": {},
                "max_concurrency": index_search_conf.lnx.max_concurrency,  # keep low for larger datasets in config.toml
                "reader_threads": index_search_conf.lnx.reader_threads,  # set to number of vcpus in config.toml
                "writer_threads": index_search_conf.lnx.writer_threads,  # set to number of vcpus in config.toml
                "writer_buffer": index_search_conf.lnx.writer_buffer,  # 256MB
                "set_conjunction_by_default": True,  # default AND instead of OR for queries
                "use_fast_fuzzy": False,  # standard fuzzy queries; fast-fuzzy requires an index rebuild
                "strip_stop_words": False,  # keep words like 'the' and 'with'
                "auto_commit": 0,
            },
        }
        resp = await self.client.post(url, data=dumps(payload))
        resp = loads(await resp.read())

        if resp['status'] != 200:
            print(resp)

        await self._commit_write(index)


    async def _index_clear(self, index: str):
        url = self._get_index_url(index) + '/documents/clear'
        resp = await self.client.delete(url)
        return loads(await resp.read())

    async def _index_delete(self, index: str):
        url = self._get_index_url(index)
        await self.client.delete(url)
        # return loads(await resp.read())

    async def _index_ready(self, index: str):
        return True

    async def _index_stats(self, index: str):
        url = self._get_index_url(index) + '/stats'
        resp = await self.client.get(url)
        return loads(await resp.read())

    async def _add_docs(self, index: str, docs: list[Any]):
        # await self._remove_docs(index, get_doc_pks(docs))
        url = self._get_index_url(index) + '/documents'
        docs = [
            {k: [str(v)] for k, v in downcast_fields(doc).items()}
            for doc in docs
        ]
        await self.client.post(url, data=dumps(docs))
        # await self._commit_write(index)
        # return loads(await resp.read())

    async def _add_docs_bytes(self, index: str, docs: bytes):
        url = self._get_index_url(index) + '/documents'
        await self.client.post(url, data=docs)

    async def _remove_docs(self, index: str, pk_ids: list[str]):
        if not pk_ids:
            return
        url = self._get_index_url(index) + '/documents'
        resp = await self.client.delete(url, data=dumps({pk: pk_ids}))
        resp = loads(await resp.read())
        await self._commit_write(index)
        return resp

    async def _commit_write(self, index: str):
        url = self._get_index_url(index) + '/commit'
        resp = await self.client.post(url)
        resp = loads(await resp.read())
        if resp['status'] != 200:
            print(resp) # this can be 400 if the index does not exist yet, which is not an issue here
        return resp

    async def _finalize(self, index: str):
        await self._commit_write(index)

    def _get_post_pack_fn(self):
        return pack_post

    async def _search_index(self, index: str, q: IndexSearchQuery):
        url = self._get_index_url(index) + '/search'

        query = self._query_builder(q)
        if not query:
            return [], 0

        payload = {
            'query': query,
            'limit': q.hits_per_page,
            'offset': 0 if q.page == 1 else (q.page - 1) * q.hits_per_page,
            'order_by': q.sort_by,
            'sort': q.sort,
        }
        resp = await self.client.post(url, data=dumps(payload))
        parsed = loads(await resp.read())

        if parsed['status'] != 200:
            print(parsed)

        parsed = parsed['data']
        if isinstance(parsed, str):
            raise ValueError(parsed)

        total = parsed.get('count', 0)
        hits = (_restore_result(r['doc']) for r in parsed['hits'])
        return hits, total

    def _query_builder(self, q: IndexSearchQuery):
        """
        Short circuits if a text field is reduced to an empty string during sanitization.
        """
        query = []
        if comment := q.comment:
            queries = get_text_queries(['comment'], comment)
            if not queries:
                return []
            query.extend(queries)

        if title := q.title:
            queries = get_text_queries(['title'], title)
            if not queries:
                return []
            query.extend(queries)

        if title_comment := q.title_comment:
            queries = get_text_queries(['title', 'comment'], title_comment)
            if not queries:
                return []
            query.extend(queries)

        if q.thread_nums:
            query.append(
                {
                    'occur': 'must',
                    'normal': {
                        'ctx': " OR ".join(f"thread_num:{int(thread_num)}" for thread_num in q.thread_nums),
                    },
                }
            )
        if q.boards:
            query.append(
                {
                    'occur': 'must',
                    'normal': {
                        'ctx': " OR ".join(f"board:{int(b)}" for b in q.boards),
                        # 'ctx': f'({" ".join(f"{b}" for b in q.boards)})',
                        # 'ctx': f" OR ".join(q.boards),
                        # 'ctx': f'board: IN [{" ".join(q.boards)}]',
                    },
                }
            )
        if q.board_2_nums:
            pair_strs = []
            for board, nums in q.board_2_nums.items():
                nums_str = ' OR '.join(f'num:{int(num)}' for num in nums)
                pair_str = f'(board:{int(board)}) AND ({nums_str})'
                pair_strs.append(pair_str)
            query.append(
                {
                    'occur': 'must',
                    'normal': {
                        'ctx': ' OR '.join(pair_strs),
                    },
                }
            )
        if q.board_2_thread_nums:
            pair_strs = []
            for board, thread_nums in q.board_2_thread_nums.items():
                nums_str = ' OR '.join(f'thread_num:{int(thread_num)}' for thread_num in thread_nums)
                pair_str = f'(board:{int(board)}) AND ({nums_str})'
                pair_strs.append(pair_str)
            query.append(
                {
                    'occur': 'must',
                    'normal': {
                        'ctx': ' OR '.join(pair_strs),
                    },
                }
            )
        if q.tl:
            operator = q.tlop if hasattr(q, 'tlop') and q.tlop else '='
            if operator == '=':
                ctx = f'title_length:{int(q.tl)}'
            else:
                ctx = f'title_length:{operator}{int(q.tl)}'
            query.append({
                'occur': 'must',
                'normal': {
                    'ctx': ctx,
                },
            })
        if q.cl:
            operator = q.clop if hasattr(q, 'clop') and q.clop else '='
            if operator == '=':
                ctx = f'comment_length:{int(q.cl)}'
            else:
                ctx = f'comment_length:{operator}{int(q.cl)}'
            query.append({
                'occur': 'must',
                'normal': {
                    'ctx': ctx,
                },
            })
        if q.before is not None:
            query.append(
                {
                    'occur': 'must',
                    'normal': {
                        'ctx': f'timestamp:<{int(q.before)}',
                    },
                }
            )
        if q.after is not None:
            query.append(
                {
                    'occur': 'must',
                    'normal': {
                        'ctx': f'timestamp:>{int(q.after)}',
                    },
                }
            )
        if q.nums:
            query.append(
                {
                    'occur': 'must',
                    'normal': {
                        'ctx': " OR ".join(f"num:{int(num)}" for num in q.nums),
                    },
                }
            )
        if q.num is not None and not q.nums:
            query.append(
                {
                    'occur': 'must',
                    'normal': {
                        'ctx': f'num:{int(q.num)}',
                    },
                }
            )
        if q.op is not None:
            query.append(
                {
                    'occur': 'must',
                    'normal': {
                        'ctx': f'op:{int(q.op)}',
                    },
                }
            )
        if q.deleted is not None:
            query.append(
                {
                    'occur': 'must',
                    'normal': {
                        'ctx': f'deleted:{int(q.deleted)}',
                    },
                }
            )
        if q.sticky is not None:
            query.append(
                {
                    'occur': 'must',
                    'normal': {
                        'ctx': f'sticky:{int(q.sticky)}',
                    },
                }
            )
        if q.capcode is not None:
            query.append(
                {
                    'occur': 'must',
                    'normal': {
                        'ctx': f'capcode:{int(q.capcode)}',
                    },
                }
            )
        if (q.has_file is not None) or (q.has_no_file is not None):
            query.append(
                {
                    'occur': 'mustnot' if q.has_file or (not q.has_no_file) else 'must',
                    'normal': {
                        'ctx': 'media_filename:None',
                        # 'ctx': f'{"" if q.has_file else "-"}(media_filename:None)',
                    },
                }
            )
        if q.media_hash is not None:
            media_hash = sanitize_filter_value(q.media_hash)
            if not media_hash:
                return []

            query.append(
                {
                    'occur': 'must',
                    'normal': {
                        'ctx': f'media_hash:{media_hash}',
                    },
                }
            )

        if q.media_filename:
            queries = get_text_queries(['media_filename'], q.media_filename)
            if not queries:
                return []
            query.extend(queries)

        if q.trip is not None:
            trip = sanitize_filter_value(q.trip)
            if not trip:
                return []

            query.append(
                {
                    'occur': 'must',
                    'normal': {
                        'ctx': f'trip:{trip}',
                    },
                }
            )
        if q.width: # anything not 0
            operator = q.wop if hasattr(q, 'wop') and q.wop else '='
            if operator == '=':
                ctx = f'media_w:{int(q.width)}'
            else:
                ctx = f'media_w:{operator}{int(q.width)}'
            query.append(
                {
                    'occur': 'must',
                    'normal': {
                        'ctx': ctx,
                    },
                }
            )
        if q.height: # anything not 0
            operator = q.hop if hasattr(q, 'hop') and q.hop else '='
            if operator == '=':
                ctx = f'media_h:{int(q.height)}'
            else:
                ctx = f'media_h:{operator}{int(q.height)}'
            query.append(
                {
                    'occur': 'must',
                    'normal': {
                        'ctx': ctx,
                    },
                }
            )
        return query


def get_lnx_field(field: SearchIndexField):
    ftype = _get_field_type(field)
    lnx_field = {
        'type': ftype,
        'stored': field.field in ('comment', 'data'),
    }
    not_text = ftype not in ('string', 'text')
    filt_sort = any((field.filterable, field.sortable))
    if not_text and filt_sort:
        lnx_field['indexed'] = True
        lnx_field['fast'] = False
    if field.sortable:
        lnx_field['fast'] = True
    return lnx_field


def _get_field_type(field: SearchIndexField):
    if field.searchable:
        return 'text'
    elif field.field_type is str:
        return 'string'
    elif field.field_type is int:
        return 'u64'
    elif field.field_type is float:
        return 'f64'
    elif field.field_type is bool:
        return 'u64'


def _restore_result(doc: dict):
    if doc['comment'] == '':
        doc['comment'] = None
    return doc
    # return {'comment': doc['comment'], **loads(doc['data'])}


def pack_post(post: dict) -> dict:
    post = downcast_fields(post)
    return {k: [str(v)] for k, v in post.items()}


# bool_fields = ('op', 'deleted', 'sticky',)
bool_fields = tuple(f.field for f in search_index_fields if f.field_type is bool)
# str_fields = ('comment', 'title', 'media_filename', 'media_hash')
str_fields = tuple(f.field for f in search_index_fields if f.field_type is str)
do_not_downcast_str_fields = ('media_filename',)
def downcast_fields(post: dict):
    for field in bool_fields:
        post[field] = int(bool(post[field]))
    for field in str_fields:
        if post[field] is None and field not in do_not_downcast_str_fields:
            post[field] = ''
    return post
