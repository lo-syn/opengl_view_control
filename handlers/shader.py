import logging

from .osc import OSC_HOST, OSC_PORT, osc_string, OscHandler

logger = logging.getLogger(__name__)

class ShaderHandler:
    def __init__(self, osc_handler: OscHandler):
        self.osc_handler = osc_handler
        logger.info(f"ShaderHandler initialized: {self.osc_handler.osc_host}:{self.osc_handler.osc_port}")

    def send_shader(self, fb: int, name:str, reset: bool = False):
        self.osc_handler.send_message(f"/fb{fb}/shader", "reset" if reset else name)