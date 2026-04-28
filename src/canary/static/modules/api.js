function getApiToken() {
  // 优先从 sessionStorage 缓存读取
  const cached = sessionStorage.getItem("canary_api_token");
  if (cached) return cached;
  // 其次从 URL 查询参数 ?token=xxx 读取并缓存
  const params = new URLSearchParams(location.search);
  const fromUrl = params.get("token") || "";
  if (fromUrl) {
    sessionStorage.setItem("canary_api_token", fromUrl);
  }
  return fromUrl;
}

export async function api(path, options = {}) {
  const token = getApiToken();
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  const response = await fetch(path, {
    ...options,
    headers,
  });
  const text = await response.text();
  let data;
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    throw new Error(
      !response.ok
        ? `\u8BF7\u6C42\u5931\u8D25 (${response.status}): ${text.slice(0, 200)}`
        : `\u54CD\u5E94\u683C\u5F0F\u5F02\u5E38: ${text.slice(0, 200)}`
    );
  }
  if (!response.ok) {
    throw new Error(data.detail || data.message || `\u8BF7\u6C42\u5931\u8D25 (${response.status})`);
  }
  return data;
}

export function wsUrl(path) {
  const token = getApiToken();
  const base = `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}${path}`;
  return token ? `${base}?token=${encodeURIComponent(token)}` : base;
}
