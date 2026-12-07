/* CSAP LIBRIX shared front-end helpers */
(function () {
  "use strict";

  // ---- Loader -------------------------------------------------------------
  window.addEventListener("load", function () {
    var loader = document.getElementById("librix-loader");
    if (loader) {
      setTimeout(function () { loader.classList.add("hidden"); }, 350);
    }
  });

  // ---- Sidebar toggle (mobile) -------------------------------------------
  var toggle = document.getElementById("sidebarToggle");
  if (toggle) {
    toggle.addEventListener("click", function () {
      document.body.classList.toggle("sidebar-open");
    });
  }
  var backdrop = document.querySelector(".sidebar-backdrop");
  if (backdrop) {
    backdrop.addEventListener("click", function () {
      document.body.classList.remove("sidebar-open");
    });
  }

  // ---- CSRF helper --------------------------------------------------------
  window.librixCsrf = function () {
    var input = document.querySelector("input[name=csrfmiddlewaretoken]");
    if (input) return input.value;
    var match = document.cookie.match(/csrftoken=([^;]+)/);
    return match ? match[1] : "";
  };

  window.librixPost = function (url, payload) {
    return fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": window.librixCsrf(),
        "X-Requested-With": "XMLHttpRequest",
      },
      credentials: "same-origin",
      body: JSON.stringify(payload || {}),
    }).then(function (response) {
      return response.json().then(function (data) {
        return { ok: response.ok, status: response.status, data: data };
      });
    });
  };

  // ---- Confirm dialogs ----------------------------------------------------
  document.querySelectorAll("[data-confirm]").forEach(function (el) {
    el.addEventListener("click", function (event) {
      if (!window.confirm(el.getAttribute("data-confirm"))) {
        event.preventDefault();
        event.stopPropagation();
      }
    });
  });

  // ---- Library status card countdown -------------------------------------
  var statusCard = document.querySelector("[data-status-card]");
  if (statusCard) {
    var clock = statusCard.querySelector("[data-clock]");
    var countdown = statusCard.querySelector("[data-countdown]");
    // Align the display clock with server time; the server stays authoritative
    // for every attendance decision.
    var serverNow = parseInt(statusCard.getAttribute("data-server-now") || "0", 10);
    var offset = serverNow ? (serverNow * 1000 - Date.now()) : 0;
    var target = parseInt(statusCard.getAttribute("data-next-change") || "0", 10);

    function pad(value) { return value < 10 ? "0" + value : String(value); }

    function tick() {
      var now = new Date(Date.now() + offset);
      if (clock) {
        clock.textContent = pad(now.getHours()) + ":" + pad(now.getMinutes()) + ":" + pad(now.getSeconds());
      }
      if (countdown && target) {
        var span = Math.max(0, Math.floor(target - (Date.now() + offset) / 1000));
        var hours = Math.floor(span / 3600);
        var minutes = Math.floor((span % 3600) / 60);
        var seconds = span % 60;
        countdown.textContent = pad(hours) + ":" + pad(minutes) + ":" + pad(seconds);
        if (span === 0) { window.setTimeout(function () { window.location.reload(); }, 2500); }
      }
    }
    tick();
    window.setInterval(tick, 1000);
  }

  // ---- Book cover preview (Add / Edit book) ------------------------------
  document.querySelectorAll("[data-cover-upload]").forEach(function (wrapper) {
    var input = wrapper.querySelector("[data-cover-input]") || wrapper.querySelector("input[type=file]");
    var preview = wrapper.querySelector("[data-cover-preview]");
    var filename = wrapper.querySelector("[data-cover-filename]");
    var errorBox = wrapper.querySelector("[data-cover-client-error]");
    var defaultCover = wrapper.getAttribute("data-default-cover") || "";
    var allowed = ["image/jpeg", "image/png", "image/webp"];
    var maxBytes = 5 * 1024 * 1024;
    var objectUrl = null;

    if (!input || !preview) return;

    function showError(message) {
      if (errorBox) {
        errorBox.textContent = message;
        errorBox.classList.remove("d-none");
      }
    }

    input.addEventListener("change", function () {
      var file = input.files && input.files[0];
      if (errorBox) { errorBox.textContent = ""; errorBox.classList.add("d-none"); }
      if (!file) {
        if (objectUrl) { URL.revokeObjectURL(objectUrl); objectUrl = null; }
        if (defaultCover) { preview.src = defaultCover; }
        return;
      }
      if (allowed.indexOf(file.type) === -1) {
        showError("Unsupported file type. Choose a JPG, PNG or WEBP image.");
        input.value = "";
        return;
      }
      if (file.size > maxBytes) {
        showError("That image is larger than 5 MB. Please choose a smaller file.");
        input.value = "";
        return;
      }
      if (objectUrl) { URL.revokeObjectURL(objectUrl); }
      objectUrl = URL.createObjectURL(file);
      preview.src = objectUrl;
      if (filename) {
        filename.textContent = "Selected: " + file.name + " (save the form to upload)";
      }
    });
  });

  // ---- Auto-dismiss alerts ------------------------------------------------
  document.querySelectorAll(".alert-dismissible").forEach(function (el) {
    window.setTimeout(function () {
      if (window.bootstrap && window.bootstrap.Alert) {
        window.bootstrap.Alert.getOrCreateInstance(el).close();
      }
    }, 8000);
  });
})();
