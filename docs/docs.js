"use strict";

const root = document.documentElement;
const themeButton = document.querySelector("#toggle-theme");
const toast = document.querySelector("#toast");
const copyStatus = document.querySelector("#copy-status");
const themeKey = "aytube-docs-theme";
const copyTimers = new WeakMap();
let toastTimer;

function notify(message) {
  toast.textContent = copyStatus.textContent = message;
  toast.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    toast.hidden = true;
    copyStatus.textContent = "";
  }, 2000);
}

async function copyText(text, button, source) {
  try {
    await navigator.clipboard.writeText(text);
    if (button) {
      const original = button.dataset.copyLabel || button.textContent;
      button.dataset.copyLabel = original;
      clearTimeout(copyTimers.get(button));
      button.textContent = "Copied";
      copyTimers.set(button, setTimeout(() => { button.textContent = original; }, 1500));
    }
    notify("Copied to clipboard");
  } catch {
    if (source) {
      const range = document.createRange();
      range.selectNodeContents(source);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
    }
    notify(source ? "Text selected. Copy it from the selection." : "Clipboard access is unavailable.");
  }
}

function activate(buttons, selected) {
  for (const button of buttons) {
    const active = button === selected;
    button.classList.toggle("is-active", active);
    button.setAttribute("aria-pressed", String(active));
  }
}

window.AyTubeDocs = { activate, copyText };

try {
  const savedTheme = localStorage.getItem(themeKey);
  if (savedTheme === "light" || savedTheme === "dark") root.dataset.theme = savedTheme;
} catch {
  // A storage restriction does not affect the theme of this page.
}

function syncThemeButton() {
  const dark = root.dataset.theme === "dark";
  themeButton.setAttribute("aria-pressed", String(dark));
  themeButton.title = dark ? "Switch to light theme" : "Switch to dark theme";
}
syncThemeButton();
themeButton.hidden = false;
themeButton.addEventListener("click", () => {
  root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
  syncThemeButton();
  try { localStorage.setItem(themeKey, root.dataset.theme); } catch {}
});

const navigation = Array.from(document.querySelectorAll(".side-nav a"));
const progress = document.querySelector("#rgb-progress");
function updateScroll() {
  const scrollTop = window.scrollY;
  const distance = root.scrollHeight - window.innerHeight;
  progress.style.transform = "scaleX(" + (distance > 0 ? Math.max(0, Math.min(scrollTop / distance, 1)) : 0) + ")";
  let section = "overview";
  for (const candidate of document.querySelectorAll(".doc-section[id]")) {
    if (candidate.getBoundingClientRect().top > 125) break;
    section = candidate.id;
  }
  for (const link of navigation) {
    if (link.hash === "#" + section) link.setAttribute("aria-current", "location");
    else link.removeAttribute("aria-current");
  }
}

let scrollFrame;
window.addEventListener("scroll", () => {
  if (scrollFrame) return;
  scrollFrame = requestAnimationFrame(() => {
    scrollFrame = undefined;
    updateScroll();
  });
}, { passive: true });
window.addEventListener("resize", updateScroll);
updateScroll();

for (const snippet of document.querySelectorAll(".snippet")) {
  const code = snippet.querySelector("code");
  if (!code) continue;
  const button = document.createElement("button");
  button.className = "copy-button";
  button.type = "button";
  button.textContent = "Copy";
  button.setAttribute("aria-label", "Copy code");
  button.addEventListener("click", () => copyText(code.textContent, button, code));
  snippet.append(button);
}

for (const button of document.querySelectorAll("[data-copy-target]")) {
  button.addEventListener("click", () => {
    const source = document.getElementById(button.dataset.copyTarget);
    copyText(source.textContent, button, source);
  });
}

const heroOutput = document.querySelector("#hero-term-body");
const heroCopy = document.querySelector("#hero-term-copy");
const heroTabs = document.querySelectorAll(".term-tab");
const heroExamples = {
  get: ["aytube get dQw4w9WgXcQ -f 251 --json", '{\n  "itag": 251,\n  "quality": "high",\n  "container": "webm",\n  "audio_codec": "opus"\n}'],
  list: ["aytube list dQw4w9WgXcQ", "#   ITAG    RES      CODEC\n1     18    360p     avc1\n2    137    1080p    avc1\n3    251    high     opus"],
  download: ["aytube download dQw4w9WgXcQ -f 18 -o video.mp4", "Fetching dQw4w9WgXcQ (18)...\nSaved to: video.mp4"],
  python: ['from aytube import get_stream_url\n\nstream = get_stream_url("dQw4w9WgXcQ", quality=251)\nprint(stream.itag, stream.container)', "251 webm"],
};
let heroCommand = "get";
for (const button of heroTabs) {
  button.addEventListener("click", () => {
    activate(heroTabs, button);
    heroCommand = button.dataset.term;
    const [command, output] = heroExamples[heroCommand];
    heroOutput.textContent = (heroCommand === "python" ? "" : "$ ") + command + "\n" + output;
  });
}
heroCopy.hidden = false;
heroCopy.addEventListener("click", () => copyText(heroExamples[heroCommand][0], heroCopy));

for (const group of document.querySelectorAll(".card-switch")) {
  const tabs = group.querySelectorAll("button");
  for (const tab of tabs) {
    tab.setAttribute("aria-pressed", String(tab.classList.contains("is-active")));
    tab.addEventListener("click", () => {
      activate(tabs, tab);
      const snippet = document.querySelector('[data-card-body="' + tab.dataset.card + '"]');
      snippet.querySelector("code").textContent = snippet.dataset[tab.dataset.lang];
    });
  }
}

