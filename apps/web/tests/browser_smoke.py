"""Optional Chrome/Playwright acceptance check using only synthetic messages."""
from http import HTTPStatus
from pathlib import Path
import sys
from threading import Thread
import time

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'scripts'))
from web_inbox import InboxError, make_server


def event(seq, kind, project, summary, relates_to=None):
    return {'eventId': f'{seq:032x}', 'seq': seq, 'kind': kind, 'project': project,
            'summary': summary, 'computer': '我的工作电脑', 'session': '主会话',
            'receivedAt': int(time.time() * 1000) - (6 - seq) * 182_000, 'relatesTo': relates_to}


def check_desktop_notifications(browser, url, events):
    with browser.new_context() as context:
        context.add_init_script('''
            window.testToasts = [];
            window.permissionRequests = 0;
            window.Notification = class extends EventTarget {
                static get permission() { return localStorage.getItem('test-permission') || 'default'; }
                static async requestPermission() {
                    window.permissionRequests++;
                    localStorage.setItem('test-permission', 'granted');
                    return 'granted';
                }
                constructor(title, options) {
                    super();
                    testToasts.push(Object.assign(this, {title, ...options}));
                }
                close() { this.closed = true; }
            };
            window.testClaims = [];
            const transaction = IDBDatabase.prototype.transaction;
            IDBDatabase.prototype.transaction = function (...args) {
                const tx = transaction.apply(this, args);
                if (args[1] === 'readwrite') testClaims.push(new Promise(resolve => {
                    const done = () => setTimeout(resolve, 0);
                    tx.addEventListener('complete', done);
                    tx.addEventListener('abort', done);
                }));
                return tx;
            };
        ''')
        desktop = context.new_page()
        errors = []
        desktop.on('pageerror', lambda error: errors.append(str(error)))
        button = desktop.locator('#desktop-notify')

        def expect_connected(page):
            expect(page.locator('#connection-label')).to_have_text('已连接')

        def expect_claims(total, *pages):
            # The inbox renders before the background delivery transaction completes.
            for page in pages:
                page.wait_for_function(f'testClaims.length >= {total}')
                page.evaluate('Promise.all(testClaims)')
                assert page.evaluate('testClaims.length') == total

        def toast_count(page):
            return page.evaluate('testToasts.length')

        desktop.goto(url)
        expect_connected(desktop)
        assert desktop.evaluate('permissionRequests') == 0
        expect(button).to_have_text('开启桌面通知')
        button.click()
        expect(button).to_have_text('关闭桌面通知')
        assert desktop.evaluate('permissionRequests') == 1
        assert toast_count(desktop) == 0
        desktop.reload()
        expect_connected(desktop)
        expect(button).to_have_text('关闭桌面通知')
        assert desktop.evaluate('permissionRequests') == 0
        assert toast_count(desktop) == 0  # A granted, opted-in page still ignores history.
        unread = int(desktop.locator('#unread-count').inner_text())

        peer = context.new_page()
        peer.on('pageerror', lambda error: errors.append(str(error)))
        peer.goto(url)
        expect_connected(peer)
        expect(peer.locator('#desktop-notify')).to_have_text('关闭桌面通知')
        assert toast_count(peer) == 0

        seq = events[-1]['seq'] + 1
        events.extend([event(seq, 'waiting', '无需再处理', '很快就被解除。'),
                       event(seq + 1, 'waiting_resolved', '', '', f'{seq:032x}'),
                       event(seq + 2, 'ready', '通知验收', '这段正文不得出现在系统通知里。')])
        for page in (desktop, peer):
            page.evaluate("window.dispatchEvent(new Event('online'))")
        for page in (desktop, peer):
            expect(page.locator('#unread-count')).to_have_text(str(unread + 2))
        expect_claims(1, desktop, peer)
        counts = [toast_count(page) for page in (desktop, peer)]
        assert sum(counts) == 1, counts
        receiver = desktop if toast_count(desktop) else peer
        assert receiver.evaluate('''() => {
            const {title, body, tag} = testToasts[0];
            return title === 'Tomato PiMessage · 本轮结束' && body === '通知验收' && tag.startsWith('pi-notify-');
        }''')
        receiver.evaluate("testToasts[0].dispatchEvent(new Event('click', {cancelable: true}))")
        expect(receiver.locator('#detail-project')).to_have_text('通知验收')
        assert receiver.evaluate('testToasts[0].closed')
        for page in (desktop, peer):
            expect(page.locator('#unread-count')).to_have_text(str(unread + 1))
            page.locator('#refresh').click()
            expect(page.locator('#refresh')).to_be_enabled()
        expect_claims(1, desktop, peer)
        assert toast_count(desktop) + toast_count(peer) == 1

        button.click()
        expect(peer.locator('#desktop-notify')).to_have_text('开启桌面通知')
        events.append(event(seq + 3, 'waiting', '关闭后收到', '只出现在网页。'))
        for page in (desktop, peer):
            page.locator('#refresh').click()
            expect(page.locator('#unread-count')).to_have_text(str(unread + 2))
        expect_claims(1, desktop, peer)
        assert toast_count(desktop) + toast_count(peer) == 1
        desktop.evaluate("localStorage.setItem('test-permission', 'denied'); window.dispatchEvent(new Event('focus'))")
        expect(button).to_be_disabled()
        expect(desktop.locator('#desktop-notify-status')).to_contain_text('已被浏览器阻止')
        assert not errors, errors


