/** Services whose sign-in is filled in; the admin adds the id and secret of their own app there. */
export const SIGN_IN_SERVICES = {
  google: {
    // Without these two Google gives no token that lasts longer than an hour.
    auth_url: "https://accounts.google.com/o/oauth2/v2/auth?access_type=offline&prompt=consent",
    token_url: "https://oauth2.googleapis.com/token",
    scope: [
      "https://www.googleapis.com/auth/spreadsheets",
      "https://www.googleapis.com/auth/drive.file",
      "https://www.googleapis.com/auth/drive.metadata",
      "https://mail.google.com/",
    ].join(" "),
    hosts: ["sheets.googleapis.com", "gmail.googleapis.com", "www.googleapis.com"],
    client_auth: "body",
  },
  x: {
    auth_url: "https://x.com/i/oauth2/authorize",
    token_url: "https://api.x.com/2/oauth2/token",
    scope: [
      "tweet.read",
      "tweet.write",
      "users.read",
      "like.write",
      "list.write",
      "dm.write",
      "dm.read",
      "offline.access",
    ].join(" "),
    hosts: ["api.x.com"],
    client_auth: "header",
  },
  other: { auth_url: "", token_url: "", scope: "", hosts: [], client_auth: "header" },
} as const;

export type SignInService = keyof typeof SIGN_IN_SERVICES;
