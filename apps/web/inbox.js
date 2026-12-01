const POLL_MS = 12_000;
const LIST_STEP = 40;
const READ_KEY = 'tomato-pimessage-web.read.v1';
const DESKTOP_KEY = 'tomato-pimessage-web.desktop.v1';
const ALERTS_DB = 'tomato-pimessage-web.alerts.v1';
const ALERTS_STORE = 'delivery';
const desktopSupported = window.isSecureContext && typeof window.Notification?.requestPermission === 'function';
const LABELS = {ready: '本轮结束', failed: '本轮出错', cancelled: '已取消', waiting: '需要你操作', waiting_resolved: '等待已解除'};
const EVENT_ID = /^[a-f0-9-]{32,64}$/;
const $ = id => document.getElementById(id);
const time = new Intl.DateTimeFormat('zh-CN', {hour: '2-digit', minute: '2-digit', hour12: false});
const fullTime = new Intl.DateTimeFormat('zh-CN', {year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false});
const sameDay = (a, b) => new Date(a).toDateString() === new Date(b).toDateString();
const mobile = matchMedia('(max-width: 700px)');
const filters = Array.from(document.querySelectorAll('[data-filter]'));
const state = {events: new Map(), cursor: 0, selected: null, filter: 'all', query: '', limit: LIST_STEP,
  checkedAt: 0, error: '', connection: '', historyGap: false, busy: false, refreshing: false, storageIssue: false};
let timer;
let read = new Set();
let previousListKey = '';
let desktopEnabled = false;
let desktopPending = false;
let desktopFeedback = '';
let alertDatabase;
let fallbackAlerted = new Set();

function storedRead() {
  try {
    const value = JSON.parse(localStorage.getItem(READ_KEY) || '[]');
    return (Array.isArray(value) ? value : []).filter(id => typeof id === 'string' && EVENT_ID.test(id));
  } catch {
    state.storageIssue = true;
    return [];
  }
}
read = new Set(storedRead());

function markRead(ids) {
  read = new Set([...storedRead(), ...read, ...ids]);
  try {
    localStorage.setItem(READ_KEY, JSON.stringify([...read].slice(-2000)));
  } catch {
    state.storageIssue = true;
  }
}

function text(node, value) {
  if (node.textContent !== value) node.textContent = value;
}

function loadDesktopPreference() {
  try { desktopEnabled = localStorage.getItem(DESKTOP_KEY) === 'on'; } catch { /* Keep the in-memory preference. */ }
}
loadDesktopPreference();

function renderDesktop() {
  const permission = desktopSupported ? Notification.permission : 'unavailable';
  const active = permission === 'granted' && desktopEnabled;
  $('desktop-notify').disabled = desktopPending || permission === 'unavailable' || permission === 'denied';
  text($('desktop-notify-label'), active ? '关闭桌面通知' : '开启桌面通知');
  text($('desktop-notify-status'), permission === 'unavailable' ? '此浏览器不支持桌面通知。'
    : permission === 'denied' ? '通知已被浏览器阻止，请在地址栏的网站设置中允许通知。'
    : desktopPending ? '请在浏览器提示中选择「允许」。'
    : desktopFeedback || (active ? '已开启 · 保持页面打开，切到其他应用也能收到。' : '开启后，新消息会弹出系统提醒。'));
}

async function toggleDesktop() {
  if (!desktopSupported || desktopPending || Notification.permission === 'denied') return;
  const turnOn = !canNotify();
  desktopFeedback = '';
  desktopPending = true;
  renderDesktop();
  try {
    const permission = Notification.permission === 'default' ? await Notification.requestPermission() : Notification.permission;
    if (permission === 'granted') {
      desktopEnabled = turnOn;
      try { localStorage.setItem(DESKTOP_KEY, desktopEnabled ? 'on' : 'off'); }
      catch { desktopFeedback = '浏览器无法保存设置，此更改仅对当前页面有效。'; }
    } else if (permission === 'default') {
      desktopFeedback = '尚未授权，可以再次点击开启。';
    }
  } catch {
    desktopFeedback = '无法请求通知权限，请检查浏览器设置。';
  } finally {
    desktopPending = false;
    renderDesktop();
  }
}

function canNotify() {
  return desktopEnabled && desktopSupported && Notification.permission === 'granted';
}

function unalerted(events, alerted) {
  const seen = new Set([...read, ...storedRead()]);
  return events.filter(e => !alerted.has(e.eventId) && !seen.has(e.eventId));
}

function openAlertDatabase() {
  return alertDatabase ??= new Promise((resolve, reject) => {
    const request = indexedDB.open(ALERTS_DB, 1);
    request.onupgradeneeded = () => request.result.createObjectStore(ALERTS_STORE);
    request.onerror = () => reject(request.error);
    request.onsuccess = () => {
      const db = request.result;
      db.onversionchange = () => { db.close(); alertDatabase = undefined; };
      resolve(db);
    };
  });
}

