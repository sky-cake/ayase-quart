import errno
import os
import shutil

from .asagi_converter import generate_post
from .posts.template_optimizer import render_wrapped_post_t, wrap_post_t
from .media.filesystem import get_fs_path, MediaType


async def generate_post_html(board: str, num: int) -> str:
    post_2_quotelinks, post = await generate_post(board, num)
    if not post:
        return 'Error fetching post.'
    post_t = wrap_post_t(post | dict(quotelinks={}))
    return render_wrapped_post_t(post_t)


def post_files_hide(post: dict) -> tuple[bool]:
    return (
        _post_files_hide(post, MediaType.full_media),
        _post_files_hide(post, MediaType.thumbnail),
    )


def post_files_delete(post: dict) -> list[str]:
    return [
        _post_files_delete(post, MediaType.full_media),
        _post_files_delete(post, MediaType.thumbnail),
    ]


def delete_all_post_files(post: dict) -> tuple[int, int]:
    """Attempt every media path and return the numbers of files deleted and failed."""
    deleted = 0
    failed = 0
    for media_type in (MediaType.full_media, MediaType.thumbnail):
        for hidden in (False, True):
            try:
                if path := get_fs_path(post, media_type, hidden=hidden):
                    os.remove(path)
                    deleted += 1
            except FileNotFoundError:
                pass
            except OSError:
                failed += 1
    return deleted, failed


def post_files_show(post: dict) -> tuple[bool]:
    return (
        _post_files_show(post, MediaType.full_media),
        _post_files_show(post, MediaType.thumbnail),
    )


def _move_file(src: str, dst: str) -> None:
    """`os.replace` fails with `EXDEV` when src and dst are on different filesystems"""
    try:
        os.replace(src, dst)
    except OSError as e:
        if e.errno != errno.EXDEV:
            raise
        # https://docs.python.org/3/library/shutil.html#shutil.copy2
        shutil.copy2(src, dst)
        os.remove(src)


def _post_files_hide(post: dict, media_type: MediaType) -> bool:
    """accessible path -> hidden path"""
    src = get_fs_path(post, media_type)
    if src and os.path.isfile(src):
        dst = get_fs_path(post, media_type, hidden=True)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        _move_file(src, dst)
        return True
    return False


def _post_files_show(post: dict, media_type: MediaType) -> bool:
    """hidden path -> accessible path"""
    src = get_fs_path(post, media_type, hidden=True)
    if src and os.path.isfile(src):
        dst = get_fs_path(post, media_type)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        _move_file(src, dst)
        return True
    return False


def _post_files_delete(post: dict, media_type: MediaType) -> str:
    label = 'full media' if media_type is MediaType.full_media else 'thumbnail'

    # already hidden?
    src = get_fs_path(post, media_type, hidden=True)
    if not src or not os.path.isfile(src):
        # still there?
        src = get_fs_path(post, media_type)

    if not src:
        return f'No media to delete.'

    if os.path.isfile(src):
        try:
            os.remove(src)
            return f'Deleted {label}.'
        except OSError as e:
            return f'An error arose when deleting {label} ({e}).'

    return f'{label.capitalize()} not found on disk.'
