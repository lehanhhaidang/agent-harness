/*
 * Chat widget loader. The host page includes this script and calls
 * `HarnessChat.init(config)`:
 *
 *   appCode       required; the app code from the Admin UI
 *   siteKey       public site key, for visitors who are not signed in
 *   getHostToken  async () => string; a short-lived ES256 token from the host
 *                 backend, for signed-in visitors (asked for again on expiry)
 *   getSession    async () => { token, expiresIn }; a console-issued widget
 *                 session from the Admin UI host page
 *   theme         { "--color-primary": "...", ... } CSS variables for the widget
 *   container     element to render into; without it a floating button opens the chat
 *   launcherLabel text of the floating button (default "Chat")
 *
 * The loader and the widget talk only through postMessage. Every message is
 * sent with an explicit target origin, and every received message is checked
 * for its origin, its source window, and an allowlisted type. The protocol is
 * described in docs/WIDGET_EMBED.md.
 */
(function () {
  "use strict";

  var script = document.currentScript;
  var widgetOrigin = script && script.src ? new URL(script.src).origin : window.location.origin;
  var PREFIX = "harness:";
  var FROM_WIDGET = { ready: true, "token-request": true, "session-request": true, close: true };
  var HANDSHAKE_INTERVAL_MS = 250;
  var HANDSHAKE_TIMEOUT_MS = 15000;

  function init(config) {
    if (!config || typeof config.appCode !== "string" || !config.appCode) {
      throw new Error("HarnessChat.init needs an appCode.");
    }
    var iframe = document.createElement("iframe");
    iframe.src = widgetOrigin + "/chat/" + encodeURIComponent(config.appCode);
    iframe.title = config.title || "Chat";
    iframe.allow = "clipboard-write";
    iframe.style.cssText = "border:0;width:100%;height:100%;display:block;";

    var panel = config.container ? mount(config.container, iframe) : floating(config, iframe);
    var disconnect = connect(config, iframe, panel);
    return {
      close: panel.close,
      destroy: function () {
        disconnect();
        panel.remove();
      },
    };
  }

  function mount(container, iframe) {
    container.appendChild(iframe);
    return {
      close: function () {},
      remove: function () {
        iframe.remove();
      },
    };
  }

  var RADIUS_PX = { sm: "10px", md: "16px", lg: "22px" };
  var CHAT_ICON =
    '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
    'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    '<path d="M7.9 20A9 9 0 1 0 4 16.1L2 22Z"/></svg>';

  function floating(config, iframe) {
    var open = false;
    var frame = document.createElement("div");
    frame.style.cssText =
      "position:fixed;right:20px;bottom:84px;width:380px;max-width:calc(100vw - 40px);" +
      "height:600px;max-height:calc(100vh - 120px);border-radius:16px;overflow:hidden;" +
      "box-shadow:0 24px 60px -12px rgba(0,0,0,.45),0 0 0 1px rgba(127,127,127,.18);" +
      "background:#141519;z-index:2147483646;opacity:0;transform:translateY(12px) scale(.96);" +
      "transform-origin:bottom right;pointer-events:none;visibility:hidden;" +
      "transition:transform 200ms cubic-bezier(.2,.8,.2,1),opacity 160ms ease,visibility 200ms;";
    frame.appendChild(iframe);

    var button = document.createElement("button");
    button.type = "button";
    button.setAttribute("aria-expanded", "false");
    button.setAttribute("aria-label", config.launcherLabel || "Chat");
    button.style.cssText =
      "position:fixed;right:20px;bottom:20px;height:48px;padding:0 18px;border:0;" +
      "border-radius:24px;background:#4f6ef7;color:#fff;font:500 14px system-ui,sans-serif;" +
      "display:inline-flex;align-items:center;justify-content:center;gap:8px;" +
      "cursor:pointer;z-index:2147483647;" +
      "box-shadow:inset 0 1px 0 rgba(255,255,255,.22),0 8px 24px rgba(0,0,0,.28);" +
      "transition:transform 150ms cubic-bezier(.2,.8,.2,1),filter 150ms;";
    var labelSpan = document.createElement("span");
    labelSpan.textContent = config.launcherLabel || "Chat";
    button.innerHTML = CHAT_ICON;
    button.appendChild(labelSpan);

    function applyAppearance(appearance) {
      if (!appearance || typeof appearance !== "object") return;
      if (appearance.accent_color) button.style.background = appearance.accent_color;
      if (appearance.theme === "light") frame.style.background = "#ffffff";
      else if (appearance.theme === "dark") frame.style.background = "#141519";
      if (appearance.radius && RADIUS_PX[appearance.radius]) {
        frame.style.borderRadius = RADIUS_PX[appearance.radius];
      }
      var isLeft = appearance.position === "left";
      frame.style.right = isLeft ? "auto" : "20px";
      frame.style.left = isLeft ? "20px" : "auto";
      frame.style.transformOrigin = isLeft ? "bottom left" : "bottom right";
      button.style.right = isLeft ? "auto" : "20px";
      button.style.left = isLeft ? "20px" : "auto";
      var label = config.launcherLabel || appearance.launcher_label || "Chat";
      button.setAttribute("aria-label", label);
      labelSpan.textContent = label;
      if (appearance.launcher_style === "circle") {
        button.style.width = "48px";
        button.style.padding = "0";
        labelSpan.style.display = "none";
      } else {
        button.style.width = "auto";
        button.style.padding = "0 18px";
        labelSpan.style.display = "inline";
      }
    }

    if (typeof fetch === "function") {
      fetch(widgetOrigin + "/widget/api/apps/" + encodeURIComponent(config.appCode))
        .then(function (res) {
          return res.ok ? res.json() : null;
        })
        .then(function (data) {
          if (data && data.appearance) applyAppearance(data.appearance);
        })
        .catch(function () {});
    }

    function setOpen(next) {
      open = next;
      frame.style.visibility = open ? "visible" : "hidden";
      frame.style.opacity = open ? "1" : "0";
      frame.style.transform = open ? "translateY(0) scale(1)" : "translateY(12px) scale(.96)";
      frame.style.pointerEvents = open ? "auto" : "none";
      button.setAttribute("aria-expanded", String(open));
    }
    button.addEventListener("click", function () {
      setOpen(!open);
    });
    document.body.appendChild(frame);
    document.body.appendChild(button);
    return {
      close: function () {
        setOpen(false);
        button.focus();
      },
      remove: function () {
        frame.remove();
        button.remove();
      },
    };
  }

  function connect(config, iframe, panel) {
    var ready = false;
    var started = Date.now();

    function send(type, payload) {
      if (!iframe.contentWindow) return;
      var message = { type: PREFIX + type };
      for (var key in payload) message[key] = payload[key];
      iframe.contentWindow.postMessage(message, widgetOrigin);
    }

    // The widget may attach its listener after the iframe's load event, so the
    // init message repeats until the widget answers `ready`.
    var timer = setInterval(function () {
      if (ready || Date.now() - started > HANDSHAKE_TIMEOUT_MS) {
        clearInterval(timer);
        return;
      }
      send("init", {
        siteKey: typeof config.siteKey === "string" ? config.siteKey : null,
        signedIn: typeof config.getHostToken === "function",
        consoleSession: typeof config.getSession === "function",
        theme: config.theme && typeof config.theme === "object" ? config.theme : {},
      });
    }, HANDSHAKE_INTERVAL_MS);

    function onMessage(event) {
      if (event.origin !== widgetOrigin || event.source !== iframe.contentWindow) return;
      var data = event.data;
      if (!data || typeof data.type !== "string" || data.type.indexOf(PREFIX) !== 0) return;
      var type = data.type.slice(PREFIX.length);
      if (!FROM_WIDGET[type]) return;

      if (type === "ready") {
        ready = true;
      } else if (type === "close") {
        panel.close();
      } else if (type === "token-request") {
        answerTokenRequest(config, send, data.requestId);
      } else if (type === "session-request") {
        answerSessionRequest(config, send, data.requestId);
      }
    }

    window.addEventListener("message", onMessage);
    return function () {
      clearInterval(timer);
      window.removeEventListener("message", onMessage);
    };
  }

  function answerTokenRequest(config, send, requestId) {
    if (typeof requestId !== "string" || typeof config.getHostToken !== "function") return;
    Promise.resolve()
      .then(function () {
        return config.getHostToken();
      })
      .then(
        function (token) {
          send("token", {
            requestId: requestId,
            hostToken: typeof token === "string" ? token : null,
          });
        },
        function () {
          send("token", { requestId: requestId, hostToken: null });
        },
      );
  }

  function answerSessionRequest(config, send, requestId) {
    if (typeof requestId !== "string" || typeof config.getSession !== "function") return;
    Promise.resolve()
      .then(function () {
        return config.getSession();
      })
      .then(
        function (result) {
          var valid =
            result &&
            typeof result.token === "string" &&
            result.token.length > 0 &&
            typeof result.expiresIn === "number" &&
            result.expiresIn > 0;
          send("session", {
            requestId: requestId,
            session: valid ? { token: result.token, expiresIn: result.expiresIn } : null,
          });
        },
        function () {
          send("session", { requestId: requestId, session: null });
        },
      );
  }

  window.HarnessChat = { init: init };
})();
