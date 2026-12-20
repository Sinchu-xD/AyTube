"use strict";

const playground = document.querySelector("#playground");
const editor = document.querySelector("#builder-form");
const checkButton = document.querySelector("#check-command");
const runnerStatus = document.querySelector("#runner-status");
const consolePanel = document.querySelector("#command-result");
const consoleOutput = document.querySelector("#console-output");
const resultSource = document.querySelector("#result-source");
const resultStatus = document.querySelector("#result-status");
const resultExit = document.querySelector("#result-exit");
const resultDuration = document.querySelector("#result-duration");
const resultFiles = document.querySelector("#result-files");
const historyList = document.querySelector("#run-history");
const historyEmpty = document.querySelector("#history-empty");
const clearHistory = document.querySelector("#clear-history");
const sourceTabs = document.querySelectorAll("#source-tabs button");
const builderCode = document.querySelector("#builder-code");
const note = document.querySelector("#builder-note");
const targetLabel = document.querySelector("#b-target-label");
const targetField = document.querySelector("#target-field");
const fields = {};
for (const input of editor.querySelectorAll("[id^=b-]")) {
  if (input.matches("input, select")) fields[input.id.slice(2)] = input;
}

const DEFAULT_VIDEO = "dQw4w9WgXcQ";
const VIDEO_ID = /^[A-Za-z0-9_-]{11}$/;
const CONFIG = new Set(["show", "setup", "help", "version"]);
const MEDIA = new Set(["get", "download", "resume", "batch"]);
const TRANSFERS = new Set(["download", "resume", "batch"]);
const OUTPUT = { download: "downloads/", resume: "partial-video.mp4", batch: "downloads/", thumb: "thumbnail.jpg" };
const JSON_OUTPUT = new Set(["get", "list", "batch", "info", "search", "subs", "chapters", "related"]);
const API_FUNCTIONS = {
  list: "list_formats", info: "get_metadata", search: "search", subs: "list_subtitles",
  chapters: "get_chapters", related: "get_related_videos", thumb: "download_thumbnail",
};
const WORKBENCH_VERSION = document.querySelector(".version-pill").textContent.trim().replace(/^v/, "");
const runs = [];
let runnerAvailable = false;
let detectingRunner = false;
let cookiesEnabled = false;
let language = "shell";
let running = false;

