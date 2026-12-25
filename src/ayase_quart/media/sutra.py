import sqlite3
from itertools import batched

from ..configs import media_conf
from ..enums import MediaFP


# Sutra filenames replace base64 characters that are unsafe on filesystems.
SUTRA_TRANSLATE_TABLE = str.maketrans({'+': '-', '/': '_'})

SCANNER_QUERY_BATCH_SIZE = 500


def sutra_scanner_enabled() -> bool:
    return media_conf.media_fp == MediaFP.sutra and bool(media_conf.scanner_db_path)


def translate_media_hash(media_hash: str) -> str:
    return media_hash.translate(SUTRA_TRANSLATE_TABLE)


def _full_media_ext(post: dict) -> str:
    return post.get('media_orig', '').rsplit('.', 1)[-1].lower()


def annotate_media_availability(posts: list[dict]) -> None:
    """Mark each post with whether its full media and thumbnail exist in the Sutra scanner DB."""
    if not sutra_scanner_enabled():
        for post in posts:
            post['media_full_archived'] = True
            post['media_thumb_archived'] = True
        return

    by_hash: dict[str, list[dict]] = {}
    for post in posts:
        media_hash = post.get('media_hash')
        if not media_hash or not post.get('media_orig'):
            post['media_full_archived'] = False
            post['media_thumb_archived'] = False
            continue
        by_hash.setdefault(translate_media_hash(media_hash), []).append(post)

    found: set[tuple[str, str]] = set()
    if by_hash:
        conn = sqlite3.connect(f'file:{media_conf.scanner_db_path}?mode=ro', uri=True)
        try:
            for hash_batch in batched(by_hash, SCANNER_QUERY_BATCH_SIZE):
                placeholders = ','.join('?' for _ in hash_batch)
                sql = f'''
                    select h.filename_no_ext, lower(e.ext)
                    from hashtab h
                    join extension e on e.ext_id = h.ext_id
                    where h.filename_no_ext in ({placeholders});
                '''
                found.update(conn.execute(sql, tuple(hash_batch)).fetchall())
        finally:
            conn.close()

    for media_hash, hash_posts in by_hash.items():
        for post in hash_posts:
            full_ext = _full_media_ext(post)
            post['media_full_archived'] = (media_hash, full_ext) in found
            post['media_thumb_archived'] = (media_hash, 'jpg') in found


def is_media_archived(post: dict, media_type: str) -> bool:
    """Check media availability, falling back to a single-post lookup if not pre-annotated."""
    if not sutra_scanner_enabled():
        return True

    field = 'media_thumb_archived' if media_type == 'thumb' else 'media_full_archived'
    if field not in post:
        annotate_media_availability([post])
    return bool(post.get(field, False))
