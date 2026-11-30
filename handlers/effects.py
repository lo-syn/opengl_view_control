import logging

from handlers.osc import OscHandler

logger = logging.getLogger(__name__)

class EffectShaderHandler:
    def __init__(self, osc_handler: OscHandler):
        self.osc_handler = osc_handler
        logger.info(f"EffectShaderHandler initialized: {self.osc_handler.osc_host}:{self.osc_handler.osc_port}")

    def send_effect_shader(self, fb: int, shader_name: str) -> None:
        """ Implement the logic to load the specified effect shader """
        effect_shader_osc = f"/fb{fb}/effect_shader"
        self.osc_handler.send_message(effect_shader_osc, shader_name)