function extractVideoId(text) {
  if (VIDEO_ID.test(text)) return text;
  try {
    const url = new URL(text.includes("://") ? text : "https://" + text.replace(/^\/\//, ""));
    if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) return null;
    const path = url.pathname.replace(/^\/+|\/+$/g, "").split("/");
    let id;
    if (["youtu.be", "www.youtu.be"].includes(url.hostname) && path.length === 1) {
      id = path[0];
    } else if (["youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtube-nocookie.com", "www.youtube-nocookie.com"].includes(url.hostname)) {
      if (path[0] === "watch" && path.length === 1) id = url.searchParams.get("v");
      else if (["shorts", "embed", "live", "v"].includes(path[0]) && path.length === 2) id = path[1];
    }
    return id && VIDEO_ID.test(id) ? id : null;
  } catch {
    return null;
  }
}

function shellQuote(text) {
  const value = String(text);
  if (/^[A-Za-z0-9_./@%+=:,-]+$/.test(value)) return value;
  return "'" + value.replaceAll("'", "'\"'\"'") + "'";
}

function state() {
  const command = fields.cmd.value;
  const target = fields.target.value.trim();
  const batch = command === "batch" ? target.split(/[,\n]/).map(text => text.trim()).filter(Boolean) : [];
  const itag = MEDIA.has(command) && fields.itag.value ? Number(fields.itag.value) : null;
  const audio = (MEDIA.has(command) || command === "list") && fields.audio.checked;
  const quality = MEDIA.has(command) && itag === null ? fields.quality.value : "";
  const defaultItag = TRANSFERS.has(command) && !quality && itag === null ? (audio ? 140 : 18) : itag;
  return {
    command, target, batch, itag: defaultItag, quality, audio,
    json: JSON_OUTPUT.has(command) && fields.json.checked,
    noVerify: ["get", "resume"].includes(command) && fields.noverify.checked,
    quiet: command in OUTPUT && fields.quiet.checked,
    verbose: !CONFIG.has(command) && fields.verbose.checked,
    limit: Number(fields.max.value || 5),
    workers: Number(fields.workers.value || 2),
    output: command in OUTPUT ? fields.output.value.trim() : "",
    cookies: !CONFIG.has(command) ? fields.cookies.value.trim() : "",
    proxy: !CONFIG.has(command) ? fields.proxy.value.trim() : "",
  };
}

function shellSource(config) {
  const command = config.command;
  if (command === "version" || command === "help") return "aytube --" + command;
  if (CONFIG.has(command)) return "aytube " + command;
  const args = [];
  if (config.itag !== null) args.push("-f", config.itag);
  else if (config.quality) args.push("-q", config.quality);
  if (config.audio) args.push("-a");
  if (command in OUTPUT) args.push("-o", config.output || OUTPUT[command]);
  if (command === "batch") args.push("-n", config.workers);
  if (command === "search" || command === "related") args.push("-N", config.limit);
  if (config.cookies) args.push("-c", config.cookies);
  if (config.proxy) args.push("-p", config.proxy);
  if (config.noVerify) args.push("--no-verify");
  if (config.json) args.push("--json");
  if (config.quiet) args.push("--quiet");
  if (config.verbose) args.push("--verbose");
  const target = command === "batch" ? "urls.txt" : config.target;
  const argv = target.startsWith("-")
    ? ["aytube", ...args, "--", command, target]
    : ["aytube", command, target, ...args];
  const preview = argv.map(shellQuote).join(" ");
  if (command !== "batch") return preview;
  return "printf '%s\\n' " + config.batch.map(shellQuote).join(" ") + " > urls.txt\n" + preview;
}

function pythonSource(config) {
  const command = config.command;
  if (command === "version") return "from aytube import __version__\n\nprint(__version__)";
  if (command === "help") return "from aytube.__main__ import build_parser\n\nbuild_parser().print_help()";
  if (CONFIG.has(command)) {
    const action = command === "setup" ? "setup_wizard" : "show_config";
    return "from aytube import " + action + "\n\n" + action + "()";
  }
  const common = [];
  if (config.cookies) common.push("cookies_file=" + JSON.stringify(config.cookies));
  if (config.proxy) common.push("proxy=" + JSON.stringify(config.proxy));
  const target = JSON.stringify(config.target);
  const quality = config.itag !== null ? String(config.itag) : JSON.stringify(config.quality || "best");
  const selection = [...common, "quality=" + quality];
  if (config.audio) selection.push("audio_only=True");
  const extraction = config.noVerify ? [...selection, "verify=False"] : selection;
  const output = JSON.stringify(config.output || OUTPUT[command]);
  const quiet = config.quiet ? ["quiet=True"] : [];
  const call = (name, args) => name + "(" + args.join(", ") + ")";
  const example = (name, args) => "from aytube import " + name + "\n\nresult = " + call(name, args) + "\nprint(result)";
  if (command === "get") {
    return "from aytube import get_stream_url\n\nstream = " + call("get_stream_url", [target, ...extraction]) +
      "\nprint(stream.itag, stream.quality, stream.url)";
  }
  if (command === "download") return example("download", [target, "output=" + output, ...selection, ...quiet]);
  if (command === "batch") {
    return example("batch_download", [
      JSON.stringify(config.batch), "output_dir=" + output, "concurrent=" + config.workers, ...selection, ...quiet,
    ]);
  }
  if (command === "resume") {
    return "from aytube import download_with_resume, get_stream_url\n\nstream = " +
      call("get_stream_url", [target, ...extraction]) + "\npath = " +
      call("download_with_resume", ["stream.url", "output=" + output, ...common, ...quiet]) + "\nprint(path)";
  }
  if (command === "list" && config.audio) common.push("audio_only=True");
  if (command === "search" || command === "related") common.push("max_results=" + config.limit);
  if (command === "thumb") common.push("output=" + output);
  return example(API_FUNCTIONS[command], [target, ...common]);
}

function updateBuilder() {
  const config = state();
  targetField.hidden = CONFIG.has(config.command);
  fields.target.required = !targetField.hidden;
  fields.target.disabled = targetField.hidden;
  targetLabel.textContent = config.command === "search" ? "Search query" :
    config.command === "batch" ? "Video IDs or URLs, comma-separated" : "Video ID or URL";
  for (const label of editor.querySelectorAll("[data-commands]")) {
    label.hidden = !label.dataset.commands.split(" ").includes(config.command);
    for (const input of label.querySelectorAll("input, select")) input.disabled = label.hidden;
  }
  const code = language === "python" ? pythonSource(config) : shellSource(config);
  const tokens = language === "python" ? /"(?:\\.|[^"\\])*"|\b(?:from|import|True|False)\b/g : /\baytube\b|(?:^|\s)--?[\w-]+/g;
  writeTokens(builderCode, code, tokens, match => match.trim().startsWith("-") ? "json-literal" : "json-key");
  const bareYtPath = /^https?:\/\/(?:www\.|m\.)?youtube\.com\/([A-Za-z0-9_-]{11})\/?$/.exec(config.target);
  const scratchNotice = runnerAvailable && (config.cookies || config.proxy || config.output);
  if (bareYtPath && !CONFIG.has(config.command) && config.command !== "search") {
    note.hidden = false;
    note.textContent = `Heads up: youtube.com/${bareYtPath[1]} looks like a channel vanity URL. Use https://www.youtube.com/watch?v=${bareYtPath[1]} or ${bareYtPath[1]}.`;
  } else {
    note.hidden = !scratchNotice;
    if (scratchNotice) note.textContent = "Copied code uses these settings. Local checks use the runner’s connection settings and temporary output paths.";
  }
}

