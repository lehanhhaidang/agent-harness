/*
 * Chat widget loader. The host page includes this script and calls
 * `BesoChat.init(config)` (`HarnessChat`, the name before the project was renamed, still works):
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
  var PREFIX = "beso:";
  var FROM_WIDGET = { ready: true, "token-request": true, "session-request": true, close: true };
  var HANDSHAKE_INTERVAL_MS = 250;
  var HANDSHAKE_TIMEOUT_MS = 15000;

  function init(config) {
    if (!config || typeof config.appCode !== "string" || !config.appCode) {
      throw new Error("BesoChat.init needs an appCode.");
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

  function floating(config, iframe) {
    var frame = document.createElement("div");
    frame.style.cssText =
      "position:fixed;right:20px;bottom:84px;width:380px;max-width:calc(100vw - 40px);" +
      "height:600px;max-height:calc(100vh - 120px);border-radius:12px;overflow:hidden;" +
      "box-shadow:0 10px 30px rgba(0,0,0,.2);background:#fff;z-index:2147483646;display:none;";
    frame.appendChild(iframe);

    var button = document.createElement("button");
    button.type = "button";
    button.textContent = config.launcherLabel || "Chat";
    button.setAttribute("aria-expanded", "false");
    button.style.cssText =
      "position:fixed;right:20px;bottom:20px;height:48px;padding:0 20px;border:0;" +
      "border-radius:24px;background:#3b5bdb;color:#fff;font:600 15px system-ui,sans-serif;" +
      "cursor:pointer;z-index:2147483647;box-shadow:0 4px 14px rgba(0,0,0,.25);";

    function setOpen(open) {
      frame.style.display = open ? "block" : "none";
      button.setAttribute("aria-expanded", String(open));
    }
    button.addEventListener("click", function () {
      setOpen(frame.style.display === "none");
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

  window.BesoChat = { init: init };
  window.HarnessChat = window.BesoChat;
})();
