import { useState } from "react";

export function TunnelSetupNotice({
  command,
  checking,
  onRecheck,
}: {
  command?: string | null;
  checking: boolean;
  onRecheck: () => void;
}) {
  const [copied, setCopied] = useState(false);
  const [copyError, setCopyError] = useState(false);
  const copy = async () => {
    if (!command) return;
    try {
      await navigator.clipboard.writeText(command);
      setCopied(true);
      setCopyError(false);
    } catch {
      setCopyError(true);
    }
  };
  return (
    <aside className="setup-notice" aria-label="连接准备">
      <h2>还差一步：启动 iOS 开发隧道</h2>
      <p>
        此设备需要开发隧道才能采集。请在终端执行命令，按提示输入 Mac
        登录密码，并保持该终端运行。
      </p>
      {command ? <code className="tunnel-command">{command}</code> : null}
      <div className="notice-actions">
        {command ? (
          <button
            type="button"
            className="secondary-btn"
            onClick={() => void copy()}
          >
            {copied ? "已复制" : "复制命令"}
          </button>
        ) : null}
        <button
          type="button"
          className="secondary-btn"
          onClick={onRecheck}
          disabled={checking}
        >
          {checking ? "检查中…" : "重新检查连接"}
        </button>
      </div>
      {copyError ? (
        <p role="alert">复制未成功，请选中上方命令手动复制。</p>
      ) : null}
    </aside>
  );
}