function applyPreset(command) {
  editor.reset();
  fields.cmd.value = command;
  fields.target.value = command === "search" ? "lofi hip hop" : DEFAULT_VIDEO;
  if (command === "get") fields.itag.value = "251";
  updateBuilder();
}

// Real live browser helpers + verified v2.2.4 snapshots for commands blocked by YouTube CORS
const VERIFIED_SNAPSHOTS = {
  dQw4w9WgXcQ: {
    get: {
      url: "https://rr3---sn-cvh76nlk.googlevideo.com/videoplayback?expire=... (signed per session)",
      quality: "high",
      container: "webm",
      video_codec: "",
      audio_codec: "opus",
      size: 3433755,
      title: "Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster)",
      video_id: "dQw4w9WgXcQ",
      itag: 251,
      mime_type: 'audio/webm; codecs="opus"',
    },
    list: [
      { itag: 18, quality: "360p", container: "mp4", video_codec: "avc1.42001E", audio_codec: "mp4a.40.2", is_video_only: false },
      { itag: 401, quality: "2160p", container: "mp4", video_codec: "av01.0.12M.08", audio_codec: "", size: 240334643, fps: 25, is_video_only: true },
      { itag: 137, quality: "1080p", container: "mp4", video_codec: "avc1.640028", audio_codec: "", size: 80911999, fps: 25, is_video_only: true },
      { itag: 136, quality: "720p", container: "mp4", video_codec: "avc1.4D401F", audio_codec: "", size: 26455880, fps: 25, is_video_only: true },
      { itag: 251, quality: "high", container: "webm", video_codec: "", audio_codec: "opus", size: 3433755, is_video_only: false },
      { itag: 140, quality: "medium", container: "mp4", video_codec: "", audio_codec: "mp4a.40.2", size: 3449447, is_video_only: false },
    ],
    subs: {
      en: [{ lang: "en", lang_name: "English", is_auto: false }],
      "de-DE": [{ lang: "de-DE", lang_name: "German", is_auto: false }],
      ja: [{ lang: "ja", lang_name: "Japanese", is_auto: false }],
    },
    related: [
      { video_id: "ru0K8uYEZWw", title: "Justin Timberlake - CAN'T STOP THE FEELING!", channel: "Justin Timberlake", duration: "4:46", view_count: "2B views" },
      { video_id: "SECVGN4Bsgg", title: "Men At Work - Who Can It Be Now?", channel: "Men At Work", duration: "3:28", view_count: "276M views" },
      { video_id: "Zi_XLOBDo_Y", title: "Michael Jackson - Billie Jean (Official Video)", channel: "Michael Jackson", duration: "4:56", view_count: "2.4B views" },
    ],
  },
  aircAruvnKk: {
    chapters: [
      { title: "Introduction example", start_time: 0, start_time_formatted: "0:00" },
      { title: "Series preview", start_time: 100, start_time_formatted: "1:40" },
      { title: "What are neurons?", start_time: 162, start_time_formatted: "2:42" },
      { title: "Introducing layers", start_time: 263, start_time_formatted: "4:23" },
    ],
  },
};

