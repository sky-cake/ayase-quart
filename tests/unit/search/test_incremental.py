import asyncio
import sqlite3
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from orjson import loads

# Avoid board validation against the configured archive at import time.
sys.modules.setdefault('ayase_quart.boards', SimpleNamespace(boards={'a': 'A'}, board_shortnames=['a'], board_objects=[]))

from ayase_quart.asagi_converter import selector_columns_map
from ayase_quart.cli import main, search_cli
from ayase_quart.db.sqlite import SqlitePlaceholderGen
from ayase_quart.posts import quotelinks
from ayase_quart.search import loader
from ayase_quart.search.post_metadata import unpack_metadata
from ayase_quart.search.providers.lnx import LnxSearch


class MemoryIndex(LnxSearch):
    """Use the LNX document format without opening an HTTP connection."""
    def __init__(self):
        self.posts = {}
        self.finalize = AsyncMock()
        self.close = AsyncMock()

    async def board_last_num(self, board):
        return max(self.posts, default=200)

    async def remove_posts(self, pk_ids):
        for num in list(self.posts):
            if self.posts[num]['pk'] in pk_ids:
                del self.posts[num]

    async def add_posts_bytes(self, posts):
        for doc in loads(posts):
            post = unpack_metadata(doc['data'][0], doc['comment'][0])
            post['pk'] = int(doc['pk'][0])
            assert post['num'] not in self.posts
            self.posts[post['num']] = post


@pytest.fixture
def archive(monkeypatch):
    db = sqlite3.connect(':memory:')
    db.execute(f"create table a ({', '.join(selector_columns_map.values())})")

    def append(num, thread, comment):
        sql = 'insert into a (doc_id, num, thread_num, comment, capcode, op) values (?, ?, ?, ?, ?, ?)'
        db.execute(sql, (num, num, thread, comment, 'N', int(num == thread)))

    async def query_tuple(sql, params=()):
        return db.execute(sql, params).fetchall()

    append(100, 100, 'first thread')
    append(101, 100, '>>100')
    append(200, 200, 'second thread')
    index = MemoryIndex()
    runner = SimpleNamespace(Phg=SqlitePlaceholderGen, length_method='length', query_tuple=query_tuple, close_db_pool=AsyncMock())
    monkeypatch.setattr(loader, 'db_q', runner)
    monkeypatch.setattr(search_cli, 'db_q', runner)
    monkeypatch.setattr(search_cli, 'get_index_search_provider', lambda: index)
    monkeypatch.setattr(sys, 'argv', ['ayaseq', 'search', 'load', 'incr', 'a'])
    monkeypatch.setattr(quotelinks, 'archive_conf', SimpleNamespace(comments_preescaped=False))
    yield append, index
    db.close()


def test_incr_refreshes_existing_replies_and_op(archive):
    append, index = archive
    append(201, 100, '>>100\n>>101')
    main()
    index.finalize.assert_awaited_once()
    assert set(index.posts) == {100, 101, 201}
    assert index.posts[100]['quotelinks'] == [101, 201]
    assert index.posts[101]['quotelinks'] == [201]

    append(202, 100, '>>101')
    main()
    assert index.posts[101]['quotelinks'] == [201, 202]


def test_incr_defers_concurrent_replies_without_skipping_threads(archive, monkeypatch):
    append, index = archive
    append(201, 100, '>>100')
    get_rows = loader.get_post_rows

    async def append_during_load(*args, **kwargs):
        # Thread 200 was absent from the list of changed threads. Including
        # 203 in this pass would prevent 202 from being discovered next time.
        append(202, 200, '>>200')
        append(203, 100, '>>100')
        return await get_rows(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(loader, 'get_post_rows', append_during_load)
        main()
    assert max(index.posts) == 201
    main()
    assert index.posts[200]['quotelinks'] == [202]
    assert index.posts[100]['quotelinks'] == [101, 201, 203]


def test_cron_waits_between_passes_and_propagates_failure(archive, monkeypatch):
    _, index = archive
    monkeypatch.setattr(sys, 'argv', [*sys.argv, '--cron', '60'])
    sleep = AsyncMock()
    monkeypatch.setattr(asyncio, 'sleep', sleep)
    index.finalize.side_effect = [None, RuntimeError('commit failed')]
    with pytest.raises(RuntimeError, match='commit failed'):
        main()
    sleep.assert_awaited_once_with(60)
    assert index.finalize.await_count == 2
    index.close.assert_awaited_once()
