from __future__ import annotations

from io import BytesIO
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from PIL import Image

from memegen.handlers.editor import (
    on_invalid_sticker_input,
    on_sticker_animation,
    on_sticker_document,
    on_sticker_input,
    on_sticker_photo,
    on_sticker_text,
    on_sticker_video,
    on_sticker_video_note,
)
from memegen.services.media import (
    MAX_STICKER_DIMENSION,
    MAX_STICKER_FILE_BYTES,
    create_video_sticker_meme,
)
from memegen.states import EditorStates


async def test_on_sticker_input_accepts_static_and_video_and_rejects_lottie() -> None:
    state = AsyncMock()

    static_msg = MagicMock()
    static_msg.sticker = SimpleNamespace(
        file_id="stk_static_1",
        is_animated=False,
        is_video=False,
        file_size=40_000,
    )
    static_msg.answer = AsyncMock()
    await on_sticker_input(static_msg, state)
    state.update_data.assert_awaited_once_with(
        source_file_id="stk_static_1",
        sticker_kind="static",
        source_ext=".webp",
    )
    state.set_state.assert_awaited_once_with(EditorStates.waiting_sticker_text)

    state.reset_mock()
    video_msg = MagicMock()
    video_msg.sticker = SimpleNamespace(
        file_id="stk_video_1",
        is_animated=False,
        is_video=True,
        file_size=80_000,
    )
    video_msg.answer = AsyncMock()
    await on_sticker_input(video_msg, state)
    state.update_data.assert_awaited_once_with(
        source_file_id="stk_video_1",
        sticker_kind="video",
        source_ext=".webm",
    )
    state.set_state.assert_awaited_once_with(EditorStates.waiting_sticker_text)

    state.reset_mock()
    lottie_msg = MagicMock()
    lottie_msg.sticker = SimpleNamespace(
        file_id="stk_lottie",
        is_animated=True,
        is_video=False,
        file_size=40_000,
    )
    lottie_msg.answer = AsyncMock()
    await on_sticker_input(lottie_msg, state)
    state.update_data.assert_not_awaited()
    assert "lottie animated stickers" in lottie_msg.answer.call_args.args[0].lower()


async def test_on_sticker_accepts_photo_animation_and_documents() -> None:
    state = AsyncMock()

    photo_msg = MagicMock()
    photo_msg.photo = [
        SimpleNamespace(file_id="p_small", file_size=500),
        SimpleNamespace(file_id="p_big", file_size=5000),
    ]
    photo_msg.answer = AsyncMock()
    await on_sticker_photo(photo_msg, state)
    state.update_data.assert_awaited_once_with(
        source_file_id="p_big",
        sticker_kind="static",
        source_ext=".jpg",
    )

    state.reset_mock()
    anim_msg = MagicMock()
    anim_msg.animation = SimpleNamespace(
        file_id="anim_stk",
        mime_type="video/mp4",
        file_name="clip.mp4",
        file_size=50_000,
    )
    anim_msg.answer = AsyncMock()
    await on_sticker_animation(anim_msg, state)
    state.update_data.assert_awaited_once_with(
        source_file_id="anim_stk",
        sticker_kind="video",
        source_ext=".mp4",
    )

    state.reset_mock()
    gif_doc = MagicMock()
    gif_doc.document = SimpleNamespace(
        file_id="doc_gif",
        mime_type="image/gif",
        file_name="a.gif",
        file_size=20_000,
    )
    gif_doc.answer = AsyncMock()
    await on_sticker_document(gif_doc, state)
    state.update_data.assert_awaited_once_with(
        source_file_id="doc_gif",
        sticker_kind="video",
        source_ext=".gif",
    )

    state.reset_mock()
    bad_doc = MagicMock()
    bad_doc.document = SimpleNamespace(
        file_id="doc_pdf",
        mime_type="application/pdf",
        file_name="a.pdf",
        file_size=20_000,
    )
    bad_doc.answer = AsyncMock()
    await on_sticker_document(bad_doc, state)
    state.update_data.assert_not_awaited()
    assert "not a supported sticker" in bad_doc.answer.call_args.args[0].lower()


async def test_on_sticker_input_rejects_oversized_and_invalid() -> None:
    state = AsyncMock()
    big_msg = MagicMock()
    big_msg.sticker = SimpleNamespace(
        file_id="stk_big",
        is_animated=False,
        is_video=False,
        file_size=MAX_STICKER_FILE_BYTES + 1,
    )
    big_msg.answer = AsyncMock()
    await on_sticker_input(big_msg, state)
    state.update_data.assert_not_awaited()
    assert "too large" in big_msg.answer.call_args.args[0].lower()

    invalid_msg = MagicMock()
    invalid_msg.answer = AsyncMock()
    await on_invalid_sticker_input(invalid_msg)
    assert "not a supported sticker" in invalid_msg.answer.call_args.args[0].lower()


