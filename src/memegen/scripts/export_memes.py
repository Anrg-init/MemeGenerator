"""Local read-only script to download generated user memes to disk.

Uses `bot.get_file` + `bot.download_file` (never `getUpdates`), so it runs
safely on your laptop without conflicting with the live EC2 polling bot.

Usage:
    uv run python -m memegen.scripts.export_memes
    uv run python -m memegen.scripts.export_memes --exclude-user-id 35 --out tmp/exported_memes
"""

from __future__ import annotations

import argparse
import asyncio
import logging
from pathlib import Path

from aiogram import Bot
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramNetworkError,
    TelegramRetryAfter,
)
from sqlalchemy import select

from memegen.bot import create_bot
from memegen.db.models import Meme
from memegen.db.session import AsyncSessionLocal, dispose_engine

logger = logging.getLogger(__name__)

_DEFAULT_OUT_DIR = Path("tmp/exported_memes")
_DEFAULT_EXT_BY_KIND: dict[str, str] = {
    "image": ".jpg",
    "gif": ".mp4",
    "sticker": ".webp",
}
_DOWNLOAD_CONCURRENCY = 4


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Download user-generated memes from Supabase/Telegram to a local folder.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=_DEFAULT_OUT_DIR,
        help=f"Output folder (default: {_DEFAULT_OUT_DIR})",
    )
    parser.add_argument(
        "--exclude-user-id",
        type=int,
        action="append",
        dest="exclude_user_ids",
        help="Internal users.id to exclude (repeatable; default: 35)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional max number of newest memes to download",
    )
    return parser.parse_args()


def _resolve_suffix(file_path: str | None, kind: str) -> str:
    suffix = Path(file_path or "").suffix.lower()
    if suffix:
        return suffix
    return _DEFAULT_EXT_BY_KIND.get(kind, ".bin")


async def _fetch_memes(
    exclude_user_ids: list[int],
    limit: int | None,
) -> list[tuple[int, int, str, str, str]]:
    """Return `(id, user_id, kind, file_id, timestamp_str)` newest first."""
    async with AsyncSessionLocal() as session:
        stmt = select(Meme).order_by(Meme.created_at.desc(), Meme.id.desc())
        if exclude_user_ids:
            stmt = stmt.where(Meme.user_id.not_in(exclude_user_ids))
        if limit is not None:
            stmt = stmt.limit(limit)
        rows = (await session.scalars(stmt)).all()

    return [
        (
            row.id,
            row.user_id,
            row.kind,
            row.file_id,
            row.created_at.strftime("%Y%m%d_%H%M%S"),
        )
        for row in rows
    ]


async def _download_one(
    bot: Bot,
    sem: asyncio.Semaphore,
    out_dir: Path,
    item: tuple[int, int, str, str, str],
) -> str:
    meme_id, user_id, kind, file_id, ts = item
    prefix = f"{ts}_id{meme_id}_u{user_id}_{kind}"
    if any(out_dir.glob(f"{prefix}.*")):
        return "skipped"

    async with sem:
        for attempt in range(3):
            try:
                tg_file = await bot.get_file(file_id)
                if not tg_file.file_path:
                    logger.warning("No file_path for meme id=%s", meme_id)
                    return "failed"
                ext = _resolve_suffix(tg_file.file_path, kind)
                dest = out_dir / f"{prefix}{ext}"
                await bot.download_file(tg_file.file_path, destination=dest)
                return "downloaded"
            except TelegramRetryAfter as exc:
                await asyncio.sleep(float(exc.retry_after) + 0.5)
            except TelegramBadRequest as exc:
                logger.warning("Skipping invalid/foreign meme id=%s (%s)", meme_id, exc.message)
                return "failed"
            except TelegramNetworkError as exc:
                if attempt < 2:
                    await asyncio.sleep(1.5 * (attempt + 1))
                else:
                    logger.warning("Network error for meme id=%s: %s", meme_id, exc)
                    return "failed"
    return "failed"


async def export_memes(
    *,
    out_dir: Path,
    exclude_user_ids: list[int],
    limit: int | None,
) -> dict[str, int]:
    """Download matching memes to `out_dir` without touching the live polling bot."""
    out_dir.mkdir(parents=True, exist_ok=True)
    items = await _fetch_memes(exclude_user_ids, limit)
    await dispose_engine()

    if not items:
        logger.info("No memes matched the export filter.")
        return {"total": 0, "downloaded": 0, "skipped": 0, "failed": 0}

    logger.info("Found %d memes to export into %s", len(items), out_dir)
    bot = create_bot()
    sem = asyncio.Semaphore(_DOWNLOAD_CONCURRENCY)
    try:
        results = await asyncio.gather(
            *(_download_one(bot, sem, out_dir, item) for item in items)
        )
    finally:
        await bot.session.close()

    return {
        "total": len(items),
        "downloaded": results.count("downloaded"),
        "skipped": results.count("skipped"),
        "failed": results.count("failed"),
    }


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-8s | %(message)s",
    )
    args = _parse_args()
    exclude_ids = args.exclude_user_ids if args.exclude_user_ids is not None else [35]
    summary = asyncio.run(
        export_memes(
            out_dir=args.out,
            exclude_user_ids=exclude_ids,
            limit=args.limit,
        )
    )
    logger.info(
        "Export finished: total=%(total)d downloaded=%(downloaded)d skipped=%(skipped)d failed=%(failed)d",
        summary,
    )


if __name__ == "__main__":
    main()
