import asyncio
from argparse import Namespace

from ..db import db_q

# Keep search imports at module scope
# with validate_boards_db enabled, the first import of boards calls asyncio.run()
# which could cause a runtime error due to nested event loops
from ..search.loader import incremental_index_single_thread, load_full
from ..search.providers import get_index_search_provider

from .lite_utils import get_confirm

async def search_index_cli(args: Namespace) -> None:
    cmd: str = args.cmd_2
    if not get_confirm(f'{cmd.title()} search index?'):
        return
    sp = get_index_search_provider()
    match cmd:
        case 'delete':
            await sp.posts_wipe()
            print('Index data wiped')
        case 'create':
            await sp.init_indexes()
            await sp.finalize()
            print('Indexes created')
        case 'reset':
            await sp.posts_wipe()
            await sp.init_indexes()
            await sp.finalize()
            print('Index data reset')
    await sp.close()

async def search_load_cli(args: Namespace) -> None:
    boards = args.boards
    match args.cmd_2:
        case 'full': await load_full(boards)
        case 'incr':
            cron = args.cron
            sp = get_index_search_provider()
            try:
                while True:
                    await incremental_index_single_thread(sp, boards)
                    if not cron:
                        break
                    await asyncio.sleep(cron)
            except Exception as e:
                print(e)
            finally:
                await asyncio.gather(sp.close(), db_q.close_db_pool())

async def search_cli(args: Namespace) -> None:
    match args.cmd_1:
        case 'index': await search_index_cli(args)
        case 'load': await search_load_cli(args)
