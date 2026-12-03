import logging

from .osc import OscHandler

logger = logging.getLogger(__name__)

class MixShaderHandler:
    def __init__(self, osc_handler: OscHandler):
        self.osc_handler = osc_handler
        logger.info(f"MixShaderHandler initialized: {self.osc_handler.osc_host}:{self.osc_handler.osc_port}")

    def send_mix_shader(self, name: str, reset: bool = False) -> None:
        """ Implement the logic to load the specified effect shader """
        self.osc_handler.send_message(f"/mix/load", "reset" if reset else name)