const STATIC_CLI = {
  setup: "Cookies file path []:\nDefault proxy []:\nDefault quality [best]:\nConfiguration saved.",
  show: "aytube configuration:\n  cookies_file: \n  proxy: \n  default_quality: best\n  default_audio_only: False\n  default_output_dir: .\n  default_timeout: 30\n  verify_streams: True",
  help: "usage: aytube [--version] [-h] [-q QUALITY] [-a] [-o OUTPUT] [-c COOKIES] [-p PROXY] [-f FORMAT] [-j] [-v] [--quiet] [--no-verify] [-n CONCURRENT] [-N MAX_RESULTS] [command] [url]\n\nCommands: get | list | download | info | subs | search | thumb | chapters | related | batch | resume | setup | show",
};

async function fetchLiveOembed(id) {
  const watchUrl = "https://www.youtube.com/watch?v=" + id;
  for (const endpoint of [
    "https://www.youtube.com/oembed?format=json&url=" + encodeURIComponent(watchUrl),
    "https://noembed.com/embed?url=" + encodeURIComponent(watchUrl),
  ]) {
    try {
      const data = await jsonProbe(endpoint);
      if (data && data.title) return data;
    } catch {
      // Try next CORS-enabled oEmbed endpoint
    }
  }
  throw new Error("Could not fetch live video metadata from YouTube oEmbed.");
}

async function probeThumbSet(id) {
  const urls = [
    ["maxresdefault.jpg", "https://i.ytimg.com/vi/" + id + "/maxresdefault.jpg"],
    ["hq720.jpg", "https://i.ytimg.com/vi/" + id + "/hq720.jpg"],
    ["hqdefault.jpg", "https://i.ytimg.com/vi/" + id + "/hqdefault.jpg"],
  ];
  return Promise.all(urls.map(async ([label, url]) => {
    try {
      const img = await thumbnailProbe(url);
      return { label, url, ok: true, width: img.naturalWidth, height: img.naturalHeight };
    } catch {
      return { label, url, ok: false, width: 0, height: 0 };
    }
  }));
}

