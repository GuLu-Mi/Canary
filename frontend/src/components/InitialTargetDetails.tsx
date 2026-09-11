import type { SessionSummary } from '../api/types';

export function InitialTargetDetails({session}: {session: SessionSummary}) {
  const target = session.target;
  if (!target || !Object.keys(target).length) return null;
  const waitingForApp = target.pid === 0;
  const fields: Array<[string, unknown]> = [
    ['进程', target.process_name], ['进程范围', typeof target.is_main === 'boolean' ? (target.is_main ? '主进程' : '所选进程') : null], ['PID', waitingForApp ? '等待应用' : target.pid], ['进程启动标识', waitingForApp ? '—' : target.starttime],
    ['UID', target.uid], ['Android 用户', session.user_id],
    ['应用版本', target.app_version], ['名称来源', target.app_name_source],
    ['Android API', target.device_api_level], ['系统构建', target.build_version],
    ['设备标识', session.device_id],
  ];
  const intervals = target.intervals_ms && typeof target.intervals_ms === 'object'
    ? Object.entries(target.intervals_ms as Record<string, unknown>) : [];
  const warnings = Array.isArray(target.warnings) ? target.warnings : [];
  return <details className="session-events initial-target">
    <summary>初始采集目标</summary>
    <p className="muted">创建任务时保存的目标与配置；采集中发生的变化见会话事件。</p>
    <dl>{fields.filter(([,value])=>value!==null && value!==undefined && value!=='').map(([label,value])=><div key={label}><dt>{label}</dt><dd>{String(value)}</dd></div>)}</dl>
    {intervals.length ? <p>采样间隔：{intervals.map(([group,value])=>`${group} ${value} ms`).join(' · ')}</p> : null}
    {warnings.length ? <ul>{warnings.map((warning,index)=><li key={index}>{String(warning)}</li>)}</ul> : null}
  </details>;
}
