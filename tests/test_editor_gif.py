from __future__ import annotations

from io import BytesIO
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from PIL import Image

from memegen.handlers.editor import (
    on_gif_animation,
    on_gif_document,
    on_gif_text,
    on_gif_video,
    on_gif_video_note,
    on_gif_video_sticker,
    on_invalid_gif_input,
)
from memegen.services.media import (
    MAX_GIF_DURATION_SECONDS,
    MAX_GIF_FILE_BYTES,
    create_gif_meme,
)
from memegen.states import EditorStates


async def test_on_gif_animation_stores_file_id_and_prompts_text() -> None:
    msg = MagicMock()
    msg.animation = SimpleNamespace(
        file_id="anim_123",
        mime_type="video/mp4",
        file_name="funny.mp4",
        file_size=500_000,
        duration=4,
    )
    msg.answer = AsyncMock()
    state = AsyncMock()

    await on_gif_animation(msg, state)

    state.update_data.assert_awaited_once_with(source_file_id="anim_123", source_ext=".mp4")
    state.set_state.assert_awaited_once_with(EditorStates.waiting_gif_text)
    assert "send your meme text" in msg.answer.call_args.args[0].lower()


async def test_on_gif_animation_rejects_oversized_and_long_duration() -> None:
    state = AsyncMock()

    big_msg = MagicMock()
    big_msg.animation = SimpleNamespace(
        file_id="big_anim",
        mime_type="video/mp4",
        file_name="big.mp4",
        file_size=MAX_GIF_FILE_BYTES + 1,
        duration=3,
    )
    big_msg.answer = AsyncMock()
    await on_gif_animation(big_msg, state)
    assert "too large" in big_msg.answer.call_args.args[0].lower()
    state.update_data.assert_not_awaited()

    long_msg = MagicMock()
    long_msg.animation = SimpleNamespace(
        file_id="long_anim",
        mime_type="video/mp4",
        file_name="long.mp4",
        file_size=1000,
        duration=int(MAX_GIF_DURATION_SECONDS) + 5,
    )
    long_msg.answer = AsyncMock()
    await on_gif_animation(long_msg, state)
    assert "too long" in long_msg.answer.call_args.args[0].lower()
    state.update_data.assert_not_awaited()


async def test_on_gif_document_accepts_gif_and_rejects_png() -> None:
    state = AsyncMock()

    gif_msg = MagicMock()
    gif_msg.document = SimpleNamespace(
        file_id="doc_gif",
        mime_type="image/gif",
        file_name="cat.gif",
        file_size=10_000,
    )
    gif_msg.answer = AsyncMock()
    await on_gif_document(gif_msg, state)
    state.update_data.assert_awaited_once_with(source_file_id="doc_gif", source_ext=".gif")
    state.set_state.assert_awaited_once_with(EditorStates.waiting_gif_text)

    state.reset_mock()
    png_msg = MagicMock()
    png_msg.document = SimpleNamespace(
        file_id="doc_png",
        mime_type="image/png",
        file_name="pic.png",
        file_size=10_000,
    )
    png_msg.answer = AsyncMock()
    await on_gif_document(png_msg, state)
    state.update_data.assert_not_awaited()
    assert "not a supported gif" in png_msg.answer.call_args.args[0].lower()


async def test_on_invalid_gif_input_replies_unsupported() -> None:
    msg = MagicMock()
    msg.answer = AsyncMock()
    await on_invalid_gif_input(msg)
    assert "not a supported gif" in msg.answer.call_args.args[0].lower()


