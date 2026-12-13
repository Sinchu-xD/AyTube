"use strict";

const root = document.documentElement;
const themeButton = document.querySelector("#toggle-theme");
const themeKey = "aytube-docs-theme";
const toast = document.querySelector("#toast");
const copyStatus = document.querySelector("#copy-status");
let toastTimer;

function notify(message) {
  copyStatus.textContent = message;
  toast.textContent = message;
  toast.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    toast.hidden = true;
    copyStatus.textContent = "";
  }, 1900);
}

async function copyText(text, trigger) {
  try {
    await navigator.clipboard.writeText(text);
    if (trigger) {
      const prev = trigger.textContent;
      trigger.textContent = "Copied!";
      setTimeout(() => { trigger.textContent = prev; }, 1400);
    }
    notify("Copied to clipboard");
  } catch {
    notify("Clipboard unavailable — select text to copy");
  }
}

// Theme toggle (defaults to neon dark)
try {
  const saved = localStorage.getItem(themeKey);
  if (saved === "light" || saved === "dark") root.dataset.theme = saved;
} catch {
  // Ignore storage restrictions
}

function syncThemeButton() {
  const isDark = root.dataset.theme !== "light";
  themeButton.setAttribute("aria-pressed", String(isDark));
  themeButton.title = isDark ? "Switch to light theme" : "Switch to neon dark theme";
}
syncThemeButton();
themeButton.hidden = false;
themeButton.addEventListener("click", () => {
  root.dataset.theme = root.dataset.theme === "light" ? "dark" : "light";
  syncThemeButton();
  try { localStorage.setItem(themeKey, root.dataset.theme); } catch {}
});

// Scroll progress bar + reveal + active nav
const progressBar = document.querySelector("#rgb-progress");
const navLinks = Array.from(document.querySelectorAll(".side-nav a"));

function updateScrollUI() {
  const scrollable = document.documentElement.scrollHeight - window.innerHeight;
  const pct = scrollable > 0 ? Math.min(100, Math.max(0, (window.scrollY / scrollable) * 100)) : 0;
  progressBar.style.width = `${pct.toFixed(1)}%`;
}
window.addEventListener("scroll", updateScrollUI, { passive: true });
updateScrollUI();

const revealObserver = new IntersectionObserver(entries => {
  for (const entry of entries) {
    if (entry.isIntersecting) {
      entry.target.classList.add("is-visible");
      if (entry.target.id) {
        for (const link of navLinks) {
          if (link.hash === `#${entry.target.id}`) link.setAttribute("aria-current", "location");
          else link.removeAttribute("aria-current");
        }
      }
    }
  }
}, { rootMargin: "-18% 0px -55% 0px", threshold: 0.02 });

for (const sec of document.querySelectorAll(".reveal")) {
  revealObserver.observe(sec);
}

// Attach copy buttons to static .snippet blocks
function attachCopyButton(snippet) {
  if (snippet.querySelector(".copy-button")) return;
  const code = snippet.querySelector("code");
  if (!code) return;
  const button = document.createElement("button");
  button.className = "copy-button";
  button.type = "button";
  button.textContent = "Copy";
  button.setAttribute("aria-label", "Copy code");
  button.addEventListener("click", () => copyText(code.textContent, button));
  snippet.append(button);
}
for (const snippet of document.querySelectorAll(".snippet")) {
  attachCopyButton(snippet);
}

// Inline copy buttons
for (const btn of document.querySelectorAll("[data-copy-target]")) {
  btn.addEventListener("click", () => {
    const target = document.getElementById(btn.dataset.copyTarget);
    if (target) copyText(target.textContent, btn);
  });
}

