from aiogram.fsm.state import State, StatesGroup


class EditorStates(StatesGroup):
    """FSM states for the meme editor flow."""

    waiting_image = State()
    waiting_image_text = State()
    waiting_gif = State()
    waiting_gif_text = State()
    waiting_sticker = State()
    waiting_sticker_text = State()


class CollectionStates(StatesGroup):
    """FSM states for creating a collection."""

    waiting_name = State()
