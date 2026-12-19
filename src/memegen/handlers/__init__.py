from aiogram import Router

from memegen.handlers.admin import router as admin_router
from memegen.handlers.collections import router as collections_router
from memegen.handlers.editor import router as editor_router
from memegen.handlers.inline import router as inline_router
from memegen.handlers.languages import router as languages_router
from memegen.handlers.meme_actions import router as meme_actions_router
from memegen.handlers.menu import router as menu_router
from memegen.handlers.start import router as start_router
from memegen.handlers.templates import router as templates_router

root_router = Router(name="root")
root_router.include_router(admin_router)
root_router.include_router(start_router)
root_router.include_router(languages_router)
root_router.include_router(menu_router)
root_router.include_router(templates_router)
root_router.include_router(meme_actions_router)
root_router.include_router(collections_router)
root_router.include_router(inline_router)
root_router.include_router(editor_router)

__all__ = ["root_router"]
