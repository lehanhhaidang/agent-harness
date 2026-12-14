/**
 * "Copy prompt for AI" (spec P2-08 example 11): a ready brief for a coding assistant that connects the host.
 * It never contains a secret: no private key, API key, or site key.
 */

import { API_KEY_ENV, SIGNING_KEY_ENV } from "./snippets";

export type AiPromptInput = {
  kind: "widget" | "api";
  origin: string;
  code: string;
  kids: string[];
  rolesClaim: string;
  roleMode: "direct" | "explicit";
  roles: string[];
  issuer: string | null;
  audience: string | null;
};

type Language = "en" | "vi";

type TextKey =
  | "intro"
  | "widget"
  | "api"
  | "token"
  | "claims"
  | "roles"
  | "direct"
  | "explicit"
  | "destroy"
  | "never";

const TEXT: Record<Language, Record<TextKey, string>> = {
  en: {
    intro: "Connect my app to the Agent Harness chat assistant.",
    widget:
      'Embed the chat widget: load {origin}/embed.js and call HarnessChat.init({ appCode: "{code}", getHostToken }).',
    api: "Call {origin}/v1/chat/messages from the server with the API key in the {apiEnv} environment variable (Authorization: Bearer).",
    token:
      "For signed-in users, sign a short-lived (5 minute) ES256 JWT on the server with the PKCS #8 private key in the {keyEnv} environment variable, header kid {kids}.",
    claims:
      "Claims: sub = the user's id, {claim} = the user's roles{iss}{aud}, plus name and email when known.",
    roles: "Roles the app knows: {roles}. {mode}",
    direct: "Role values are matched to these names (case-insensitive).",
    explicit:
      "Role values go through the deployment's explicit mapping; unmapped values are ignored.",
    destroy: "Call chat.destroy() when the user signs out.",
    never: "Never send the private key or API key to the browser.",
  },
  vi: {
    intro: "Kết nối ứng dụng của tôi với trợ lý chat Agent Harness.",
    widget:
      'Nhúng widget chat: tải {origin}/embed.js rồi gọi HarnessChat.init({ appCode: "{code}", getHostToken }).',
    api: "Gọi {origin}/v1/chat/messages từ server, API key nằm trong biến môi trường {apiEnv} (Authorization: Bearer).",
    token:
      "Với người dùng đã đăng nhập, ký JWT ES256 ngắn hạn (5 phút) ở server bằng khoá bí mật PKCS #8 trong biến môi trường {keyEnv}, header kid {kids}.",
    claims:
      "Claim: sub = id người dùng, {claim} = các role của người dùng{iss}{aud}, thêm name và email nếu có.",
    roles: "Các role app đang có: {roles}. {mode}",
    direct: "Giá trị role được khớp với các tên này (không phân biệt hoa thường).",
    explicit:
      "Giá trị role đi qua bảng ánh xạ của deployment; giá trị không có trong bảng bị bỏ qua.",
    destroy: "Gọi chat.destroy() khi người dùng đăng xuất.",
    never: "Không bao giờ gửi khoá bí mật hay API key xuống trình duyệt.",
  },
};

function fill(template: string, values: Record<string, string>): string {
  return template.replace(/\{(\w+)\}/g, (_, key: string) => values[key] ?? "");
}

export function buildAiPrompt(language: string, input: AiPromptInput): string {
  const text = TEXT[language === "vi" ? "vi" : "en"];
  const values = {
    origin: input.origin,
    code: input.code,
    apiEnv: API_KEY_ENV,
    keyEnv: SIGNING_KEY_ENV,
    kids: input.kids.length ? input.kids.join(", ") : "<kid>",
    claim: input.rolesClaim,
    iss: input.issuer ? `, iss = "${input.issuer}"` : "",
    aud: input.audience ? `, aud = "${input.audience}"` : "",
    roles: input.roles.join(", ") || "-",
    mode: input.roleMode === "explicit" ? text.explicit : text.direct,
  };
  const lines = [
    text.intro,
    fill(input.kind === "widget" ? text.widget : text.api, values),
    fill(text.token, values),
    fill(text.claims, values),
    fill(text.roles, values),
    ...(input.kind === "widget" ? [text.destroy] : []),
    text.never,
  ];
  return lines.map((line, index) => (index === 0 ? line : `- ${line}`)).join("\n");
}
