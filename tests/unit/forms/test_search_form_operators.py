import asyncio
import sys
import types

from quart import Quart

# `ayase_quart.boards` connects to the database at import time.
# stub out so `ayase_quart.forms` can be imported without a live database.
if 'ayase_quart.boards' not in sys.modules:
    boards_stub = types.ModuleType('ayase_quart.boards')
    boards_stub.boards = {'a': 'A', 'b': 'B'}
    boards_stub.board_shortnames = ['a', 'b']
    boards_stub.board_objects = []
    sys.modules['ayase_quart.boards'] = boards_stub

from ayase_quart.forms import SearchFormSQL, validate_search_form  # noqa: E402


async def validate_form(data: dict) -> SearchFormSQL:
    app = Quart(__name__)
    app.secret_key = 'test'
    async with app.app_context():
        form = SearchFormSQL(meta={'csrf': False}, data={'boards': 'a', **data})
        validate_search_form(form)
        return form


def test_invalid_operators_are_normalized_by_form_validation():
    form = asyncio.run(validate_form({
        'width': '100',
        'wop': '= 1 OR 1=1 --',
        'height': '200',
        'hop': '> 0; DROP TABLE posts',
        'tl': '10',
        'tlop': '= 0 OR 1=1',
        'cl': '5',
        'clop': '< 0; DROP TABLE posts',
    }))

    assert form.wop.data == '='
    assert form.hop.data == '='
    assert form.tlop.data == '='
    assert form.clop.data == '='


def test_missing_operators_are_normalized_by_form_validation():
    form = asyncio.run(validate_form({}))

    assert form.wop.data == '='
    assert form.hop.data == '='
    assert form.tlop.data == '='
    assert form.clop.data == '='
