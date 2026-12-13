"use strict";

const root = document.documentElement;
const preference = window.matchMedia("(prefers-color-scheme: dark)");
const themeButton = document.querySelector("#toggle-theme");
const themeKey = "aytube-docs-theme";

try {
  const savedTheme = localStorage.getItem(themeKey);
  if (savedTheme === "light" || savedTheme === "dark") root.dataset.theme = savedTheme;
} catch {
  // System appearance still works when local storage is unavailable.
}

function syncThemeButton() {
  const dark = root.dataset.theme ? root.dataset.theme === "dark" : preference.matches;
  themeButton.setAttribute("aria-pressed", String(dark));
}

syncThemeButton();
themeButton.hidden = false;
preference.addEventListener("change", syncThemeButton);
themeButton.addEventListener("click", () => {
  root.dataset.theme = themeButton.getAttribute("aria-pressed") === "true" ? "light" : "dark";
  syncThemeButton();
  try {
    localStorage.setItem(themeKey, root.dataset.theme);
  } catch {
    // Keep the current page's theme when persistence is unavailable.
  }
});

const navigation = Array.from(document.querySelectorAll(".side-nav a"));
function updateLocation() {
  const current = location.hash.startsWith("#command-") ? "#cli" : location.hash || "#overview";
  for (const link of navigation) {
    if (link.hash === current) link.setAttribute("aria-current", "location");
    else link.removeAttribute("aria-current");
  }
}
updateLocation();
window.addEventListener("hashchange", updateLocation);

const copyStatus = document.querySelector("#copy-status");

for (const snippet of document.querySelectorAll(".snippet")) {
  const code = snippet.querySelector("code");
  const button = document.createElement("button");
  button.className = "copy-button";
  button.type = "button";
  button.textContent = "Copy";
  button.setAttribute("aria-label", "Copy code");
  let resetTimer;
  button.addEventListener("click", async () => {
    clearTimeout(resetTimer);
    try {
      await navigator.clipboard.writeText(code.textContent);
      button.textContent = "Copied";
      copyStatus.textContent = "Code copied.";
    } catch {
      const range = document.createRange();
      range.selectNodeContents(code);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      button.textContent = "Selected";
      copyStatus.textContent = "Code selected. Copy it with your keyboard or selection menu.";
    }
    resetTimer = setTimeout(() => {
      button.textContent = "Copy";
      copyStatus.textContent = "";
    }, 1600);
  });
  snippet.append(button);
}

const searchButton = document.querySelector("#open-search");
const searchDialog = document.querySelector("#search-dialog");
const searchInput = document.querySelector("#search-input");
const searchResults = document.querySelector("#search-results");
const emptyMessage = document.querySelector("#search-empty");
const searchEntries = [
  ...navigation.map(link => {
    const section = document.getElementById(link.hash.slice(1));
    const heading = section.querySelector("h2")?.textContent || "";
    const options = link.hash === "#options" ? section.textContent : "";
    return {
      title: link.textContent,
      href: link.hash,
      keywords: [heading, section.dataset.search, options].join(" "),
    };
  }),
  ...Array.from(document.querySelectorAll(".command"), command => ({
    title: command.querySelector("h3").textContent,
    href: "#" + command.id,
    keywords: command.dataset.search + " " + command.querySelector("code").textContent,
  })),
];

function displayResults() {
  const terms = searchInput.value.toLowerCase().trim().split(/\s+/).filter(Boolean);
  const matches = searchEntries.filter(entry => {
    const text = (entry.title + " " + entry.keywords).toLowerCase();
    return terms.every(term => text.includes(term));
  }).slice(0, 9);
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
