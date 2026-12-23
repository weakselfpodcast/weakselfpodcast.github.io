import { Player, Chapter } from './shikwasa/shikwasa.es.js';

const root = document.querySelector('#listen');
const duration = Number(root.dataset.duration);
const marks = JSON.parse(root.dataset.chapters) || [];
const chapters = marks.map(([ms, title], index) => ({
  title: title || `章節 ${index + 1}`,
  startTime: ms / 1000,
  endTime: index + 1 < marks.length ? marks[index + 1][0] / 1000 : duration
}));

// Shikwasa 2.2.1 interpolates these values in HTML and double-quoted attributes.
function escapeTitle(text) {
  return text.replaceAll('&', '&amp;').replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;').replaceAll('"', '&quot;');
}

if (chapters.length) Player.use(Chapter);
const player = new Player({
  container: root, fixed: { type: 'static' }, theme: 'dark', themeColor: '#ff89b9',
  speedOptions: [0.75, 1, 1.25, 1.5, 1.75, 2], autoPlay: false, preload: 'none',
  audio: {
    src: root.dataset.src, cover: '/og_image.jpg', title: escapeTitle(root.dataset.title),
    artist: 'weak self podcast', duration,
    chapters: chapters.map(c => ({ ...c, title: escapeTitle(c.title) }))
  }
});

const el = selector => root.querySelector(selector);
function label(target, text) {
  target.setAttribute('aria-label', text);
  target.title = text;
}
for (const [selector, text] of Object.entries({
  '.shk-btn_speed': '播放速度', '.shk-btn_backward': '倒轉 10 秒', '.shk-btn_forward': '快轉 10 秒',
  '.shk-btn_volume': '切換靜音', '.shk-bar-handle': '跳轉播放進度', '.shk-bar': '播放進度',
  '.shk-bar_loaded': '載入進度', '.shk-bar_played': '已播放'
})) label(el(selector), text);
el('.shk-visuallyhidden').textContent = '載入中';
const controls = el('.shk-controls_basic');
const playButton = el('.shk-btn_toggle');
el('.shk-btn_more').hidden = true;
el('.shk-controls_extra').hidden = true;
label(playButton, '播放');
player.on('play', () => label(playButton, '暫停'));
player.on('pause', () => label(playButton, '播放'));
if (chapters.length) {
  setupPanel();
  setupNotes();
}
controls.append(el('.shk-btn_volume'));

function setupPanel() {
  const chapterButton = el('.shk-btn_chapter');
  const closeButton = el('.shk-btn_close');
  const panel = el('.shk-chapter');
  controls.append(chapterButton);
  label(chapterButton, '章節');
  label(closeButton, '關閉章節');
  panel.id = 'chapter-list';
  chapterButton.setAttribute('aria-controls', panel.id);
  chapterButton.setAttribute('aria-expanded', 'false');
  function closeChapters() {
    if (root.querySelector('[data-show-chapter]')) closeButton.click();
  }
  root.querySelectorAll('.shk-chapter_btn').forEach((button, i) => {
    label(button, '播放 ' + chapters[i].title);
    button.addEventListener('click', () => {
      closeChapters();
      chapterButton.focus({ preventScroll: true });
    });
  });
  chapterButton.addEventListener('click', () => {
    const open = !!root.querySelector('[data-show-chapter]');
    chapterButton.setAttribute('aria-expanded', String(open));
    if (!open) return;
    if (root.getBoundingClientRect().top > window.innerHeight / 3) {
      root.scrollIntoView({ block: 'start' });
    }
    const bottom = root.getBoundingClientRect().bottom;
    panel.style.maxHeight = Math.max(126, window.innerHeight - bottom - 16) + 'px';
    const current = panel.querySelector('[data-active]') || panel.querySelector('li');
    const list = el('.shk-chapter_main');
    list.scrollTop = current.offsetTop - list.querySelector('li').offsetTop;
  });
  closeButton.addEventListener('click', () => chapterButton.setAttribute('aria-expanded', 'false'));
  document.addEventListener('click', e => {
    if (!root.contains(e.target)) closeChapters();
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && root.querySelector('[data-show-chapter]')) {
      closeChapters();
      chapterButton.focus({ preventScroll: true });
    }
  });
}

function formatTime(seconds) {
  const hours = Math.floor(seconds / 3600);
  const parts = [Math.floor(seconds / 60) % 60, Math.floor(seconds % 60)];
  if (hours) parts.unshift(hours);
  return parts.map(n => String(n).padStart(2, '0')).join(':');
}

function setupNotes() {
  const post = root.closest('.post-container');
  const buttons = new Map();
  function addCue(li, time, title, i) {
    const button = document.createElement('button');
    button.className = 'cue';
    button.type = 'button';
    const stamp = document.createElement('span');
    stamp.className = 'timestamp';
    stamp.textContent = time;
    const caption = document.createElement('span');
    caption.textContent = title;
    button.append(stamp, caption);
    button.addEventListener('click', () => player.updateChapter(i));
    li.parentElement.classList.add('timed-notes');
    li.replaceChildren(button);
    buttons.set(i, button);
  }

  // Keep the original sections on pages with timecodes. Never turn a link into a button.
  for (const li of post.querySelectorAll(':scope > ul > li')) {
    const match = li.textContent.trim().match(/^((?:\d+:)?\d+:\d\d)\s+(.+)$/);
    if (!match || li.childElementCount) continue;
    const seconds = match[1].split(':').reduce((t, n) => t * 60 + Number(n), 0);
    const index = chapters.findIndex(c => Math.floor(c.startTime) === seconds);
    if (index >= 0) addCue(li, match[1], match[2], index);
  }

  // Older posts have untimed prose and links. Provide the missing MP3 markers separately.
  if (buttons.size < chapters.length) {
    const section = document.createElement('details');
    section.className = 'episode-chapters';
    section.open = true;
    const summary = document.createElement('summary');
    summary.textContent = '章節';
    const list = document.createElement('ul');
    section.append(summary, list);
    chapters.forEach((chapter, i) => {
      if (buttons.has(i)) return;
      const li = document.createElement('li');
      list.append(li);
      addCue(li, formatTime(chapter.startTime), chapter.title, i);
    });
    post.insertBefore(section, post.querySelector(':scope > h2'));
  }

  let active;
  function showChapter(chapter) {
    const i = player.chapters.indexOf(chapter);
    if (active === i) return;
    buttons.get(active)?.removeAttribute('aria-current');
    buttons.get(i)?.setAttribute('aria-current', 'time');
    el('.shk-artist').textContent = chapters[i]?.title || 'weak self podcast';
    active = i;
  }
  player.on('chapterchange', ({ newVal }) => showChapter(newVal));
}
