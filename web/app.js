"use strict";
const main = document.querySelector("main");
const header = document.querySelector("header");
const menu = document.querySelector("#menu");
const announcer = document.querySelector('[role="status"]');
const views = { home, sandbox, traces, evidence, architecture };

function toggleMenu(open) {
  header.classList.toggle("open", open);
  menu.setAttribute("aria-expanded", String(open));
  menu.textContent = open ? "Close" : "Menu";
}
menu.addEventListener("click", () => toggleMenu(!header.classList.contains("open")));
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && header.classList.contains("open")) {
    toggleMenu(false);
    menu.focus();
  }
});
header.addEventListener("focusout", (event) => {
  if (event.relatedTarget && !header.contains(event.relatedTarget)) toggleMenu(false);
});
document.querySelector(".skip").addEventListener("click", (event) => {
  event.preventDefault();
  toggleMenu(false);
  main.focus({ preventScroll: true });
  main.scrollIntoView();
});

function startPage() {
  window.scrollTo(0, 0);
  main.focus({ preventScroll: true });
}
document.addEventListener("click", (event) => {
  const link = event.target.closest("a[href]");
  if (
    !link ||
    event.defaultPrevented ||
    event.ctrlKey ||
    event.metaKey ||
    event.shiftKey ||
    event.altKey
  )
    return;
  toggleMenu(false);
  // Following a link to the current fragment does not fire hashchange.
  if (link.getAttribute("href") === location.hash) {
    event.preventDefault();
    startPage();
  }
});

function announceOutcome() {
  const get = (selector) => main.querySelector(selector)?.textContent.trim();
  const parts = [
    get("select option:checked"),
    get("[aria-pressed=true]"),
    get(".summary h3"),
    get(".report h2"),
    get(".report aside h3"),
    get(".unavailable h2"),
  ];
  for (const outcome of main.querySelectorAll(".outcome")) {
    parts.push(
      [
        outcome.querySelector("h3").textContent,
        outcome.querySelector("small").textContent,
        outcome.querySelector(".receipt p").textContent,
      ].join(". "),
    );
  }
  announcer.textContent = parts.filter(Boolean).join(". ");
}
function render() {
  let [page, id, arm] = location.hash.slice(1).split("/");
  if (!Object.hasOwn(views, page)) {
    page = "home";
    id = undefined;
    arm = undefined;
  }
  toggleMenu(false);
  for (const link of header.querySelectorAll("nav a")) {
    if (link.hash === "#" + page) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  main.innerHTML = views[page](id, arm);
  document.title =
    "Polaris — " +
    (page === "home" ? "Customer acceptance lab" : main.querySelector("h1").textContent);
}
function change(hash, selector) {
  const y = window.scrollY;
  if (location.hash !== "#" + hash) history.pushState(null, "", "#" + hash);
  render();
  window.scrollTo(0, y);
  main.querySelector(selector)?.focus({ preventScroll: true });
  announceOutcome();
}
const copyTimers = new WeakMap();
async function copyCommand(button) {
  const code = button.previousElementSibling;
  clearTimeout(copyTimers.get(button));
  try {
    await navigator.clipboard.writeText(code.textContent);
    if (!button.isConnected) return;
    button.textContent = "Copied";
    announcer.textContent = "Command copied.";
  } catch {
    if (!button.isConnected) return;
    window.getSelection()?.selectAllChildren(code);
    button.textContent = "Select text";
    announcer.textContent = "Command selected. Copy the selection manually.";
  }
  copyTimers.set(
    button,
    setTimeout(() => (button.textContent = "Copy"), 1500),
  );
}
main.addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  const { mode, hash } = button.dataset;
  if (mode || hash) change(mode ? "home/" + mode : hash, 'button[aria-pressed="true"]');
  else if (button.hasAttribute("data-copy")) copyCommand(button);
  else if (button.hasAttribute("data-retry")) location.reload();
});
main.addEventListener("change", (event) => {
  if (event.target.matches("select")) change(event.target.value, "select");
});
window.addEventListener("hashchange", () => {
  render();
  announcer.textContent = "";
  startPage();
});
// Leave the skip link first in the initial tab order.
render();