async function runBrowserBackedCheck(config) {
  const start = performance.now();
  const cmd = config.command;
  if (cmd in STATIC_CLI) {
    return { source: "saved-example", note: "Saved CLI reference output.", stdout: STATIC_CLI[cmd], elapsedMs: Math.round(performance.now() - start) };
  }
  if (cmd === "version") {
    const pypi = await jsonProbe("https://pypi.org/pypi/aytube/json");
    const out = config.json
      ? JSON.stringify({ repo_version: WORKBENCH_VERSION, pypi_latest: pypi.info.version, releases: Object.keys(pypi.releases || {}).length }, null, 2)
      : `aytube ${WORKBENCH_VERSION} (GitHub source)\nPyPI latest: ${pypi.info.version} (${Object.keys(pypi.releases || {}).length} releases)`;
    return { source: "browser-check", note: "Live version check via PyPI API.", stdout: out, elapsedMs: Math.round(performance.now() - start) };
  }

  const id = cmd === "batch" ? extractVideoId(config.batch[0] || "") : extractVideoId(config.target);
  if (cmd === "info" && id) {
    const meta = await fetchLiveOembed(id);
    const payload = {
      video_id: id,
      title: meta.title,
      channel_name: meta.author_name || "",
      channel_url: meta.author_url || "",
      thumbnail: meta.thumbnail_url || `https://i.ytimg.com/vi/${id}/hqdefault.jpg`,
      note: "Live browser oEmbed result. Run local CLI (`python examples/docs_playground.py`) for duration, view_count, and description.",
    };
    const stdout = config.json
      ? JSON.stringify(payload, null, 2)
      : `Title:     ${payload.title}\nChannel:   ${payload.channel_name}\nThumbnail: ${payload.thumbnail}\nNote:      ${payload.note}`;
    return { source: "live-metadata", note: `Live YouTube metadata for ${id} via oEmbed.`, stdout, elapsedMs: Math.round(performance.now() - start) };
  }

  if (cmd === "thumb" && id) {
    const thumbs = await probeThumbSet(id);
    const best = thumbs.find(t => t.ok);
    const lines = thumbs.map(t => `${t.ok ? "OK  " : "MISS"} ${t.label} (${t.ok ? t.width + "x" + t.height : "unavailable"}) -> ${t.url}`);
    return {
      source: "browser-check",
      note: `Live YouTube CDN thumbnail probe for ${id}.`,
      stdout: (best ? `Best available: ${best.url}` : "No thumbnail was reachable.") + "\n\n" + lines.join("\n"),
      elapsedMs: Math.round(performance.now() - start),
    };
  }

  // Commands that hit /youtubei/v1/* or googlevideo.com (blocked by browser CORS on static GitHub Pages)
  let liveVideo = null;
  if (id) {
    try { liveVideo = await fetchLiveOembed(id); } catch {}
  }
  const snap = id && VERIFIED_SNAPSHOTS[id]?.[cmd];
  if (snap) {
    const payload = liveVideo
      ? { live_video: { video_id: id, title: liveVideo.title, channel: liveVideo.author_name }, verified_v2_2_4_cli_output: snap }
      : snap;
    return {
      source: "saved-example",
      note: liveVideo ? "Saved v2.2.4 CLI output with live oEmbed metadata." : "Saved v2.2.4 CLI output.",
      stdout: JSON.stringify(payload, null, 2),
      elapsedMs: Math.round(performance.now() - start),
    };
  }

  const infoPayload = {
    status: "browser_cors_limit",
    message: `GitHub Pages cannot execute Python/FFmpeg or bypass YouTube CORS for \`aytube ${cmd}\`.`,
    run_locally: "python examples/docs_playground.py",
    terminal_command: shellSource(config),
    ...(liveVideo ? { live_oembed_check: { video_id: id, title: liveVideo.title, channel: liveVideo.author_name, thumbnail: liveVideo.thumbnail_url } } : {}),
  };
  return {
    source: liveVideo ? "live-metadata" : "local-required",
    note: liveVideo ? "Live oEmbed metadata. Run the local CLI for command output." : "Run the local CLI for command output.",
    stdout: JSON.stringify(infoPayload, null, 2),
    elapsedMs: Math.round(performance.now() - start),
  };
}

function writeTokens(element, text, pattern, className) {
  const fragment = document.createDocumentFragment();
  let start = 0;
  for (const match of text.matchAll(pattern)) {
    const token = document.createElement("span");
    token.className = className(match[0]);
    token.textContent = match[0];
    fragment.append(text.slice(start, match.index), token);
    start = match.index + match[0].length;
  }
  fragment.append(text.slice(start));
  element.replaceChildren(fragment);
}

function formatOutput(text) {
  if (text.length > 50000) {
    consoleOutput.textContent = text;
    return;
  }
  try {
    JSON.parse(text);
  } catch {
    consoleOutput.textContent = text;
    return;
  }
  const pattern = /"(?:\\.|[^"\\])*"(?:\s*:)?|\b(?:true|false|null|-?\d+(?:\.\d+)?)\b/g;
  writeTokens(consoleOutput, text, pattern, match => match.endsWith(":") ? "json-key" :
    match.startsWith('"') ? "json-string" : "json-literal");
}

