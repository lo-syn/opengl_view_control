import logging

from handlers.osc import OscHandler

logger = logging.getLogger(__name__)

class ViewHandler:
    def __init__(self, osc_handler: OscHandler):
        self.osc_handler = osc_handler
        self.current_view = None

        logger.info(f"ViewHandler initialized: {self.osc_handler.osc_host}:{self.osc_handler.osc_port}")

    def set_view(self, fb: int, enable: bool):
        self.current_view = fb
        if enable:
            self.osc_handler.send_message(f"/fb{fb}/view", 1)
        else:
            self.osc_handler.send_message(f"/fb{fb}/view", 0)
        logger.debug(f"View set to: fb{fb}")

    def get_view(self) -> str:
        return self.current_view

    