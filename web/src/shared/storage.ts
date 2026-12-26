/**
 * Canonical `localStorage` keys and custom `window` event names.
 *
 * Renaming a key loses what returning users saved under it, unless the old value is moved (see the script below).
 */

export const THEME_STORAGE_KEY = "dawkeep-theme";
export const THEME_CHANGE_EVENT = "dawkeep-theme-change";

export const LANGUAGE_STORAGE_KEY = "dawkeep-language";
export const LANGUAGE_CHANGE_EVENT = "dawkeep-language-change";

export const SIDEBAR_STORAGE_KEY = "dawkeep.sidebar.expanded";
export const SIDEBAR_CHANGE_EVENT = "dawkeep-sidebar-change";

export const SETUP_AGENT_CLOSED_KEY = "dawkeep.setupAgent.closed";

export const WIDGET_SESSION_ID_KEY = "dawkeep-chat-session";
export const STANDALONE_SESSION_PREFIX = "dawkeep-standalone-session:";

/**
 * Moves values saved before the project was renamed: `harness-theme` becomes `dawkeep-theme`. Runs in the head of both
 * root layouts, before any key is read. A value already saved under the new name wins.
 */
export const MOVE_OLD_STORAGE_SCRIPT = `(function(){try{var s=window.localStorage;Object.keys(s).forEach(function(k){if(!/^harness[-.]/.test(k))return;var n="dawkeep"+k.slice(7);if(s.getItem(n)===null)s.setItem(n,s.getItem(k));s.removeItem(k);});}catch(e){}})();`;