async function claimAlerts(events) {
  const db = await openAlertDatabase();
  return new Promise((resolve, reject) => {
    // An atomic transaction prevents duplicate alerts from separate tab processes.
    const transaction = db.transaction(ALERTS_STORE, 'readwrite');
    const store = transaction.objectStore(ALERTS_STORE);
    const request = store.get('ids');
    let pending = [];
    request.onsuccess = () => {
      if (!canNotify()) return;
      const alerted = new Set(Array.isArray(request.result) ? request.result : []);
      pending = unalerted(events, alerted);
      if (pending.length) store.put([...alerted, ...pending.map(e => e.eventId)].slice(-2000), 'ids');
    };
    transaction.oncomplete = () => resolve(pending);
    transaction.onabort = () => reject(transaction.error);
  });
}

async function notifyDesktop(events) {
  if (!events.length || !canNotify()) return;
  let pending;
  try {
    pending = await claimAlerts(events);
  } catch {
    // Restricted storage should not disable notifications in the current tab.
    pending = unalerted(events, fallbackAlerted);
    fallbackAlerted = new Set([...fallbackAlerted, ...pending.map(e => e.eventId)].slice(-2000));
  }
  if (!pending.length || !canNotify()) return;
  const latest = pending.at(-1);
  const project = latest.project || '未命名项目';
  const kind = LABELS[latest.kind];
  const batch = pending.length > 1;
  const failed = () => {
    desktopFeedback = '浏览器未能显示通知，请检查浏览器和 Windows 通知设置。';
    renderDesktop();
  };
  try {
    const toast = new Notification(batch ? `Tomato PiMessage · ${pending.length} 条新消息` : `Tomato PiMessage · ${kind}`, {
      body: batch ? `最新：${project} · ${kind}` : project,
      icon: '/icon.svg', tag: `pi-notify-${latest.eventId}`,
    });
    toast.addEventListener('error', failed);
    toast.addEventListener('click', event => {
      event.preventDefault();
      window.focus();
      toast.close();
      if (state.events.has(latest.eventId)) select(latest.eventId, true);
    });
  } catch {
    failed();
  }
}

function badge(node, kind) {
  node.dataset.kind = kind;
  text(node, LABELS[kind]);
}

function makeRow(event) {
  const fragment = $('message-template').content.cloneNode(true);
  const button = fragment.querySelector('button');
  const unread = !read.has(event.eventId);
  const when = sameDay(event.receivedAt, Date.now()) ? time.format(event.receivedAt) : fullTime.format(event.receivedAt);
  button.dataset.eventId = event.eventId;
  button.classList.toggle('is-unread', unread);
  if (event.eventId === state.selected) button.setAttribute('aria-current', 'true');
  const project = event.project || '未命名项目';
  button.setAttribute('aria-label', `${unread ? '未读，' : ''}${project}，${LABELS[event.displayKind]}，${when}`);
  fragment.querySelector('.message-project').textContent = project;
  const stamp = fragment.querySelector('time');
  stamp.textContent = when;
  stamp.dateTime = new Date(event.receivedAt).toISOString();
  badge(fragment.querySelector('.kind'), event.displayKind);
  fragment.querySelector('.message-preview').textContent = event.summary || '无正文摘要';
  return fragment;
}

function resolvedIds(events) {
  return new Set([...events.values()].filter(e => e.kind === 'waiting_resolved').map(e => e.relatesTo));
}