function resultBadge(run) {
  if (run.failed) return ["Error", "fail"];
  switch (run.source) {
    case "local-cli": return run.exitCode === 0 ? ["Live CLI", "pass"] : ["Live CLI failed", "fail"];
    case "live-metadata": return ["Live metadata", "pass"];
    case "browser-check": return ["Browser check", "pass"];
    case "saved-example": return ["Saved example", "example"];
    default: return ["Local CLI required", "example"];
  }
}

function showResult(run) {
  resultSource.textContent = run.customNote || (run.failed ? "The command check could not complete." :
    "Output from the local AyTube CLI · " + (cookiesEnabled ? "Cookies enabled" : "Guest access"));
  [resultStatus.textContent, resultStatus.dataset.state] = resultBadge(run);
  resultExit.hidden = !Number.isInteger(run.exitCode);
  resultExit.textContent = resultExit.hidden ? "" : "Exit " + run.exitCode;
  resultDuration.hidden = !Number.isFinite(run.elapsedMs);
  resultDuration.textContent = resultDuration.hidden ? "" : run.elapsedMs + " ms";
  document.querySelector("#console-command").textContent = "$ " + run.commandLine;
  const stdout = run.stdout?.trimEnd();
  const stderr = run.stderr?.trimEnd();
  const output = [stdout, stderr && "stderr\n" + stderr].filter(Boolean).join("\n\n");
  formatOutput(output || "Command completed with no output.");
  document.querySelector("#copy-result").disabled = !output;
  const files = run.files || [];
  resultFiles.hidden = files.length === 0;
  resultFiles.replaceChildren(...files.map(file => {
    const row = document.createElement("li");
    const name = document.createElement("code");
    name.textContent = file.name;
    row.append(name, " · " + new Intl.NumberFormat().format(file.bytes) + " bytes");
    return row;
  }));
}

function renderHistory() {
  historyEmpty.hidden = runs.length > 0;
  clearHistory.disabled = runs.length === 0;
  historyList.replaceChildren(...runs.map(run => {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    const label = document.createElement("code");
    label.textContent = run.name;
    const badge = document.createElement("span");
    [badge.textContent, badge.dataset.state] = resultBadge(run);
    button.append(label, badge);
    button.addEventListener("click", () => { if (!running) showResult(run); });
    item.append(button);
    return item;
  }));
}

async function runCheck() {
  if (running || detectingRunner || !editor.reportValidity()) return;
  const config = state();
  const commandLine = shellSource(config);
  const upload = { command: config.command, target: config.target, itag: config.itag, quality: config.quality,
    audio: config.audio, json: config.json, noVerify: config.noVerify, limit: config.limit,
    workers: config.workers, quiet: config.quiet, verbose: config.verbose };
  let run = { name: config.command, commandLine };
  if (!runnerAvailable) {
    const invalid = config.command === "batch"
      ? config.batch.length === 0 || config.batch.length > 3 || config.batch.some(value => !extractVideoId(value))
      : !CONFIG.has(config.command) && config.command !== "search" && !extractVideoId(config.target);
    if (invalid) {
      run = { ...run, failed: true, stdout: "Enter a valid YouTube video ID or URL (e.g. dQw4w9WgXcQ or https://www.youtube.com/watch?v=dQw4w9WgXcQ)." };
    } else {
      running = true;
      checkButton.disabled = true;
      consolePanel.setAttribute("aria-busy", "true");
      resultStatus.dataset.state = "running";
      resultStatus.textContent = "Checking";
      document.querySelector("#console-command").textContent = "$ " + commandLine;
      consoleOutput.textContent = "Running live browser check…";
      try {
        const res = await runBrowserBackedCheck(config);
        run = { ...run, ...res, customNote: res.note };
      } catch (err) {
        run = { ...run, failed: true, stdout: err.message };
      } finally {
        checkButton.disabled = false;
        running = false;
        consolePanel.removeAttribute("aria-busy");
      }
    }
  } else {
    running = true;
    checkButton.disabled = true;
    consolePanel.setAttribute("aria-busy", "true");
    resultStatus.dataset.state = "running";
    resultStatus.textContent = "Running";
    resultSource.textContent = "Executing AyTube in the local playground.";
    resultExit.hidden = resultDuration.hidden = resultFiles.hidden = true;
    document.querySelector("#copy-result").disabled = true;
    document.querySelector("#console-command").textContent = "$ " + commandLine;
    consoleOutput.textContent = "Waiting for the local CLI…";
    try {
      const response = await fetch("/api/playground/run", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(upload), signal: AbortSignal.timeout(158000),
      });
      const data = await response.json();
      if (!response.ok || data.source !== "local-cli") throw new Error(data.error || "The local runner returned an invalid response.");
      run = { ...run, ...data, commandLine: data.argv.map(shellQuote).join(" ") };
    } catch (error) {
      run = { ...run, failed: true, stdout: error.message };
    } finally {
      checkButton.disabled = false;
      running = false;
      consolePanel.removeAttribute("aria-busy");
    }
  }
  runs.unshift(run);
  if (runs.length > 6) runs.pop();
  renderHistory();
  showResult(run);
}

