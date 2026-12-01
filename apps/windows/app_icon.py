"""Access the shared brand artwork packaged in the Windows ICO."""
import base64
from pathlib import Path
from struct import Struct

ICON = Path(__file__).with_name('app.ico')
ENTRY = Struct('<BBBBHHII')


def icon_data(pixels):
    """Return the nearest PNG frame as base64 for Tk's built-in PNG reader."""
    blob = ICON.read_bytes()
    if len(blob) < 6 or blob[:4] != b'\x00\x00\x01\x00':
        return None
    count = int.from_bytes(blob[4:6], 'little')
    end = 6 + count * ENTRY.size
    if not 0 < count <= 32 or end > len(blob):
        return None
    sizes = ENTRY.iter_unpack(blob[6:end])
    frame = min(sizes, key=lambda row: (abs((row[0] or 256) - pixels), -(row[0] or 256)))
    length, offset = frame[-2:]
    if offset < end or offset + length > len(blob):
        return None
    return base64.b64encode(blob[offset:offset + length]).decode('ascii')