function render() {
  renderDesktop();
  const closed = resolvedIds(state.events);
  const visible = [...state.events.values()].filter(e => e.kind !== 'waiting_resolved')
    .sort((a, b) => b.seq - a.seq)
    .map(e => ({...e, displayKind: e.kind === 'waiting' && closed.has(e.eventId) ? 'waiting_resolved' : e.kind}));
  const unread = visible.filter(e => !read.has(e.eventId)).length;
  const waiting = visible.filter(e => e.displayKind === 'waiting').length;
  const hasData = state.checkedAt !== 0;
  const selected = visible.find(e => e.eventId === state.selected);
  if (!selected) state.selected = null;
  text($('unread-count'), hasData ? String(unread) : '—');
  text($('waiting-count'), hasData ? String(waiting) : '—');
  text($('last-sync'), hasData ? time.format(state.checkedAt) : '—');
  text($('total-label'), hasData ? `${visible.length} 条通知 · 最新在前` : '查看 Tomato PiMessage 通知摘要');
  $('mark-all').disabled = unread === 0;
  $('refresh').disabled = state.busy;
  $('refresh').setAttribute('aria-busy', String(state.refreshing));
  $('connection').dataset.state = state.error ? 'error' : hasData ? 'online' : 'busy';
  text($('connection-label'), state.error ? state.connection : hasData ? '已连接' : '正在检查');
  const notices = [state.error, state.historyGap && '部分旧通知已不在服务的保留范围内。',
    state.storageIssue && '浏览器无法保存已读状态，本次仍可查看消息。'].filter(Boolean);
  text($('notice'), notices.join(' '));
  $('notice').hidden = !notices.length;
  const title = 'Tomato PiMessage · 本地消息中心';
  document.title = unread ? `(${unread}) ${title}` : title;

  const headline = state.error ? (hasData ? '暂时无法同步，以下是上次收到的消息。' : '暂时无法检查消息，请查看连接提示。')
    : hasData ? (unread ? `你有 ${unread} 条未读消息。` : '没有未读消息。') : '正在检查有没有新消息…';
  const lead = $('headline');
  if (lead.textContent !== headline) {
    if (!state.error && unread) {
      const count = document.createElement('strong');
      count.textContent = String(unread);
      lead.replaceChildren('你有 ', count, ' 条未读消息。');
    } else {
      text(lead, headline);
    }
  }

  const query = state.query;
  const matching = visible.filter(e => (state.filter !== 'unread' || !read.has(e.eventId))
    && (state.filter !== 'waiting' || e.displayKind === 'waiting')
    && (!query || [e.project, e.summary, e.computer, e.session, LABELS[e.displayKind]].some(s => s.toLowerCase().includes(query))));
  const rows = matching.slice(0, state.limit);
  const listKey = JSON.stringify(rows.map(e => [e.eventId, e.displayKind, read.has(e.eventId), sameDay(e.receivedAt, Date.now()), e.eventId === state.selected]));
  if (listKey !== previousListKey) {
    const list = $('message-list');
    const focused = list.contains(document.activeElement) ? document.activeElement.dataset.eventId : null;
    list.replaceChildren(...rows.map(makeRow));
    if (focused) (list.querySelector(`[data-event-id="${focused}"]`) || filters.find(b => b.dataset.filter === state.filter)).focus({preventScroll: true});
    previousListKey = listKey;
  }
  $('more-wrap').hidden = matching.length <= rows.length;
  $('feed-state').hidden = rows.length > 0;
  const empty = !hasData ? (state.error ? ['暂不可用', '连接恢复后会重新检查消息。'] : ['正在同步', '请稍等，正在检查 Tomato PiMessage 收件箱。'])
    : query ? ['没有匹配的消息', '换一个关键词试试。']
    : state.filter === 'unread' ? ['没有未读消息', '全部消息仍可在「全部」里查看。']
    : state.filter === 'waiting' ? ['没有待处理事项', 'Pi 需要你操作时，提醒会出现在这里。']
    : ['收件箱暂时为空', 'Pi 发出新提醒后会自动显示在这里。'];
  text($('feed-title'), empty[0]);
  text($('feed-copy'), empty[1]);
  $('detail-empty').hidden = Boolean(selected);
  $('detail-content').hidden = !selected;
  if (selected) {
    text($('detail-project'), selected.project || '未命名项目');
    badge($('detail-kind'), selected.displayKind);
    text($('detail-summary'), selected.summary || '这条消息没有正文摘要。');
    text($('detail-time'), fullTime.format(selected.receivedAt));
    text($('detail-computer'), selected.computer || '未提供');
    text($('detail-session'), selected.session || '未提供');
  }
}

function validPage(page) {
  return page && Number.isSafeInteger(page.latestSeq) && page.latestSeq >= 0
    && Number.isSafeInteger(page.oldestSeq) && page.oldestSeq > 0 && page.oldestSeq <= page.latestSeq + 1
    && typeof page.hasMore === 'boolean' && typeof page.truncated === 'boolean'
    && Array.isArray(page.events) && page.events.length <= 100 && page.events.every(e => e && EVENT_ID.test(e.eventId)
      && typeof e.eventId === 'string' && Object.hasOwn(LABELS, e.kind) && Number.isSafeInteger(e.seq)
      && e.seq >= page.oldestSeq && e.seq <= page.latestSeq && Number.isSafeInteger(e.receivedAt)
      && e.receivedAt >= 0 && e.receivedAt <= 8640000000000000
      && ['project', 'summary', 'computer', 'session'].every(key => typeof e[key] === 'string'));
}