for (const event of ["input", "change"]) {
  editor.addEventListener(event, eventInfo => {
    if (eventInfo.target === fields.cmd) {
      const command = fields.cmd.value;
      if (command === "search") fields.target.value = "lofi hip hop";
      else if (command === "batch") fields.target.value = DEFAULT_VIDEO;
      else if (fields.target.value === "lofi hip hop" || fields.target.value.includes(",")) fields.target.value = DEFAULT_VIDEO;
    }
    updateBuilder();
  });
}
for (const button of sourceTabs) {
  button.addEventListener("click", () => {
    language = button.dataset.source;
    window.AyTubeDocs.activate(sourceTabs, button);
    updateBuilder();
  });
}
for (const button of document.querySelectorAll("[data-preset]")) {
  button.addEventListener("click", () => applyPreset(button.dataset.preset));
}
for (const button of document.querySelectorAll("[data-check-command]")) {
  button.hidden = false;
  button.setAttribute("aria-label", "Check aytube " + button.dataset.checkCommand);
  button.addEventListener("click", () => {
    if (running) return;
    applyPreset(button.dataset.checkCommand);
    playground.scrollIntoView({ block: "start" });
    checkButton.focus({ preventScroll: true });
    editor.requestSubmit();
  });
}
editor.addEventListener("submit", event => {
  event.preventDefault();
  runCheck();
});
editor.addEventListener("keydown", event => {
  if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
    event.preventDefault();
    if (!running) editor.requestSubmit();
  }
});
document.querySelector("#reset-builder").addEventListener("click", () => {
  editor.reset();
  updateBuilder();
});
clearHistory.addEventListener("click", () => {
  runs.length = 0;
  renderHistory();
});

async function detectRunner() {
  if (location.protocol !== "http:" || location.hostname !== "127.0.0.1") return;
  detectingRunner = true;
  runnerStatus.textContent = "Checking local runner";
  checkButton.disabled = true;
  try {
    const response = await fetch("/api/playground/status", { signal: AbortSignal.timeout(4000), cache: "no-store" });
    if (!response.ok) throw new Error();
    const status = await response.json();
    if (status.source !== "local-cli") throw new Error();
    runnerAvailable = true;
    cookiesEnabled = status.cookiesEnabled === true;
    runnerStatus.dataset.state = "live";
    runnerStatus.textContent = "Local CLI · " + status.version;
    document.querySelector("#open-local-playground").href = location.origin + "/#playground";
    resultSource.textContent = "Connected to local AyTube. FFmpeg " + (status.ffmpeg ? "available" : "missing") +
      " · Node.js " + (status.node ? "available" : "missing") + " · " + (cookiesEnabled ? "Cookies enabled" : "Guest access");
  } catch {
    runnerStatus.textContent = "Browser live mode";
  } finally {
    detectingRunner = false;
    checkButton.disabled = false;
    updateBuilder();
  }
}
updateBuilder();
detectRunner();