async def test_on_sticker_text_renders_sends_webp_and_saves_meme() -> None:
    buf = BytesIO()
    Image.new("RGBA", (256, 256), (0, 0, 0, 0)).save(buf, format="WEBP")
    raw_webp = buf.getvalue()

    sent_message = MagicMock()
    sent_message.sticker = SimpleNamespace(file_id="final_sticker_webp_id")
    sent_message.edit_reply_markup = AsyncMock()

    message = MagicMock()
    message.from_user = SimpleNamespace(id=555111, username="tester")
    message.text = "Static | Sticker"
    message.answer = AsyncMock()
    message.answer_sticker = AsyncMock(return_value=sent_message)

    bot = MagicMock()
    bot.download = AsyncMock(side_effect=lambda _fid, destination: destination.write(raw_webp))

    session = AsyncMock()
    state = AsyncMock()
    state.get_data = AsyncMock(
        return_value={"source_file_id": "uploaded_sticker_id", "sticker_kind": "static"}
    )

    with (
        patch(
            "memegen.handlers.editor.common.upsert_user",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(id=42),
        ),
        patch(
            "memegen.handlers.editor.common.create_meme",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(id=202, is_favorite=False),
        ) as mock_create_meme,
    ):
        await on_sticker_text(message, bot, session, state)

    message.answer_sticker.assert_awaited_once()
    sent_sticker = message.answer_sticker.call_args.kwargs["sticker"]
    assert sent_sticker.filename == "meme.webp"
    with Image.open(BytesIO(sent_sticker.data)) as out_img:
        assert out_img.format == "WEBP"
        assert out_img.size == (MAX_STICKER_DIMENSION, MAX_STICKER_DIMENSION)

    mock_create_meme.assert_awaited_once_with(
        session=session,
        user_id=42,
        kind="sticker",
        file_id="final_sticker_webp_id",
    )
    sent_message.edit_reply_markup.assert_awaited_once()
    markup = sent_message.edit_reply_markup.call_args.kwargs["reply_markup"]
    labels = [btn.text for row in markup.inline_keyboard for btn in row]
    assert labels == ["⭐ Save to Favorites", "⬇ Download", "📁 Add to Collection"]
    state.clear.assert_awaited_once()


async def test_on_sticker_text_video_mode_uses_webm_and_saves_sticker() -> None:
    sent_message = MagicMock()
    sent_message.sticker = SimpleNamespace(file_id="final_video_sticker_id")
    sent_message.edit_reply_markup = AsyncMock()

    message = MagicMock()
    message.from_user = SimpleNamespace(id=555111, username="tester")
    message.text = "Moving sticker"
    message.answer = AsyncMock()
    message.answer_sticker = AsyncMock(return_value=sent_message)

    bot = MagicMock()
    bot.download = AsyncMock(side_effect=lambda _fid, destination: destination.write(b"raw-gif"))
    session = AsyncMock()
    state = AsyncMock()
    state.get_data = AsyncMock(
        return_value={
            "source_file_id": "uploaded_anim_id",
            "sticker_kind": "video",
            "source_ext": ".mp4",
        }
    )

    with (
        patch(
            "memegen.handlers.editor.sticker.create_video_sticker_meme",
            new_callable=AsyncMock,
            return_value=b"rendered-webm",
        ) as mock_video_render,
        patch(
            "memegen.handlers.editor.common.upsert_user",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(id=42),
        ),
        patch(
            "memegen.handlers.editor.common.create_meme",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(id=303, is_favorite=False),
        ) as mock_create_meme,
    ):
        await on_sticker_text(message, bot, session, state)

    mock_video_render.assert_awaited_once_with(b"raw-gif", "Moving sticker", source_ext=".mp4")
    sent_sticker = message.answer_sticker.call_args.kwargs["sticker"]
    assert sent_sticker.filename == "meme.webm"
    assert sent_sticker.data == b"rendered-webm"
    mock_create_meme.assert_awaited_once_with(
        session=session,
        user_id=42,
        kind="sticker",
        file_id="final_video_sticker_id",
    )
    sent_message.edit_reply_markup.assert_awaited_once()
    state.clear.assert_awaited_once()


async def test_on_sticker_video_and_video_note() -> None:
    state = AsyncMock()

    vid_msg = MagicMock()
    vid_msg.video = SimpleNamespace(
        file_id="stk_mp4_1",
        mime_type="video/mp4",
        file_name="clip.mp4",
        file_size=500_000,
    )
    vid_msg.answer = AsyncMock()
    await on_sticker_video(vid_msg, state)
    state.update_data.assert_awaited_with(
        source_file_id="stk_mp4_1",
        sticker_kind="video",
        source_ext=".mp4",
    )
    state.set_state.assert_awaited_with(EditorStates.waiting_sticker_text)

    vnote_msg = MagicMock()
    vnote_msg.video_note = SimpleNamespace(
        file_id="stk_vnote_1",
        file_size=300_000,
    )
    vnote_msg.answer = AsyncMock()
    await on_sticker_video_note(vnote_msg, state)
    state.update_data.assert_awaited_with(
        source_file_id="stk_vnote_1",
        sticker_kind="video",
        source_ext=".mp4",
    )


async def test_real_ffmpeg_renders_demo_gif_to_video_sticker() -> None:
    frames = [
        Image.new("RGB", (120, 90), color=(200, 50, 50)),
        Image.new("RGB", (120, 90), color=(50, 50, 200)),
    ]
    buf = BytesIO()
    frames[0].save(buf, format="GIF", save_all=True, append_images=frames[1:], duration=200, loop=0)
    out_webm = await create_video_sticker_meme(
        buf.getvalue(),
        "Approved",
        source_ext=".gif",
    )
    assert out_webm.startswith(b"\x1a\x45\xdf\xa3")
    assert len(out_webm) <= 256 * 1024
