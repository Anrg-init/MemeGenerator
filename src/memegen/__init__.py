from __future__ import annotations

import asyncio

from memegen.bot import run_bot


def main() -> None:
    """CLI entrypoint for running the Telegram Meme Bot."""
    try:
        asyncio.run(run_bot())
    except KeyboardInterrupt:
        pass
