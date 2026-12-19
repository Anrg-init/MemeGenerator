from aiogram import Router

from memegen.handlers.editor.common import cmd_cancel
from memegen.handlers.editor.common import router as common_router
from memegen.handlers.editor.gif import (
    on_gif_animation,
    on_gif_document,
    on_gif_text,
    on_gif_video,
    on_gif_video_note,
    on_gif_video_sticker,
    on_invalid_gif_input,
    on_non_text_while_waiting_gif_text,
)
from memegen.handlers.editor.gif import router as gif_router
from memegen.handlers.editor.image import (
    on_image_document,
    on_image_photo,
    on_image_text,
    on_invalid_image_input,
    on_non_text_while_waiting_text,
)
from memegen.handlers.editor.image import router as image_router
from memegen.handlers.editor.sticker import (
    on_invalid_sticker_input,
    on_non_text_while_waiting_sticker_text,
    on_sticker_animation,
    on_sticker_document,
    on_sticker_input,
    on_sticker_photo,
    on_sticker_text,
    on_sticker_video,
    on_sticker_video_note,
)
from memegen.handlers.editor.sticker import router as sticker_router

router = Router(name="editor")
router.include_router(common_router)
router.include_router(image_router)
router.include_router(gif_router)
router.include_router(sticker_router)

__all__ = [
    "cmd_cancel",
    "on_gif_animation",
    "on_gif_document",
    "on_gif_text",
    "on_gif_video",
    "on_gif_video_note",
    "on_gif_video_sticker",
    "on_image_document",
    "on_image_photo",
    "on_image_text",
    "on_invalid_gif_input",
    "on_invalid_image_input",
    "on_invalid_sticker_input",
    "on_non_text_while_waiting_gif_text",
    "on_non_text_while_waiting_sticker_text",
    "on_non_text_while_waiting_text",
    "on_sticker_animation",
    "on_sticker_document",
    "on_sticker_input",
    "on_sticker_photo",
    "on_sticker_text",
    "on_sticker_video",
    "on_sticker_video_note",
    "router",
]