const filterButtons = document.querySelectorAll("#cli-filters button");
const commandCards = document.querySelectorAll(".command-list .command");
function filterCommands(filter) {
  const selected = Array.from(filterButtons).find(button => button.dataset.filter === filter);
  activate(filterButtons, selected);
  for (const card of commandCards) card.hidden = filter !== "all" && card.dataset.category !== filter;
}
for (const button of filterButtons) button.addEventListener("click", () => filterCommands(button.dataset.filter));
filterCommands("all");

const searchButton = document.querySelector("#open-search");
const searchDialog = document.querySelector("#search-dialog");
const searchInput = document.querySelector("#search-input");
const searchResults = document.querySelector("#search-results");
const emptyMessage = document.querySelector("#search-empty");
const searchEntries = [
  ...navigation.map(link => {
    const section = document.getElementById(link.hash.slice(1));
    const keywords = link.hash === "#options" ? section.textContent : section.dataset.search || "";
    return { href: link.hash, title: link.textContent, keywords };
  }),
  ...Array.from(commandCards, card => ({
    href: "#" + card.id,
    title: card.querySelector("h3").textContent,
    keywords: card.dataset.search,
  })),
];

function displaySearchResults() {
  const query = searchInput.value.toLowerCase().trim().split(/\s+/).filter(Boolean);
  const matches = searchEntries.filter(entry => {
    const searchable = (entry.title + " " + entry.keywords).toLowerCase();
    return query.every(term => searchable.includes(term));
  }).slice(0, 10);
  searchResults.replaceChildren(...matches.map(entry => {
    const item = document.createElement("li");
    const link = document.createElement("a");
    link.textContent = entry.title;
    link.href = entry.href;
    item.append(link);
    return item;
  }));
  emptyMessage.hidden = matches.length > 0;
}

function openSearch() {
  if (searchDialog.open) return;
  searchInput.value = "";
  displaySearchResults();
  searchDialog.showModal();
  searchInput.focus();
}

searchButton.hidden = false;
searchButton.addEventListener("click", openSearch);
searchDialog.addEventListener("keydown", event => {
  if (event.key !== "Escape") return;
  event.preventDefault();
  searchDialog.close();
});
searchInput.addEventListener("input", displaySearchResults);
searchInput.addEventListener("keydown", event => {
  const first = searchResults.querySelector("a");
  if (!first) return;
  if (event.key === "Enter") {
    event.preventDefault();
    first.click();
  } else if (event.key === "ArrowDown") {
    event.preventDefault();
    first.focus();
  }
});
searchResults.addEventListener("click", event => {
  const link = event.target.closest("a");
  if (!link) return;
  if (link.hash.startsWith("#command-")) filterCommands("all");
  searchDialog.close();
});
document.addEventListener("keydown", event => {
  if (event.target.closest("input, textarea, select, [contenteditable]")) return;
  if (event.key === "/" && !event.ctrlKey && !event.metaKey && !event.altKey) {
    event.preventDefault();
    openSearch();
  }
});
const API_SNIPPETS = {
  core: `from aytube import download, get_metadata, get_stream_url, list_formats, search

video_id = "dQw4w9WgXcQ"
formats = list_formats(video_id)
stream = get_stream_url(video_id, quality="1080p")
audio = get_stream_url(video_id, quality=251, audio_only=True)
path = download(video_id, output="downloads/", quality="720p")
metadata = get_metadata(video_id)
results = search("lofi hip hop", max_results=5)`,

  discover: `from aytube import get_channel_info, get_chapters, get_related_videos, list_playlist, list_subtitles

captions = list_subtitles("dQw4w9WgXcQ")
chapters = get_chapters("aircAruvnKk")
related = get_related_videos("dQw4w9WgXcQ", max_results=5)
playlist = list_playlist("PLZHQObOWTQDNU6R1_67000Dx_ZCJB-3pi", max_results=10)
channel = get_channel_info("@RickAstleyYT")`,

  batch: `from aytube import batch_download, download_with_resume, get_stream_url

stream = get_stream_url("dQw4w9WgXcQ", quality=18, cookies_file="cookies.txt")
resumed_path = download_with_resume(stream.url, "partial-video.mp4")

results = batch_download(
    ["dQw4w9WgXcQ", "aircAruvnKk"],
    quality="720p",
    output_dir="downloads/",
    concurrent=2,
)`,

  images: `from aytube import download_thumbnail, get_channel_avatar, get_thumbnails, set_config

thumbs = get_thumbnails("dQw4w9WgXcQ")
jpg_path = download_thumbnail("dQw4w9WgXcQ", output="thumb.jpg")
webp_path = download_thumbnail("dQw4w9WgXcQ", output="thumb.webp", prefer_webp=True)
avatar_path = get_channel_avatar("@RickAstleyYT", output="avatars/")
set_config("default_quality", "1080p")`,
};

const apiTabs = document.querySelectorAll(".api-tab");
const apiCode = document.querySelector("#api-panel-code code");
activate(apiTabs, apiTabs[0]);
for (const tab of apiTabs) {
  tab.addEventListener("click", () => {
    activate(apiTabs, tab);
    apiCode.textContent = API_SNIPPETS[tab.dataset.api];
  });
}