// Hero Terminal Tabs
const HERO_SCENES = {
  get: {
    copy: "aytube get dQw4w9WgXcQ -q 1080p",
    lines: [
      { type: "cmd", text: "aytube get dQw4w9WgXcQ -q 1080p --json" },
      { type: "out", text: '{' },
      { type: "key", text: '  "itag": 137, "quality": "1080p", "container": "mp4",' },
      { type: "key", text: '  "video_codec": "avc1.640028", "size": 80911999,' },
      { type: "out", text: '  "url": "https://rr3---sn-cvh76nlk.googlevideo.com/videoplayback?..."' },
      { type: "out", text: "}" },
    ],
  },
  list: {
    copy: "aytube list dQw4w9WgXcQ",
    lines: [
      { type: "cmd", text: "aytube list dQw4w9WgXcQ" },
      { type: "dim", text: "  #   ITAG       RES   FPS        SIZE  CODEC" },
      { type: "out", text: "  1    401     2160p    25      229.2M  av01 [video-only]" },
      { type: "out", text: "  2    137     1080p    25       77.2M  avc1 [video-only]" },
      { type: "out", text: "  3    251      high     -        3.3M  opus" },
      { type: "out", text: "  4    140    medium     -        3.3M  mp4a" },
    ],
  },
  download: {
    copy: "aytube download dQw4w9WgXcQ -q 720p -o video.mp4",
    lines: [
      { type: "cmd", text: "aytube download dQw4w9WgXcQ -q 720p -o video.mp4" },
      { type: "dim", text: "Fetching dQw4w9WgXcQ (720p)..." },
      { type: "dim", text: "Downloading video (720p) + high-bitrate audio (251)..." },
      { type: "key", text: "Muxing streams into video.mp4 (ffmpeg +faststart)..." },
      { type: "out", text: "Saved to: video.mp4 (29,989,561 bytes · video + audio verified)" },
    ],
  },
  related: {
    copy: 'aytube related "https://www.youtube.com/watch?v=dQw4w9WgXcQ" -N 5 --json',
    lines: [
      { type: "cmd", text: 'aytube related "https://www.youtube.com/watch?v=dQw4w9WgXcQ" -N 3' },
      { type: "out", text: "   1. Justin Timberlake - CAN'T STOP THE FEELING! (4:46)" },
      { type: "out", text: "   2. Men At Work - Who Can It Be Now? (3:28)" },
      { type: "out", text: "   3. Michael Jackson - Billie Jean (4:56)" },
    ],
  },
  python: {
    copy: 'from aytube import get_stream_url, download\ns = get_stream_url("dQw4w9WgXcQ", quality="1080p")\nprint(s.itag, s.size, s.url)',
    lines: [
      { type: "key", text: "from aytube import download, get_stream_url" },
      { type: "out", text: 'stream = get_stream_url("dQw4w9WgXcQ", quality="1080p")' },
      { type: "dim", text: "# StreamResult(quality='1080p', container='mp4', itag=137, size=80911999)" },
      { type: "out", text: 'path = download("dQw4w9WgXcQ", quality="720p", output="downloads/")' },
    ],
  },
};

const heroTermBody = document.querySelector("#hero-term-body");
const heroTermCopy = document.querySelector("#hero-term-copy");
let activeTermKey = "get";

function renderHeroTerm(key) {
  activeTermKey = key;
  const scene = HERO_SCENES[key];
  heroTermBody.replaceChildren();
  scene.lines.forEach((line, idx) => {
    const row = document.createElement("div");
    row.className = "term-line";
    row.style.animation = `fadeSlideUp 0.25s ease ${idx * 0.04}s both`;
    if (line.type === "cmd") {
      const prompt = document.createElement("span");
      prompt.className = "term-prompt";
      prompt.textContent = "$";
      const cmdText = document.createElement("span");
      cmdText.textContent = line.text;
      row.append(prompt, cmdText);
    } else {
      const span = document.createElement("span");
      span.className = `term-${line.type}`;
      span.textContent = line.text;
      row.append(span);
    }
    heroTermBody.append(row);
  });
}
renderHeroTerm("get");

for (const tab of document.querySelectorAll(".term-tab")) {
  tab.addEventListener("click", () => {
    for (const t of document.querySelectorAll(".term-tab")) {
      const active = t === tab;
      t.classList.toggle("is-active", active);
      t.setAttribute("aria-selected", String(active));
    }
    renderHeroTerm(tab.dataset.term);
  });
}
heroTermCopy.addEventListener("click", () => copyText(HERO_SCENES[activeTermKey].copy, heroTermCopy));