async def test_on_gif_text_renders_sends_animation_and_saves_meme() -> None:
    sent_message = MagicMock()
    sent_message.animation = SimpleNamespace(file_id="final_gif_mp4_id")
    sent_message.document = None
    sent_message.edit_reply_markup = AsyncMock()

    message = MagicMock()
    message.from_user = SimpleNamespace(id=555111, username="tester")
    message.text = "When tests pass"
    message.answer = AsyncMock()
    message.answer_animation = AsyncMock(return_value=sent_message)

    bot = MagicMock()
    bot.me = AsyncMock(return_value=SimpleNamespace(username="MemeUnclebot"))

    async def fake_download(file_id: str, destination: BytesIO) -> None:
        assert file_id == "uploaded_gif_id"
        destination.write(b"raw-gif-bytes")

    bot.download = AsyncMock(side_effect=fake_download)

    session = AsyncMock()
    state = AsyncMock()
    state.get_data = AsyncMock(
        return_value={"source_file_id": "uploaded_gif_id", "source_ext": ".gif"}
    )

    with (
        patch(
            "memegen.handlers.editor.gif.create_gif_meme",
            new_callable=AsyncMock,
            return_value=b"rendered-mp4-bytes",
        ) as mock_render,
        patch(
            "memegen.handlers.editor.common.upsert_user",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(id=42),
        ),
        patch(
            "memegen.handlers.editor.common.create_meme",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(id=101, is_favorite=False),
        ) as mock_create_meme,
    ):
        await on_gif_text(message, bot, session, state)

    mock_render.assert_awaited_once_with(b"raw-gif-bytes", "When tests pass", source_ext=".gif")
    message.answer_animation.assert_awaited_once()
    sent_anim = message.answer_animation.call_args.kwargs["animation"]
    assert sent_anim.filename == "meme.mp4"
    assert sent_anim.data == b"rendered-mp4-bytes"
    assert "@MemeUnclebot" in message.answer_animation.call_args.kwargs["caption"]

    mock_create_meme.assert_awaited_once_with(
        session=session,
        user_id=42,
        kind="gif",
        file_id="final_gif_mp4_id",
    )
    sent_message.edit_reply_markup.assert_awaited_once()
    state.clear.assert_awaited_once()


async def test_on_gif_text_handles_missing_ffmpeg_gracefully() -> None:
    message = MagicMock()
    message.from_user = SimpleNamespace(id=555111, username="tester")
    message.text = "Hello"
    message.answer = AsyncMock()
    message.answer_animation = AsyncMock()

    bot = MagicMock()
    bot.download = AsyncMock(side_effect=lambda _fid, destination: destination.write(b"raw"))
    session = AsyncMock()
    state = AsyncMock()
    state.get_data = AsyncMock(return_value={"source_file_id": "src", "source_ext": ".mp4"})

    with patch(
        "memegen.handlers.editor.gif.create_gif_meme",
        new_callable=AsyncMock,
        side_effect=RuntimeError("ffmpeg is not installed"),
    ):
        await on_gif_text(message, bot, session, state)

    message.answer_animation.assert_not_awaited()
    state.clear.assert_awaited_once()
    assert "temporarily unavailable" in message.answer.call_args.args[0].lower()


async def test_on_gif_video_and_video_note_and_video_sticker() -> None:
    state = AsyncMock()

    mp4_msg = MagicMock()
    mp4_msg.video = SimpleNamespace(
        file_id="vid_mp4_1",
        mime_type="video/mp4",
        file_name="clip.mp4",
        file_size=500_000,
        duration=5,
    )
    mp4_msg.answer = AsyncMock()
    await on_gif_video(mp4_msg, state)
    state.update_data.assert_awaited_with(source_file_id="vid_mp4_1", source_ext=".mp4")
    state.set_state.assert_awaited_with(EditorStates.waiting_gif_text)

    too_long_msg = MagicMock()
    too_long_msg.video = SimpleNamespace(
        file_id="vid_long",
        mime_type="video/mp4",
        file_name="long.mp4",
        file_size=500_000,
        duration=int(MAX_GIF_DURATION_SECONDS) + 5,
    )
    too_long_msg.answer = AsyncMock()
    await on_gif_video(too_long_msg, state)
    assert "too long" in too_long_msg.answer.call_args.args[0].lower()

    vnote_msg = MagicMock()
    vnote_msg.video_note = SimpleNamespace(
        file_id="vnote_1",
        file_size=200_000,
        duration=3,
    )
    vnote_msg.answer = AsyncMock()
    await on_gif_video_note(vnote_msg, state)
    state.update_data.assert_awaited_with(source_file_id="vnote_1", source_ext=".mp4")

    stk_msg = MagicMock()
    stk_msg.sticker = SimpleNamespace(
        file_id="stk_vid_1",
        is_video=True,
        file_size=100_000,
    )
    stk_msg.answer = AsyncMock()
    await on_gif_video_sticker(stk_msg, state)
    state.update_data.assert_awaited_with(source_file_id="stk_vid_1", source_ext=".webm")


async def test_real_ffmpeg_renders_demo_gif_to_mp4() -> None:
    frames = [
        Image.new("RGB", (120, 90), color=(200, 50, 50)),
        Image.new("RGB", (120, 90), color=(50, 50, 200)),
    ]
    buf = BytesIO()
    frames[0].save(buf, format="GIF", save_all=True, append_images=frames[1:], duration=200, loop=0)
    out_mp4 = await create_gif_meme(buf.getvalue(), "Top | Bottom", source_ext=".gif")
    assert len(out_mp4) > 500
    assert b"ftyp" in out_mp4[:32]