async function jsonProbe(url) {
  const response = await fetch(url, { signal: AbortSignal.timeout(7000), credentials: "omit" });
  if (!response.ok) throw new Error("HTTP " + response.status);
  return response.json();
}

function thumbnailProbe(url) {
  return new Promise((resolve, reject) => {
    const image = new Image();
    const finish = (callback, value) => {
      clearTimeout(timer);
      image.onload = image.onerror = null;
      callback(value);
    };
    const timer = setTimeout(() => finish(reject, new Error("Timed out")), 7000);
    image.onload = () => {
      if (image.naturalWidth < 320) finish(reject, new Error("Only a placeholder was returned"));
      else finish(resolve, image);
    };
    image.onerror = () => finish(reject, new Error("Image request failed"));
    image.referrerPolicy = "no-referrer";
    image.src = url;
  });
}

const browserForm = document.querySelector("#browser-checks");
const browserMessage = document.querySelector("#probe-message");
const probeImage = document.querySelector("#probe-image");

async function runBrowserChecks() {
  const id = extractVideoId(document.querySelector("#live-video-input").value.trim());
  if (!id) {
    browserMessage.textContent = "Enter a valid YouTube video ID or URL (e.g. dQw4w9WgXcQ or https://www.youtube.com/watch?v=dQw4w9WgXcQ).";
    return;
  }
  const submit = browserForm.querySelector("button");
  if (submit.disabled) return;
  submit.disabled = true;
  probeImage.replaceChildren();
  probeImage.hidden = true;
  browserMessage.textContent = "Checking live browser endpoints for " + id + "…";
  const probes = [
    ["oembed", "video", async () => {
      const video = await fetchLiveOembed(id);
      return [video.title, video.author_name, video.author_url].filter(Boolean).join(" · ");
    }],
    ["thumbs", "thumbs", async () => {
      const thumbs = await probeThumbSet(id);
      const best = thumbs.find(t => t.ok);
      if (!best) throw new Error("No thumbnail resolved");
      const preview = new Image();
      preview.src = best.url;
      preview.alt = "YouTube thumbnail for " + id;
      preview.referrerPolicy = "no-referrer";
      probeImage.append(preview);
      probeImage.hidden = false;
      return thumbs.filter(t => t.ok).map(t => `${t.label} (${t.width}×${t.height})`).join(" · ");
    }],
    ["github", "github", async () => {
      const [repo, commit] = await Promise.all([
        jsonProbe("https://api.github.com/repos/Sinchu-xD/AyTube"),
        jsonProbe("https://api.github.com/repos/Sinchu-xD/AyTube/commits/main").catch(() => null),
      ]);
      const sha = commit && commit.sha ? commit.sha.slice(0, 7) : repo.default_branch;
      return `${repo.full_name} · ${sha} · ★ ${repo.stargazers_count} · ${repo.license ? repo.license.spdx_id : "MIT"}`;
    }],
    ["pypi", "pypi", async () => {
      const data = await jsonProbe("https://pypi.org/pypi/aytube/json");
      const count = Object.keys(data.releases || {}).length;
      return `aytube ${data.info.version} (${count} releases) · Python ${data.info.requires_python}`;
    }],
  ];
  const results = await Promise.all(probes.map(async ([statusId, detailsId, check]) => {
    const status = document.getElementById("status-" + statusId);
    const details = document.getElementById("probe-" + detailsId);
    status.dataset.state = "running";
    status.textContent = "Checking";
    details.textContent = "Waiting for response…";
    const start = performance.now();
    try {
      details.textContent = await check();
      status.textContent = Math.round(performance.now() - start) + " ms";
      status.dataset.state = "pass";
      return true;
    } catch (error) {
      status.textContent = "Unavailable";
      status.dataset.state = "fail";
      details.textContent = error instanceof TypeError ? "Request unavailable in this browser." : error.message;
      return false;
    }
  }));
  browserMessage.textContent = results.filter(Boolean).length + " of " + results.length + " live browser checks responded.";
  submit.disabled = false;
}

browserForm.addEventListener("submit", event => {
  event.preventDefault();
  runBrowserChecks();
});
runBrowserChecks();
