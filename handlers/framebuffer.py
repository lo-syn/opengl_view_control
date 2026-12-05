import logging
from typing import Literal

from .osc import OSC_HOST, OSC_PORT, OscHandler, osc_message

logger = logging.getLogger(__name__)

MediaType = Literal["shader", "video"]

KEY_PRESS_TO_FB_MAP = {
    1: 0, # If key 1 is pressed, load to framebuffer 0
    2: 1, # If key 2 is pressed, load to framebuffer 1
    3: 2, # If key 3 is pressed, load to framebuffer 2
    "Q": 0,
    "W": 1,
    "E": 2
}

FRAMEBUFFER_STATE = {
    0: None,
    1: None
}

class FrameBufferHandler:
    def __init__(self, osc_handler: OscHandler):
        self.status = FRAMEBUFFER_STATE.copy()
        self.media_type: dict[int, MediaType | None] = {fb: None for fb in self.status}
        self.osc_handler = osc_handler
        logger.info(f"FrameBufferHandler initialized: {self.osc_handler.osc_host}:{self.osc_handler.osc_port}")


    def load_to_fb(self, fb: int, name: str, media_type: MediaType) -> None:
        self.status[fb] = name
        self.media_type[fb] = media_type

    def clear_fb(self, fb: int) -> None:
        self.status[fb] = None
        self.media_type[fb] = None

    def enable_fb(self, fb_no: int) -> str:
        fb_enable_osc = osc_message(f"/fb{str(fb_no)}", empty=True)
        self.osc_handler.udp_socket.sendto(fb_enable_osc, (OSC_HOST, OSC_PORT))
        return f"fb{fb_no}"

    

