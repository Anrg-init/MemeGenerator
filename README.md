# MemeGenerate — Telegram Meme Bot

Create image, GIF/MP4, and static sticker memes in Telegram, browse random blank templates, organize memes into collections, and send favorites in any chat via inline mode (`@MemeGeneratebot`).

## Features

- **Meme Editor**: Add top text or `top | bottom` text to images, GIFs/MP4s, and static/video stickers (Pillow + FFmpeg).
- **Random Templates**: Browse public image and GIF templates randomly and send any template straight to the editor.
- **Favorites & Inline Mode**: Mark memes as favorites (`is_favorite`) and insert them in any chat using `@BotUsername`.
- **Collections**: Group memes into per-user named collections (case-insensitive unique names).
- **Multi-language UI (12 languages)**: English, Russian, Portuguese (BR), Spanish, Indonesian, Italian, German, Kazakh, Catalan, Galician, Hebrew, Persian (`/languages`).
- **Admin Dashboard**: Admin-only `/stats` and `/logs` commands (`ADMIN_TELEGRAM_IDS`).

## Tech Stack

- **Python 3.12** managed with **`uv`**
- **Bot**: `aiogram 3` (long polling)
- **Database**: PostgreSQL (Supabase), `SQLAlchemy 2.0` (`asyncpg`), `Alembic`
- **Media**: `Pillow` (text overlay + images/WebP stickers), `FFmpeg` / `ffprobe` (GIFs & MP4/WebM)

## Prerequisites

- Python `>=3.12` and [`uv`](https://docs.astral.sh/uv/)
- `ffmpeg` and `ffprobe` installed and available on `PATH`
- A Telegram bot token from `@BotFather` (with inline mode enabled)
- A PostgreSQL database URL (e.g. Supabase Session Pooler on port `5432`)

## Quick Start

1. **Install dependencies**:
   ```bash
   uv sync
   ```

2. **Configure environment**:
   ```bash
   cp .env.example .env
   ```
   Fill in `DATABASE_URL`, `BOT_TOKEN`, and optionally `ADMIN_TELEGRAM_IDS` / `TEMPLATE_SEED_CHAT_ID`.

3. **Run database migrations**:
   ```bash
   uv run alembic upgrade head
   ```

4. **Seed templates (optional)**:
   Place templates under `memes/images/` and `memes/gif/`, then run:
   ```bash
   uv run python -m memegen.scripts.seed_templates
   ```

5. **Start the bot**:
   ```bash
   uv run memegen
   ```

## License

This project is licensed under the [MIT License](LICENSE). Copyright (c) 2026 anrg-init.
