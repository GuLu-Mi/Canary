export const state = {
  devices: [],
  nodes: [],
  apps: [],
  sessions: [],
  currentSessionId: null,
  socket: null,
  detail: null,
  frozen: false,
  stopping: null,
  deviceDropdownOpen: false,
  deviceActiveIndex: -1,
  bundleDropdownOpen: false,
  bundleActiveIndex: -1,
  bundleLoading: false,
  bundleLoadError: false,
  appLoadToken: 0,
  homeTab: "sessions",
  detailMode: "home",
  compareDetail: null,
  collectionLocked: false,
};

export const MAX_LIVE_POINTS_PER_METRIC = 5000;
export const MAX_RENDER_POINTS_PER_METRIC = 800;
export const APP_STATE = window.__APP_STATE__ || {};
export const COLLECTION_ENABLED = APP_STATE.collection_enabled !== false;
export const SHOW_NODES = APP_STATE.show_nodes === true;
export const SESSION_HEARTBEAT_INTERVAL_MS = Math.max(5000, Number(APP_STATE.session_heartbeat_interval_sec || 15) * 1000);

export const STATUS_LABELS = {
  queued: "排队中",
  starting: "启动中",
  running: "采集中",
  stopping: "停止中",
  finished: "已完成",
  error: "失败",
};