def run():
    events = [
        event(1, 'ready', '实验记录', '已整理本轮评估记录，并更新结果对照表。<b>这是纯文本</b>'),
        event(2, 'waiting', '功能验证', '请选择要对比的版本。'),
        event(3, 'waiting_resolved', '', '', f'{2:032x}'),
        event(4, 'failed', '数据检查', '本轮检查遇到问题，详情请回电脑端查看。'),
        event(5, 'ready', '文档整理', '本轮已结束：已把待核对条目单独列出。'),
        event(6, 'waiting', '桌面消息中心', '页面布局已完成，请选择是否继续检查手机宽度下的显示效果。'),
    ]
    mode = {'error': None}
    requested = []

    def history(after):
        requested.append(after)
        if mode['error']:
            raise mode['error']
        latest = events[-1]['seq']
        rows = [e for e in events if e['seq'] > (after if after <= latest else 0)]
        # Deliberately small pages to exercise catchup and cursor handling.
        return dict(events=rows[:3], latestSeq=latest, oldestSeq=events[0]['seq'], hasMore=len(rows) > 3,
                    truncated=after > latest or (0 < after < events[0]['seq'] - 1))

    logs = ROOT / '.logs'
    logs.mkdir(exist_ok=True)
    with make_server(0, history) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        url = f'http://127.0.0.1:{server.server_port}/'
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel='chrome', headless=True)
                errors = []
                desktop = browser.new_page(viewport={'width': 1440, 'height': 1000})
                desktop.on('pageerror', lambda error: errors.append(str(error)))
                desktop.goto(url)
                expect(desktop.locator('#unread-count')).to_have_text('5')
                expect(desktop.locator('#waiting-count')).to_have_text('1')
                assert requested[:2] == [0, 3]
                expect(desktop.locator('.message')).to_have_count(5)
                desktop.get_by_role('button', name='待处理', exact=True).click()
                expect(desktop.locator('.message')).to_have_count(1)
                desktop.get_by_role('button', name='全部', exact=True).click()
                desktop.locator('#search').fill('实验')
                expect(desktop.locator('.message')).to_have_count(1)
                desktop.locator('.message').click()
                expect(desktop.locator('#detail-summary')).to_contain_text('<b>这是纯文本</b>')
                expect(desktop.locator('#detail-summary b')).to_have_count(0)
                expect(desktop.locator('#unread-count')).to_have_text('4')
                desktop.reload()
                expect(desktop.locator('#unread-count')).to_have_text('4')
                desktop.locator('.message').first.click()
                expect(desktop.locator('#detail-kind')).to_have_text('需要你操作')
                desktop.screenshot(path=logs / 'web-inbox-desktop.png', full_page=True)

                mobile = browser.new_page(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True)
                mobile.on('pageerror', lambda error: errors.append(str(error)))
                mobile.goto(url)
                expect(mobile.locator('#unread-count')).to_have_text('5')
                widths = mobile.evaluate("() => [document.documentElement.clientWidth, document.documentElement.scrollWidth]")
                assert widths == [390, 390], widths
                mobile.screenshot(path=logs / 'web-inbox-mobile.png', full_page=True)
                mobile.locator('.message').first.click()
                expect(mobile.locator('#detail-project')).to_have_text('桌面消息中心')
                expect(mobile.locator('.feed')).to_be_hidden()
                mobile.locator('#back').click()
                expect(mobile.locator('.feed')).to_be_visible()
                mobile.close()

                desktop.locator('#mark-all').click()
                expect(desktop.locator('#unread-count')).to_have_text('0')
                events.extend([event(7, 'waiting_resolved', '', '', f'{6:032x}'),
                               event(8, 'ready', '新消息', '轮询后自动显示。')])
                expect(desktop.locator('#unread-count')).to_have_text('1', timeout=17_000)
                expect(desktop.locator('#waiting-count')).to_have_text('0')
                mode['error'] = InboxError(HTTPStatus.BAD_GATEWAY, 'upstream_unavailable')
                desktop.locator('#refresh').click()
                expect(desktop.locator('#connection-label')).to_have_text('同步失败')
                expect(desktop.locator('.message')).to_have_count(6)
                mode['error'] = None
                desktop.locator('#refresh').click()
                expect(desktop.locator('#connection-label')).to_have_text('已连接')
                mode['error'] = InboxError(HTTPStatus.UNAUTHORIZED, 'authorization_rejected')
                desktop.locator('#refresh').click()
                expect(desktop.locator('#connection-label')).to_have_text('未配对')
                expect(desktop.locator('.message')).to_have_count(0)
                assert not errors, errors
                desktop.close()
                mode['error'] = None
                check_desktop_notifications(browser, url, events)
                browser.close()
            print('Browser acceptance: inbox, auto-poll, offline, 390px layout and desktop notification API behavior OK')
        finally:
            server.shutdown()
            worker.join(timeout=3)


if __name__ == '__main__':
    run()
