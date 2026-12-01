"""Render apps/web/icon.svg into a Windows ICO using Playwright and Chrome."""
import argparse
from pathlib import Path
import struct

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SIZES = (16, 20, 24, 32, 36, 40, 48, 64, 96, 128, 256)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--channel', default='chrome', help='Installed Playwright browser channel (default: chrome)')
    args = parser.parse_args()
    svg = (ROOT / 'apps' / 'web' / 'icon.svg').read_text(encoding='utf-8')
    html = '<meta charset="utf-8"><style>html,body{margin:0}svg{display:block;width:100vw;height:100vh}</style>' + svg
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=args.channel, headless=True)
        try:
            page = browser.new_page(device_scale_factor=1)
            page.set_content(html)
            pngs = []
            for size in SIZES:
                page.set_viewport_size({'width': size, 'height': size})
                pngs.append(page.screenshot(omit_background=True))
        finally:
            browser.close()

    directory = bytearray(struct.pack('<HHH', 0, 1, len(SIZES)))
    offset = 6 + 16 * len(SIZES)
    for size, png in zip(SIZES, pngs):
        directory.extend(struct.pack('<BBBBHHII', size % 256, size % 256, 0, 0, 1, 32, len(png), offset))
        offset += len(png)
    (ROOT / 'apps' / 'windows' / 'app.ico').write_bytes(directory + b''.join(pngs))
    print(f'Windows app.ico generated with {len(SIZES)} sizes ({SIZES[0]}–{SIZES[-1]} px).')


if __name__ == '__main__':
    main()