async function poll() {
  let cursor = state.cursor;
  let events = new Map(state.events);
  let historyGap = state.historyGap;
  let reset = false;
  for (let n = 0; n < 15; n++) {
    const response = await fetch(`/api/events?after=${cursor}`, {
      headers: {'X-Pi-Inbox': '1'}, cache: 'no-store', signal: AbortSignal.timeout(11_000),
    });
    const data = await response.json();
    if (!response.ok) throw Object.assign(new Error(data.error), {status: response.status});
    if (!validPage(data)) throw new Error('invalid_response');
    if (data.latestSeq < cursor) {
      // The server's store was replaced. Its response starts from 0 in this case.
      events = new Map();
      cursor = 0;
      reset = true;
    }
    if (data.truncated) historyGap = true;
    for (const [id, event] of events) if (event.seq < data.oldestSeq) events.delete(id);
    for (const event of data.events) {
      if (event.seq <= cursor) throw new Error('invalid_response');
      events.set(event.eventId, event);
      cursor = event.seq;
    }
    if (!data.hasMore) return {events, cursor: data.latestSeq, historyGap, reset};
    if (!data.events.length) throw new Error('invalid_response');
  }
  throw new Error('invalid_response');
}

async function sync(userRequested = false) {
  if (state.busy) return;
  clearTimeout(timer);
  state.busy = true;
  state.refreshing = userRequested || !state.checkedAt;
  render();
  try {
    const previousCursor = state.cursor;
    const firstSync = !state.checkedAt;
    const {reset, ...page} = await poll();
    Object.assign(state, page, {checkedAt: Date.now(), error: '', connection: ''});
    if (!firstSync && !reset && state.cursor > previousCursor && canNotify()) {
      const closed = resolvedIds(state.events);
      const newEvents = [...state.events.values()].filter(e => e.seq > previousCursor && e.kind !== 'waiting_resolved'
        && !(e.kind === 'waiting' && closed.has(e.eventId))).sort((a, b) => a.seq - b.seq);
      void notifyDesktop(newEvents);
    }
  } catch (error) {
    if (error.status === 401) {
      Object.assign(state, {events: new Map(), cursor: 0, checkedAt: 0, historyGap: false});
      state.connection = '未配对';
      state.error = '请在本机项目目录运行 python -B scripts/web_inbox.py pair，再点击刷新。';
    } else if (error.message === 'credential_unavailable') {
      Object.assign(state, {events: new Map(), cursor: 0, checkedAt: 0, historyGap: false});
      state.connection = '凭据不可用';
      state.error = '无法读取本机配对凭据。请使用完成配对的系统用户运行收件箱。';
    } else {
      state.connection = '同步失败';
      state.error = '无法连接 Tomato PiMessage 或读取通知。请检查网络，页面会自动重试。';
    }
  } finally {
    state.busy = false;
    state.refreshing = false;
    render();
    timer = setTimeout(sync, POLL_MS);
  }
}

function select(id, focusDetail = false) {
  state.selected = id;
  markRead([id]);
  render();
  if (focusDetail || mobile.matches || !$('message-list').querySelector(`[data-event-id="${id}"]`)) $('detail-project').focus();
}

$('message-list').addEventListener('click', event => {
  const button = event.target.closest('[data-event-id]');
  if (button) select(button.dataset.eventId);
});
$('back').addEventListener('click', () => {
  const id = state.selected;
  state.selected = null;
  render();
  ($('message-list').querySelector(`[data-event-id="${id}"]`) || filters.find(b => b.dataset.filter === state.filter)).focus();
});
$('refresh').addEventListener('click', () => sync(true));
$('desktop-notify').addEventListener('click', toggleDesktop);
$('mark-all').addEventListener('click', () => {
  markRead([...state.events.values()].filter(e => e.kind !== 'waiting_resolved').map(e => e.eventId));
  render();
});
$('more').addEventListener('click', () => {
  const next = state.limit;
  state.limit += LIST_STEP;
  render();
  $('message-list').children[next]?.querySelector('button').focus();
});
for (const button of filters) button.addEventListener('click', () => {
  for (const b of filters) b.setAttribute('aria-pressed', String(b === button));
  Object.assign(state, {filter: button.dataset.filter, limit: LIST_STEP, selected: null});
  render();
});
$('search').addEventListener('input', event => {
  Object.assign(state, {query: event.target.value.trim().toLowerCase(), selected: null, limit: LIST_STEP});
  render();
});
window.addEventListener('storage', event => {
  if (event.key === DESKTOP_KEY || event.key === null) {
    loadDesktopPreference();
    desktopFeedback = '';
    renderDesktop();
  }
  if (event.key === READ_KEY || event.key === null) {
    read = new Set(storedRead());
    render();
  }
});
document.addEventListener('visibilitychange', () => { if (!document.hidden) sync(); });
window.addEventListener('focus', renderDesktop);
window.addEventListener('online', () => sync());
sync();
