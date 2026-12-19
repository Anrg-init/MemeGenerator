from __future__ import annotations

import argparse
import asyncio
import logging
import random
from dataclasses import dataclass
from pathlib import Path

from aiogram import Bot
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramNetworkError,
    TelegramRetryAfter,
)
from aiogram.types import FSInputFile

from memegen.bot import create_bot
from memegen.config import settings
from memegen.db.session import AsyncSessionLocal, dispose_engine
from memegen.repositories.templates import bulk_insert_templates, count_active_templates
from memegen.services.media.common import (
    MAX_IMAGE_FILE_BYTES,
    SUPPORTED_IMAGE_EXTENSIONS,
)
from memegen.services.media.gif import MAX_GIF_FILE_BYTES, SUPPORTED_GIF_EXTENSIONS

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class SeedCandidate:
    kind: str
    path: Path


def _scan_dir(
    target_dir: Path,
    *,
    kind: str,
    allowed_exts: frozenset[str],
    max_bytes: int,
) -> list[SeedCandidate]:
    found: list[SeedCandidate] = []
    if not target_dir.is_dir():
        return found

    for path in sorted(target_dir.rglob("*")):
        if ".git" in path.parts or not path.is_file():
            continue
        if path.suffix.lower() not in allowed_exts:
            continue
        if path.stat().st_size > max_bytes:
            logger.warning("Skipping oversized %s (>10 MB): %s", kind, path)
            continue
        found.append(SeedCandidate(kind=kind, path=path))
    return found


def discover_template_files(root_dir: Path) -> list[SeedCandidate]:
    """Scan `<root_dir>/images|image` and `<root_dir>/gif` recursively."""
    if not root_dir.exists() or not root_dir.is_dir():
        raise FileNotFoundError(f"Template directory does not exist: {root_dir}")

    candidates: list[SeedCandidate] = []
    seen_paths: set[Path] = set()

    for folder_name in ("images", "image"):
        for item in _scan_dir(
            root_dir / folder_name,
            kind="image",
            allowed_exts=SUPPORTED_IMAGE_EXTENSIONS,
            max_bytes=MAX_IMAGE_FILE_BYTES,
        ):
            if item.path not in seen_paths:
                seen_paths.add(item.path)
                candidates.append(item)

    for folder_name in ("gif", "gifs"):
        for item in _scan_dir(
            root_dir / folder_name,
            kind="gif",
            allowed_exts=SUPPORTED_GIF_EXTENSIONS,
            max_bytes=MAX_GIF_FILE_BYTES,
        ):
            if item.path not in seen_paths:
                seen_paths.add(item.path)
                candidates.append(item)

    return candidates


async def _upload_template(
    bot: Bot,
    chat_id: int,
    candidate: SeedCandidate,
) -> str | None:
    """Upload one template file to Telegram and return its cached file_id."""
    input_file = FSInputFile(candidate.path)
    network_retries = 0
    while True:
        try:
            if candidate.kind == "image":
                sent = await bot.send_photo(chat_id=chat_id, photo=input_file)
                return sent.photo[-1].file_id if sent.photo else None
            sent = await bot.send_animation(chat_id=chat_id, animation=input_file)
            if sent.animation is not None:
                return sent.animation.file_id
            logger.warning(
                "Telegram did not return an animation file_id for %s; skipping.",
                candidate.path,
            )
            return None
        except TelegramRetryAfter as exc:
            wait_s = float(exc.retry_after) + 0.5
            logger.warning("Rate-limited by Telegram; sleeping %.1fs...", wait_s)
            await asyncio.sleep(wait_s)
        except TelegramBadRequest as exc:
            logger.warning("Telegram rejected %s (%s); skipping.", candidate.path, exc)
            return None
        except (TelegramNetworkError, TimeoutError) as exc:
            network_retries += 1
            if network_retries > 2:
                logger.warning("Network failure uploading %s (%s); skipping.", candidate.path, exc)
                return None
            logger.warning("Transient network error on %s (%s); retrying in 3s...", candidate.path, exc)
            await asyncio.sleep(3.0)


def resolve_safe_delay(chat_id: int | None, delay: float | None) -> float:
    """Use explicit delay if provided, else safe pacing for channel (<0) or DM (>0)."""
    if delay is not None:
        return max(0.0, delay)
    if chat_id is not None and chat_id < 0:
        return 3.2
    return 1.5


async def seed_templates(
    *,
    root_dir: Path,
    chat_id: int | None,
    delay_seconds: float | None = None,
    dry_run: bool = False,
    shuffle: bool = True,
) -> int:
    """Discover templates, shuffle randomly, upload to Telegram, and insert into DB."""
    candidates = discover_template_files(root_dir)
    if not candidates:
        logger.info("No template files found under %s.", root_dir)
        return 0

    if shuffle:
        random.shuffle(candidates)

    img_count = sum(1 for c in candidates if c.kind == "image")
    gif_count = sum(1 for c in candidates if c.kind == "gif")
    effective_delay = resolve_safe_delay(chat_id, delay_seconds)
    logger.info(
        "Discovered %d templates (%d images, %d GIFs) under %s (delay=%.1fs, shuffle=%s).",
        len(candidates),
        img_count,
        gif_count,
        root_dir,
        effective_delay,
        shuffle,
    )

    if dry_run:
        return 0

    if chat_id is None:
        raise ValueError(
            "A Telegram chat ID is required (--chat-id or TEMPLATE_SEED_CHAT_ID in .env)."
        )

    bot = create_bot()
    inserted_total = 0
    try:
        for idx, candidate in enumerate(candidates, start=1):
            file_id = await _upload_template(bot, chat_id, candidate)
            if file_id:
                async with AsyncSessionLocal() as session:
                    inserted = await bulk_insert_templates(
                        session, [(candidate.kind, file_id)]
                    )
                    await session.commit()
                inserted_total += inserted
                logger.info(
                    "[%d/%d] Seeded %s (%s)",
                    idx,
                    len(candidates),
                    candidate.path.name,
                    candidate.kind,
                )

            if effective_delay > 0 and idx < len(candidates):
                await asyncio.sleep(effective_delay)

        async with AsyncSessionLocal() as session:
            total_images = await count_active_templates(session, kind="image")
            total_gifs = await count_active_templates(session, kind="gif")
        logger.info(
            "Done! Inserted %d new templates (active totals: %d images, %d GIFs).",
            inserted_total,
            total_images,
            total_gifs,
        )
    finally:
        await bot.session.close()
        await dispose_engine()

    return inserted_total


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Upload template files to Telegram and store file_ids in Supabase."
    )
    parser.add_argument(
        "--dir",
        type=Path,
        default=Path("memes"),
        help="Root directory containing images/ and gif/ subfolders (default: memes)",
    )
    parser.add_argument(
        "--chat-id",
        type=int,
        default=settings.template_seed_chat_id,
        help="Target Telegram chat or channel ID for uploading template files",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=None,
        help="Seconds between uploads (default: 3.2s for channels, 1.5s for DM)",
    )
    parser.add_argument(
        "--no-shuffle",
        action="store_true",
        help="Upload in sorted filename order instead of random order",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Scan and validate template files without uploading or modifying the DB",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-8s | %(message)s",
    )
    asyncio.run(
        seed_templates(
            root_dir=args.dir,
            chat_id=args.chat_id,
            delay_seconds=args.delay,
            dry_run=args.dry_run,
            shuffle=not args.no_shuffle,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
