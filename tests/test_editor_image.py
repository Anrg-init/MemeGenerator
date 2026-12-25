from __future__ import annotations

from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from PIL import Image

from memegen.handlers.editor import (
    cmd_cancel,
    on_image_document,
    on_image_photo,
    on_image_text,
    on_invalid_image_input,
)
from memegen.services.media import MAX_IMAGE_FILE_BYTES
from memegen.states import EditorStates


def _jpeg_bytes(size: tuple[int, int] = (640, 480)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", size, (30, 60, 90)).save(buf, format="JPEG")
    return buf.getvalue()


async def test_cmd_cancel_clears_state() -> None:
    message = MagicMock()
    message.answer = AsyncMock()
    state = AsyncMock()
    state.get_state = AsyncMock(return_value=EditorStates.waiting_image.state)

    await cmd_cancel(message, state)

    state.clear.assert_awaited_once()
    assert "Cancelled" in message.answer.call_args.args[0]


async def test_on_image_photo_stores_largest_file_id_in_fsm() -> None:
    message = MagicMock()
    message.photo = [
        SimpleNamespace(file_id="small_id", file_size=1024),
        SimpleNamespace(file_id="large_id", file_size=20480),
    ]
    message.answer = AsyncMock()
    state = AsyncMock()

    await on_image_photo(message, state)

    state.update_data.assert_awaited_once_with(source_file_id="large_id")
    state.set_state.assert_awaited_once_with(EditorStates.waiting_image_text)
    assert "send your meme text" in message.answer.call_args.args[0].lower()


async def test_on_image_document_accepts_png_and_rejects_gif() -> None:
    state = AsyncMock()

    png_msg = MagicMock()
    png_msg.document = SimpleNamespace(
        file_id="doc_png_id",
        mime_type="image/png",
        file_name="meme.png",
        file_size=5000,
    )
    png_msg.answer = AsyncMock()

    await on_image_document(png_msg, state)
    state.update_data.assert_awaited_once_with(source_file_id="doc_png_id")
    state.set_state.assert_awaited_once_with(EditorStates.waiting_image_text)

    state.reset_mock()
    gif_msg = MagicMock()
    gif_msg.document = SimpleNamespace(
        file_id="doc_gif_id",
        mime_type="image/gif",
        file_name="anim.gif",
        file_size=5000,
    )
    gif_msg.answer = AsyncMock()

    await on_image_document(gif_msg, state)
    state.update_data.assert_not_awaited()
    assert "not a supported image" in gif_msg.answer.call_args.args[0].lower()


async def test_on_image_document_rejects_oversized() -> None:
    state = AsyncMock()
    msg = MagicMock()
    msg.document = SimpleNamespace(
        file_id="huge_id",
        mime_type="image/jpeg",
        file_name="huge.jpg",
        file_size=MAX_IMAGE_FILE_BYTES + 1,
    )
    msg.answer = AsyncMock()

    await on_image_document(msg, state)

    state.update_data.assert_not_awaited()
    assert "too large" in msg.answer.call_args.args[0].lower()


async def test_on_invalid_image_input_replies_unsupported() -> None:
    msg = MagicMock()
    msg.answer = AsyncMock()
    await on_invalid_image_input(msg)
    assert "not a supported image" in msg.answer.call_args.args[0].lower()


async def test_on_image_text_renders_sends_and_saves_final_file_id() -> None:
    raw_jpeg = _jpeg_bytes()
    sent_message = MagicMock()
    sent_message.photo = [
        SimpleNamespace(file_id="final_small"),
        SimpleNamespace(file_id="final_large"),
    ]
    sent_message.edit_reply_markup = AsyncMock()

    message = MagicMock()
    message.from_user = SimpleNamespace(id=555111, username="tester")
    message.text = "Top line | Bottom line"
    message.answer = AsyncMock()
    message.answer_photo = AsyncMock(return_value=sent_message)

    bot = MagicMock()
    bot.me = AsyncMock(return_value=SimpleNamespace(username="MemeUnclebot"))

    async def fake_download(file_id: str, destination: BytesIO) -> None:
        assert file_id == "uploaded_src_id"
        destination.write(raw_jpeg)

    bot.download = AsyncMock(side_effect=fake_download)

    session = AsyncMock()
    state = AsyncMock()
    state.get_data = AsyncMock(return_value={"source_file_id": "uploaded_src_id"})

    with (
        patch(
            "memegen.handlers.editor.common.upsert_user",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(id=42),
        ) as mock_upsert,
        patch(
            "memegen.handlers.editor.common.create_meme",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(id=99, is_favorite=False),
        ) as mock_create_meme,
    ):
        await on_image_text(message, bot, session, state)

    message.answer.assert_awaited_once_with("⏳ Generating your meme...")
    message.answer.return_value.delete.assert_awaited_once()
    message.answer_photo.assert_awaited_once()
    sent_photo = message.answer_photo.call_args.kwargs["photo"]
    caption = message.answer_photo.call_args.kwargs["caption"]
    assert "@MemeUnclebot" in caption
    assert "favorite memes" in caption.lower()
    with Image.open(BytesIO(sent_photo.data)) as out_img:
        assert out_img.format == "JPEG"
        assert out_img.size == (640, 480)

    mock_upsert.assert_awaited_once_with(
        session=session,
        telegram_id=555111,
        username="tester",
    )
    mock_create_meme.assert_awaited_once_with(
        session=session,
        user_id=42,
        kind="image",
        file_id="final_large",
    )
    sent_message.edit_reply_markup.assert_awaited_once()
    markup = sent_message.edit_reply_markup.call_args.kwargs["reply_markup"]
    labels = [btn.text for row in markup.inline_keyboard for btn in row]
    assert labels == ["⭐ Save to Favorites", "⬇ Download", "📁 Add to Collection"]
    state.clear.assert_awaited_once()


async def test_on_image_text_handles_corrupt_image_safely() -> None:
    message = MagicMock()
    message.from_user = SimpleNamespace(id=555111, username="tester")
    message.text = "Hello"
    message.answer = AsyncMock()
    message.answer_photo = AsyncMock()

    bot = MagicMock()
    bot.download = AsyncMock(
        side_effect=lambda _fid, destination: destination.write(b"corrupt-bytes")
    )
    session = AsyncMock()
    state = AsyncMock()
    state.get_data = AsyncMock(return_value={"source_file_id": "bad_src"})

    with patch("memegen.handlers.editor.common.create_meme", new_callable=AsyncMock) as mock_create:
        await on_image_text(message, bot, session, state)

    mock_create.assert_not_awaited()
    message.answer_photo.assert_not_awaited()
    state.set_state.assert_awaited_once_with(EditorStates.waiting_image)
    assert "please send another image" in message.answer.call_args.args[0].lower()
