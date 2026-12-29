// The saved favourites, and the buttons that change them. This is included in
// the page by Jinja2, which fills in anything in double curly brackets.
//
// Saved in localStorage as {"version": 1, "channels": ["BBCTwoHD.uk"]}, with
// the ids from channels.json in the order they were added.
"use strict";

const favourites = (() => {
  const KEY = "favourites";
  const NOT_SAVED = {{ wording.favourite_not_saved | tojson }};

  // Throws an error if the browser blocks storage. Damaged data counts as none.
  function saved() {
    const text = localStorage.getItem(KEY);
    try {
      const value = JSON.parse(text);
      if (value && Array.isArray(value.channels)) return value;
    } catch (error) { /* not JSON */ }
    return { version: 1, channels: [] };
  }

  function list() {
    return [...new Set(saved().channels.filter((id) => typeof id === "string"))];
  }

  function available() {
    try {
      list();
      localStorage.setItem(KEY + "-test", "1");
      localStorage.removeItem(KEY + "-test");
      return true;
    } catch (error) {
      return false;
    }
  }

  // Reads the list again first, as another tab may have changed it.
  function save(change) {
    const channels = change(list());
    localStorage.setItem(KEY, JSON.stringify({ ...saved(), channels }));
  }

  const add = (id) => save((ids) => (ids.includes(id) ? ids : [...ids, id]));
  const remove = (id) => save((ids) => ids.filter((other) => other !== id));

  // WebKit is the engine that deletes data after a week away. Only it is asked
  // to keep the data, as Firefox would show a permission question.
  const isWebKit = /^Apple/.test(navigator.vendor || "");

  function askToKeep() {
    if (isWebKit && navigator.storage && navigator.storage.persist) {
      navigator.storage.persist().catch(() => {});
    }
  }

  function showButtons() {
    let ids = [];
    try { ids = list(); } catch (error) { /* pressing a button explains */ }
    for (const button of document.querySelectorAll("button.favourite")) {
      if (!button.dataset.add) button.dataset.add = button.textContent;
      const added = ids.includes(button.dataset.channel);
      const text = added ? button.dataset.remove : button.dataset.add;
      // Leaving unchanged text alone stops screen readers repeating it.
      if (button.textContent !== text) button.textContent = text;
      button.classList.toggle("added", added);
    }
  }

  function press(button) {
    const error = button.parentElement.querySelector(".error");
    if (error) error.remove();
    try {
      const id = button.dataset.channel;
      if (list().includes(id)) {
        remove(id);
      } else {
        add(id);
        askToKeep();
      }
    } catch (failure) {
      const message = document.createElement("p");
      message.className = "error";
      message.setAttribute("role", "alert");
      button.after(message);
      message.textContent = NOT_SAVED;
    }
    showButtons();
  }

  document.addEventListener("click", (event) => {
    const button = event.target.closest("button.favourite");
    if (button) press(button);
  });
  // Changed in another tab, or on another page before going back to this one.
  window.addEventListener("storage", showButtons);
  window.addEventListener("pageshow", showButtons);

  document.documentElement.classList.add("can-save");
  showButtons();

  return { list, save, available, isWebKit, showButtons };
})();