// Quick-start Neon Code Card switcher
for (const tab of document.querySelectorAll(".mini-tab")) {
  tab.addEventListener("click", () => {
    const cardName = tab.dataset.card;
    const lang = tab.dataset.lang;
    const switcher = tab.parentElement;
    for (const sibling of switcher.querySelectorAll(".mini-tab")) {
      sibling.classList.toggle("is-active", sibling === tab);
    }
    const body = document.querySelector(`[data-card-body="${cardName}"]`);
    const codeEl = body?.querySelector("code");
    if (body && codeEl) {
      codeEl.textContent = lang === "py" ? body.dataset.py : body.dataset.cli;
    }
  });
}

// Helper: extract YouTube Video ID matching aytube.utils.extract_video_id
function extractVideoId(input) {
  const s = (input || "").trim();
  if (!s) return null;
  if (/^[A-Za-z0-9_-]{11}$/.test(s)) return s;
  const shortMatch = s.match(/youtu\.be\/([A-Za-z0-9_-]{11})/);
  if (shortMatch) return shortMatch[1];
  try {
    const u = new URL(s);
    const v = u.searchParams.get("v");
    if (v && v.length === 11) return v;
  } catch {
    // Ignore invalid URL
  }
  const watchMatch = s.match(/(?:v=|\/v\/|\/watch\?v=|\/embed\/|\/shorts\/)([A-Za-z0-9_-]{11})/);
  return watchMatch ? watchMatch[1] : null;
}

// Interactive Command Builder
const bCmd = document.querySelector("#b-cmd");
const bTarget = document.querySelector("#b-target");
const bTargetLabel = document.querySelector("#b-target-label");
const bQuality = document.querySelector("#b-quality");
const bItag = document.querySelector("#b-itag");
const bOutput = document.querySelector("#b-output");
const bMax = document.querySelector("#b-max");
const bAudio = document.querySelector("#b-audio");
const bJson = document.querySelector("#b-json");
const bNoVerify = document.querySelector("#b-noverify");
const bQuiet = document.querySelector("#b-quiet");
const bCookies = document.querySelector("#b-cookies");
const bUrlNote = document.querySelector("#b-url-note");
const bCliOut = document.querySelector("#b-cli-out");
const bPyOut = document.querySelector("#b-py-out");

