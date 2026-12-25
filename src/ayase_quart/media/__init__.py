from functools import cache
from urllib.parse import quote_plus

from .filesystem import get_media_splits, MediaType
from .sutra import is_media_archived
from ..configs import media_conf
from ..search import BEST_SEARCH_ENDPOINT


@cache
def ext_is_image(ext: str) -> bool:
    return ext in ('jpg', 'jpeg', 'png', 'bmp', 'webp') # gifs not included

@cache
def ext_is_video(ext: str) -> bool:
    return ext in ('webm', 'mp4')

@cache
def board_has_image(board: str) -> bool:
    return (media_conf.serve_all_board_media or board in media_conf.boards_with_image) and media_conf.image_uri

@cache
def board_has_thumb(board: str) -> bool:
    return (media_conf.serve_all_board_media or board in media_conf.boards_with_thumb) and media_conf.thumb_uri

@cache
def get_image_baseuri(board: str) -> str:
    return media_conf.image_uri.format(board=board)

@cache
def get_thumb_baseuri(board: str) -> str:
    return media_conf.thumb_uri.format(board=board)

@cache
def get_hash_search_baseuri(board: str) -> str:
    if not BEST_SEARCH_ENDPOINT:
        return ''
    return f'{BEST_SEARCH_ENDPOINT}?boards={board}&media_hash='


def get_image_full_uri(board: str, post: dict) -> str:
    if not board_has_image(board):
        return ''

    if not is_media_archived(post, 'full'):
        return ''

    if not (media_splits := get_media_splits(post, MediaType.full_media)):
        return ''

    return f'{get_image_baseuri(board)}/{media_splits}'


def get_thumb_full_uri(board: str, post: dict) -> str:
    if not board_has_thumb(board):
        return ''

    if not is_media_archived(post, 'thumb'):
        return ''

    if not (media_splits := get_media_splits(post, MediaType.thumbnail)):
        return ''

    return f'{get_thumb_baseuri(board)}/{media_splits}'


def get_hash_search_link(board: str, media_hash: str) -> str:
    if not BEST_SEARCH_ENDPOINT:
        return ''
    return f'<a href="{get_hash_search_baseuri(board)}{quote_plus(media_hash)}" target=_blank>View same media</a>'
