import logging

from handlers.osc import OscHandler

logger = logging.getLogger(__name__)

EFFECTS_STATE = {
    0: None,
    1: None
}

class EffectShaderHandler:
    def __init__(self, osc_handler: OscHandler):
        self.effects_state = EFFECTS_STATE.copy()
        self.osc_handler = osc_handler
        logger.info(f"EffectShaderHandler initialized: {self.osc_handler.osc_host}:{self.osc_handler.osc_port}")

    def load_to_fb(self, fb: int, name: str | None) -> str|None:
        """ Implement the logic to load to the specified framebuffer """
        current_name = self.effects_state[fb]
        if current_name == name:
            name = None
        self.effects_state[fb] = name

    def send_effect_shader(self, fb: int, name: str, reset: bool = False) -> None:
        """ Implement the logic to load the specified effect shader """
        self.osc_handler.send_message(f"/fb{fb}/effect_shader", "reset" if reset else name)