function quoteShell(v) {
  return /[\s"'$&|;]/.test(v) ? `"${v.replace(/"/g, '\\"')}"` : v;
}

function updateBuilder() {
  const cmd = bCmd.value;
  let target = bTarget.value.trim();
  if (cmd === "search") {
    bTargetLabel.textContent = "Search Query";
    if (!target || target === "dQw4w9WgXcQ") target = "lofi hip hop";
  } else if (cmd === "batch") {
    bTargetLabel.textContent = "URLs File Path";
    if (!target || target === "dQw4w9WgXcQ") target = "urls.txt";
  } else {
    bTargetLabel.textContent = "Video ID / URL";
    if (!target || target === "lofi hip hop" || target === "urls.txt") target = "dQw4w9WgXcQ";
  }

  // Warn about invalid https://youtube.com/<id> form
  const bareYtPath = /^https?:\/\/(?:www\.)?youtube\.com\/([A-Za-z0-9_-]{11})\/?$/.exec(target);
  if (bareYtPath && cmd !== "search" && cmd !== "batch") {
    bUrlNote.hidden = false;
    bUrlNote.textContent = `Heads up: youtube.com/${bareYtPath[1]} looks like a channel vanity URL. Use https://www.youtube.com/watch?v=${bareYtPath[1]} or just ${bareYtPath[1]}.`;
  } else {
    bUrlNote.hidden = true;
  }

  const cliParts = ["aytube", cmd, quoteShell(target)];
  const quality = bQuality.value;
  const itag = bItag.value.trim().replace(/\D/g, "");
  const out = bOutput.value.trim();
  const maxR = Math.max(1, Number(bMax.value || 20));
  const audio = bAudio.checked;
  const json = bJson.checked;
  const noVerify = bNoVerify.checked;
  const quiet = bQuiet.checked;
  const cookies = bCookies.checked;

  const supportsQuality = ["get", "download", "resume", "batch"].includes(cmd);
  const supportsAudio = ["get", "list", "download", "resume", "batch"].includes(cmd);
  const supportsJson = ["get", "list", "info", "subs", "search", "chapters", "related", "batch"].includes(cmd);
  const supportsMax = ["search", "related"].includes(cmd);
  const supportsOut = ["download", "resume", "batch", "thumb"].includes(cmd);

  if (supportsQuality) {
    if (itag) cliParts.push("-f", itag);
    else if (quality) cliParts.push("-q", quality);
  }
  if (supportsAudio && audio) cliParts.push("-a");
  if (supportsOut && out) cliParts.push("-o", quoteShell(out));
  if (supportsMax) cliParts.push("-N", String(maxR));
  if (cookies) cliParts.push("-c", "cookies.txt");
  if (noVerify && ["get", "resume"].includes(cmd)) cliParts.push("--no-verify");
  if (quiet && ["download", "resume", "batch", "thumb"].includes(cmd)) cliParts.push("--quiet");
  if (supportsJson && json) cliParts.push("--json");

  bCliOut.textContent = cliParts.join(" ");

  // Generate matching Python API call
  const pyQ = itag ? itag : JSON.stringify(quality || (audio ? "high" : "best"));
  const cArg = cookies ? ', cookies_file="cookies.txt"' : "";
  let pyCode = "";
  if (cmd === "get") {
    pyCode = `from aytube import get_stream_url\n\nres = get_stream_url(${JSON.stringify(target)}, quality=${pyQ}${audio ? ", audio_only=True" : ""}${noVerify ? ", verify=False" : ""}${cArg})\nprint(res.itag, res.quality, res.url)`;
  } else if (cmd === "list") {
    pyCode = `from aytube import list_formats\n\nformats = list_formats(${JSON.stringify(target)}${audio ? ", audio_only=True" : ""}${cArg})\nprint(len(formats), "formats")`;
  } else if (cmd === "download") {
    pyCode = `from aytube import download\n\npath = download(${JSON.stringify(target)}${out ? `, output=${JSON.stringify(out)}` : ""}, quality=${pyQ}${audio ? ", audio_only=True" : ""}${quiet ? ", quiet=True" : ""}${cArg})\nprint("Saved:", path)`;
  } else if (cmd === "resume") {
    pyCode = `from aytube import get_stream_url, download_with_resume\n\ns = get_stream_url(${JSON.stringify(target)}, quality=${pyQ}${audio ? ", audio_only=True" : ""}${noVerify ? ", verify=False" : ""}${cArg})\npath = download_with_resume(s.url, ${JSON.stringify(out || "video.mp4")}${cArg})`;
  } else if (cmd === "batch") {
    pyCode = `from aytube import batch_download\n\nresults = batch_download(${JSON.stringify(target)}, quality=${pyQ}${audio ? ", audio_only=True" : ""}${out ? `, output_dir=${JSON.stringify(out)}` : ""}, concurrent=3${cArg})`;
  } else if (cmd === "info") {
    pyCode = `from aytube import get_metadata\n\nmeta = get_metadata(${JSON.stringify(target)}${cArg})\nprint(meta["title"], meta["duration"])`;
  } else if (cmd === "subs") {
    pyCode = `from aytube import list_subtitles\n\nsubs = list_subtitles(${JSON.stringify(target)}${cArg})\nprint(list(subs.keys()))`;
  } else if (cmd === "search") {
    pyCode = `from aytube import search\n\nresults = search(${JSON.stringify(target)}, max_results=${maxR}${cArg})\nfor item in results: print(item["title"], item["url"])`;
  } else if (cmd === "thumb") {
    pyCode = `from aytube import download_thumbnail\n\npath = download_thumbnail(${JSON.stringify(target)}${out ? `, output=${JSON.stringify(out)}` : ""}${cArg})`;
  } else if (cmd === "chapters") {
    pyCode = `from aytube import get_chapters\n\nchapters = get_chapters(${JSON.stringify(target)}${cArg})\nfor ch in chapters: print(ch["start_time_formatted"], ch["title"])`;
  } else if (cmd === "related") {
    pyCode = `from aytube import get_related_videos\n\nrelated = get_related_videos(${JSON.stringify(target)}, max_results=${maxR}${cArg})\nfor item in related: print(item["title"], item["url"])`;
  }
  bPyOut.textContent = pyCode;
}

for (const el of [bCmd, bTarget, bQuality, bItag, bOutput, bMax, bAudio, bJson, bNoVerify, bQuiet, bCookies]) {
  el.addEventListener("input", updateBuilder);
  el.addEventListener("change", updateBuilder);
}
updateBuilder();

// Live Browser Checks
const liveInput = document.querySelector("#live-video-input");
const runLiveBtn = document.querySelector("#run-live-checks");
const statusOembed = document.querySelector("#status-oembed");
const statusThumbs = document.querySelector("#status-thumbs");
const statusGithub = document.querySelector("#status-github");
const statusPypi = document.querySelector("#status-pypi");
const liveThumbImg = document.querySelector("#live-thumb-img");
const liveVideoTitle = document.querySelector("#live-video-title");
const liveVideoAuthor = document.querySelector("#live-video-author");
const liveVideoIdBadge = document.querySelector("#live-video-id-badge");
const liveThumbList = document.querySelector("#live-thumb-list");
const liveGithubList = document.querySelector("#live-github-list");
const livePypiList = document.querySelector("#live-pypi-list");
const sidebarPypi = document.querySelector("#sidebar-pypi");

function setPill(el, state, text) {
  el.className = `status-pill ${state}`;
  el.textContent = text;
}

function renderProbeList(listEl, rows) {
  listEl.replaceChildren();
  for (const [label, value] of rows) {
    const li = document.createElement("li");
    const span = document.createElement("span");
    span.textContent = label;
    const code = document.createElement("code");
    code.textContent = value;
    li.append(span, code);
    listEl.append(li);
  }
}

function probeImage(url) {
  return new Promise(resolve => {
    const t0 = performance.now();
    const img = new Image();
    img.onload = () => {
      const ms = Math.round(performance.now() - t0);
      // YouTube returns a 120x90 placeholder for missing maxresdefault
      const placeholder = img.naturalWidth === 120 && img.naturalHeight === 90 && !url.includes("/default.");
      resolve({ ok: !placeholder, width: img.naturalWidth, height: img.naturalHeight, ms });
    };
    img.onerror = () => resolve({ ok: false, width: 0, height: 0, ms: Math.round(performance.now() - t0) });
    img.src = url;
  });
}

async function runLiveChecks() {
  const rawVal = liveInput.value.trim() || "dQw4w9WgXcQ";
  const vid = extractVideoId(rawVal) || "dQw4w9WgXcQ";

  setPill(statusOembed, "is-load", "CHECKING");
  setPill(statusThumbs, "is-load", "PROBING");
  setPill(statusGithub, "is-load", "CHECKING");
  setPill(statusPypi, "is-load", "CHECKING");

  liveVideoIdBadge.replaceChildren(document.createTextNode("Video ID: "));
  const idCode = document.createElement("code");
  idCode.textContent = vid;
  liveVideoIdBadge.append(idCode);
  liveThumbImg.src = `https://i.ytimg.com/vi/${vid}/hqdefault.jpg`;

  // 1. YouTube oEmbed
  const oembedPromise = (async () => {
    const t0 = performance.now();
    const watchUrl = `https://www.youtube.com/watch?v=${vid}`;
    for (const endpoint of [
      `https://www.youtube.com/oembed?url=${encodeURIComponent(watchUrl)}&format=json`,
      `https://noembed.com/embed?url=${encodeURIComponent(watchUrl)}`,
    ]) {
      try {
        const res = await fetch(endpoint);
        if (!res.ok) continue;
        const data = await res.json();
        const ms = Math.round(performance.now() - t0);
        liveVideoTitle.textContent = data.title || `Video ${vid}`;
        liveVideoAuthor.textContent = `Channel: ${data.author_name || "YouTube"}`;
        if (data.thumbnail_url) liveThumbImg.src = data.thumbnail_url;
        setPill(statusOembed, "is-pass", `PASS · ${ms}ms`);
        return;
      } catch {
        // Try next endpoint
      }
    }
    liveVideoTitle.textContent = `Could not reach oEmbed for ${vid}`;
    liveVideoAuthor.textContent = "Check network or video ID";
    setPill(statusOembed, "is-fail", "BLOCKED");
  })();

  // 2. Thumbnail matrix probe
  const thumbsPromise = (async () => {
    const variants = [
      ["maxresdefault.jpg", `https://i.ytimg.com/vi/${vid}/maxresdefault.jpg`],
      ["hq720.jpg", `https://i.ytimg.com/vi/${vid}/hq720.jpg`],
      ["hqdefault.jpg", `https://i.ytimg.com/vi/${vid}/hqdefault.jpg`],
      ["maxresdefault.webp", `https://i.ytimg.com/vi_webp/${vid}/maxresdefault.webp`],
    ];
    const results = await Promise.all(variants.map(async ([label, url]) => {
      const r = await probeImage(url);
      return [label, r.ok ? `${r.width}×${r.height} (${r.ms}ms)` : "fallback/404"];
    }));
    renderProbeList(liveThumbList, results);
    const anyOk = results.some(([, val]) => val !== "fallback/404");
    setPill(statusThumbs, anyOk ? "is-pass" : "is-fail", anyOk ? "CDN OK" : "FAILED");
  })();

  // 3. GitHub repo & latest commit
  const githubPromise = (async () => {
    const t0 = performance.now();
    try {
      const [repoRes, commitRes] = await Promise.all([
        fetch("https://api.github.com/repos/Sinchu-xD/AyTube"),
        fetch("https://api.github.com/repos/Sinchu-xD/AyTube/commits/main"),
      ]);
      const ms = Math.round(performance.now() - t0);
      if (!repoRes.ok) throw new Error("GitHub API error");
      const repo = await repoRes.json();
      const commit = commitRes.ok ? await commitRes.json() : null;
      const sha = commit?.sha ? commit.sha.slice(0, 7) : "main";
      const msg = commit?.commit?.message?.split("\n")[0]?.slice(0, 34) || "active";
      renderProbeList(liveGithubList, [
        ["Repository", repo.full_name || "Sinchu-xD/AyTube"],
        ["Default branch", repo.default_branch || "main"],
        ["Latest commit", `${sha} · ${msg}`],
        ["Stars / License", `★ ${repo.stargazers_count ?? 0} · ${repo.license?.spdx_id || "MIT"}`],
      ]);
      setPill(statusGithub, "is-pass", `LIVE · ${ms}ms`);
    } catch {
      setPill(statusGithub, "is-fail", "RATE LIMITED");
    }
  })();

  // 4. PyPI live status
  const pypiPromise = (async () => {
    const t0 = performance.now();
    try {
      const res = await fetch("https://pypi.org/pypi/aytube/json");
      const ms = Math.round(performance.now() - t0);
      if (!res.ok) throw new Error("PyPI error");
      const data = await res.json();
      const ver = data.info?.version || "unknown";
      const relCount = Object.keys(data.releases || {}).length;
      sidebarPypi.textContent = ver;
      renderProbeList(livePypiList, [
        ["Package", data.info?.name || "aytube"],
        ["Latest PyPI", `${ver} (${relCount} releases)`],
        ["GitHub Source", "2.2.4 (latest)"],
        ["Python / Deps", `${data.info?.requires_python || ">=3.10"} · 0 deps`],
      ]);
      setPill(statusPypi, "is-pass", `LIVE · ${ms}ms`);
    } catch {
      sidebarPypi.textContent = "offline";
      setPill(statusPypi, "is-fail", "OFFLINE");
    }
  })();

  await Promise.all([oembedPromise, thumbsPromise, githubPromise, pypiPromise]);
}

runLiveBtn.addEventListener("click", runLiveChecks);
for (const btn of document.querySelectorAll(".preset-btn")) {
  btn.addEventListener("click", () => {
    for (const b of document.querySelectorAll(".preset-btn")) b.classList.toggle("is-active", b === btn);
    liveInput.value = btn.dataset.preset;
    runLiveChecks();
  });
}
runLiveChecks();

// Verified v2.2.4 Results Explorer
const RESULT_VIEWS = {
  suite: {
    kind: "suite",
    boxes: [
      {
        title: "Offline Suite · 45 / 45 OK",
        items: [
          "test_unit.py: URL extraction, SAPISIDHASH, lockupViewModel, crash recovery",
          "test_features.py: exact audio itags, batch collision isolation, CLI settings",
          "test_regressions.py: TV/Web cipher ops, Range resume validation, mux safety, redirect credentials",
        ],
      },
      {
        title: "Live Streams · 7 / 7 PASS",
        items: [
          "2160p (itag 401, mp4/av01, 240.3 MB) — verified",
          "1080p (itag 137, mp4/avc1, 80.9 MB) — verified",
          "720p (itag 136) + 480p (itag 135) — verified",
          "Audio high (251/opus), medium (140/aac), low (249/opus)",
        ],
      },
      {
        title: "Live CLI & Muxing · PASS",
        items: [
          "aytube --version -> aytube 2.2.4",
          "info, list, get, search, subs, chapters, related, thumb",
          "720p video + audio FFmpeg mux -> ffprobe verified",
          "resume byte-identical cmp + batch --json exit checks",
        ],
      },
    ],
  },
  list: {
    kind: "json",
    label: "aytube list dQw4w9WgXcQ --json (excerpt)",
    json: JSON.stringify([
      { itag: 18, quality: "360p", container: "mp4", video_codec: "avc1.42001E", audio_codec: "mp4a.40.2", is_video_only: false },
      { itag: 401, quality: "2160p", container: "mp4", video_codec: "av01.0.12M.08", audio_codec: "", size: 240334643, fps: 25, is_video_only: true },
      { itag: 137, quality: "1080p", container: "mp4", video_codec: "avc1.640028", audio_codec: "", size: 80911999, fps: 25, is_video_only: true },
      { itag: 251, quality: "high", container: "webm", video_codec: "", audio_codec: "opus", size: 3433755, is_video_only: false },
    ], null, 2),
  },
  get: {
    kind: "json",
    label: "aytube get dQw4w9WgXcQ -a -f 251 --json",
    json: JSON.stringify({
      url: "https://rr3---sn-cvh76nlk.googlevideo.com/videoplayback?expire=...",
      quality: "high",
      container: "webm",
      video_codec: "",
      audio_codec: "opus",
      size: 3433755,
      title: "Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster)",
      video_id: "dQw4w9WgXcQ",
      itag: 251,
      mime_type: 'audio/webm; codecs="opus"',
    }, null, 2),
  },
  related: {
    kind: "json",
    label: 'aytube related "https://www.youtube.com/watch?v=dQw4w9WgXcQ" -N 3 --json',
    json: JSON.stringify([
      { video_id: "ru0K8uYEZWw", title: "Justin Timberlake - CAN'T STOP THE FEELING!", channel: "Justin Timberlake", duration: "4:46", view_count: "2B views" },
      { video_id: "SECVGN4Bsgg", title: "Men At Work - Who Can It Be Now?", channel: "Men At Work", duration: "3:28", view_count: "276M views" },
      { video_id: "Zi_XLOBDo_Y", title: "Michael Jackson - Billie Jean (Official Video)", channel: "Michael Jackson", duration: "4:56", view_count: "2.4B views" },
    ], null, 2),
  },
  chapters: {
    kind: "json",
    label: "aytube chapters aircAruvnKk --json (excerpt)",
    json: JSON.stringify([
      { title: "Introduction example", start_time: 0, start_time_formatted: "0:00" },
      { title: "Series preview", start_time: 100, start_time_formatted: "1:40" },
      { title: "What are neurons?", start_time: 162, start_time_formatted: "2:42" },
      { title: "Introducing layers", start_time: 263, start_time_formatted: "4:23" },
    ], null, 2),
  },
  batch: {
    kind: "json",
    label: "aytube batch urls.txt -f 18 -n 2 -o downloads/ --json",
    json: JSON.stringify([
      { url: "dQw4w9WgXcQ", success: true, path: "downloads/Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster).mp4" },
    ], null, 2),
  },
};

const explorerBody = document.querySelector("#explorer-body");

function renderExplorer(key) {
  const view = RESULT_VIEWS[key];
  explorerBody.replaceChildren();
  if (view.kind === "suite") {
    const grid = document.createElement("div");
    grid.className = "suite-grid";
    for (const box of view.boxes) {
      const card = document.createElement("div");
      card.className = "suite-box";
      const strong = document.createElement("strong");
      strong.textContent = box.title;
      const ul = document.createElement("ul");
      for (const item of box.items) {
        const li = document.createElement("li");
        li.textContent = item;
        ul.append(li);
      }
      card.append(strong, ul);
      grid.append(card);
    }
    explorerBody.append(grid);
    return;
  }

  const label = document.createElement("p");
  label.className = "muted-line";
  label.textContent = view.label;
  const snippet = document.createElement("div");
  snippet.className = "snippet";
  const pre = document.createElement("pre");
  const code = document.createElement("code");
  code.textContent = view.json;
  pre.append(code);
  snippet.append(pre);
  attachCopyButton(snippet);
  explorerBody.append(label, snippet);
}
renderExplorer("suite");

for (const tab of document.querySelectorAll(".exp-tab")) {
  tab.addEventListener("click", () => {
    for (const t of document.querySelectorAll(".exp-tab")) {
      const active = t === tab;
      t.classList.toggle("is-active", active);
      t.setAttribute("aria-selected", String(active));
    }
    renderExplorer(tab.dataset.result);
  });
}

// CLI Command Filters
for (const btn of document.querySelectorAll("#cli-filters .filter-btn")) {
  btn.addEventListener("click", () => {
    for (const b of document.querySelectorAll("#cli-filters .filter-btn")) {
      b.classList.toggle("is-active", b === btn);
    }
    const filter = btn.dataset.filter;
    for (const card of document.querySelectorAll(".command-list .command")) {
      card.hidden = filter !== "all" && card.dataset.category !== filter;
    }
  });
}

// Python API Tabs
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

const apiPanelCode = document.querySelector("#api-panel-code");
for (const tab of document.querySelectorAll(".api-tab")) {
  tab.addEventListener("click", () => {
    for (const t of document.querySelectorAll(".api-tab")) t.classList.toggle("is-active", t === tab);
    const code = apiPanelCode.querySelector("code");
    if (code) code.textContent = API_SNIPPETS[tab.dataset.api];
  });
}

// Search Modal
const searchButton = document.querySelector("#open-search");
const searchDialog = document.querySelector("#search-dialog");
const searchInput = document.querySelector("#search-input");
const searchResults = document.querySelector("#search-results");
const emptyMessage = document.querySelector("#search-empty");

const searchEntries = [
  ...navLinks.map(link => {
    const section = document.getElementById(link.hash.slice(1));
    const heading = section?.querySelector("h2")?.textContent || "";
    const extra = link.hash === "#options" ? section.textContent : "";
    return {
      title: link.textContent,
      href: link.hash,
      keywords: [heading, section?.dataset.search || "", extra].join(" "),
    };
  }),
  ...Array.from(document.querySelectorAll(".command"), command => ({
    title: command.querySelector("h3").textContent,
    href: `#${command.id}`,
    keywords: `${command.dataset.search || ""} ${command.querySelector("code")?.textContent || ""}`,
  })),
];

function displayResults() {
  const terms = searchInput.value.toLowerCase().trim().split(/\s+/).filter(Boolean);
  const matches = searchEntries
    .filter(entry => {
      const hay = `${entry.title} ${entry.keywords}`.toLowerCase();
      return terms.every(term => hay.includes(term));
    })
    .slice(0, 10);

  searchResults.replaceChildren(...matches.map(entry => {
    const li = document.createElement("li");
    const a = document.createElement("a");
    a.textContent = entry.title;
    a.href = entry.href;
    li.append(a);
    return li;
  }));
  emptyMessage.hidden = matches.length > 0;
}

function openSearch() {
  if (searchDialog.open) return;
  searchInput.value = "";
  displayResults();
  searchDialog.showModal();
  searchInput.focus();
}

searchButton.hidden = false;
searchButton.addEventListener("click", openSearch);
searchInput.addEventListener("input", displayResults);
searchInput.addEventListener("keydown", event => {
  const first = searchResults.querySelector("a");
  if (event.key === "Enter" && first) {
    event.preventDefault();
    first.click();
  } else if (event.key === "ArrowDown" && first) {
    event.preventDefault();
    first.focus();
  }
});
searchResults.addEventListener("click", event => {
  if (event.target.closest("a")) searchDialog.close();
});
document.addEventListener("keydown", event => {
  const typing = event.target.closest("input, textarea, select, [contenteditable]");
  if (event.key === "/" && !typing && !event.ctrlKey && !event.metaKey && !event.altKey) {
    event.preventDefault();
    openSearch();
  }
});
