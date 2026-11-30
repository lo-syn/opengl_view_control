import logging
from os import name
from turtle import reset

from .osc import OscHandler

logger = logging.getLogger(__name__)

class VideoHandler:
    def __init__(self, osc_handler:OscHandler):
        self.osc_handler = osc_handler
        logger.info(f"VideoHandler initialized: {self.osc_handler.osc_host}:{self.osc_handler.osc_port}")

    def send_video(self, name, reset: bool = False):
        self.osc_handler.send_message("/video", "reset" if reset else name)