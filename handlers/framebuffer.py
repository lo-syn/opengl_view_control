import logging
from .osc import OSC_HOST, OSC_PORT, OscHandler, osc_message
from dataclasses import dataclass

logger = logging.getLogger(__name__)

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
        self.osc_handler = osc_handler
        logger.info(f"FrameBufferHandler initialized: {self.osc_handler.osc_host}:{self.osc_handler.osc_port}")


    def load_to_fb(self, fb: int, name: str | None) -> str|None:
        """ Implement the logic to load to the specified framebuffer """
        for fb_name in ["fb0", "fb1"]:
            fb_index = int(fb_name[-1])
            current_name = self.status[fb_index]
            if current_name == name:
                name = None
            self.status[fb_index] = name
        return name

    def enable_fb(self, fb_no: int) -> str:
        fb_enable_osc = osc_message(f"/fb{str(fb_no)}", empty=True)
        self.osc_handler.udp_socket.sendto(fb_enable_osc, (OSC_HOST, OSC_PORT))
        return f"fb{fb_no}"

    

