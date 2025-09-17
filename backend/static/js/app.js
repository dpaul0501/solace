// backend/static/js/app.js
console.debug("app.js loaded");

window.$  ||= (sel) => document.querySelector(sel);
window.$$ ||= (sel) => Array.from(document.querySelectorAll(sel));

window.__ready ||= function (fn) {
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", fn, { once: true });
  } else {
    fn();
  }
};
