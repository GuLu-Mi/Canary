import { describe, expect, it } from 'vitest';
import { buildChartSpecs } from './chart';
import { applySessionEvent } from './session-detail';
import { sessionDetailFixture } from '../test/fixtures';

describe('Android capture semantics', () => {
  it('uses saved definitions without inventing unavailable metrics', () => {
    const detail = {...sessionDetailFixture, definitions:[{metric_id:'android.rss',group:'memory',label:'主进程 RSS',unit:'MiB',source:'android.proc',scope:'main_process',order:20,aggregation:'gauge',normalization:'none',semantics_version:1}], metrics:{}} as typeof sessionDetailFixture;
    expect(buildChartSpecs(detail).map(s=>[s.metricName,s.title,s.unit])).toEqual([['android.rss','主进程 RSS','MiB']]);
  });
  it('opens and closes gaps with state events without fabricated samples', () => {
    const detail = {...sessionDetailFixture, metric_gaps:{}, metric_states:{}};
    const gap = applySessionEvent(detail, {type:'metric.state',kind:'state',metric_ids:['cpu_usage'],ts:'2026-05-19 12:00:20',elapsed_sec:20,state:'gap',reason:'disconnected',source_epoch:1});
    expect(gap.metric_gaps.cpu_usage[0].end_ts).toBeNull();
    const recovered = applySessionEvent(gap, {type:'metric.state',kind:'state',metric_ids:['cpu_usage'],ts:'2026-05-19 12:00:30',elapsed_sec:30,state:'collecting',source_epoch:2});
    expect(recovered.metric_gaps.cpu_usage[0].end_ts).toBe('2026-05-19 12:00:30');
    expect(recovered.metrics).toEqual(detail.metrics);
  });
});

it('keeps network directions out of primary chart tracks', () => {
 const definitions = ['rx','tx','total'].map((direction,index)=>({metric_id:`android_uid_${direction}_kibps`,group:'network',label:direction,unit:'KiB/s',source:'android.netstats.uid',scope:'app_uid',order:index,aggregation:'rate',normalization:'none',semantics_version:1}));
 const detail = {...sessionDetailFixture, definitions, metrics:{}} as typeof sessionDetailFixture;
 expect(buildChartSpecs(detail).map(spec=>spec.metricName)).toEqual(['android_uid_total_kibps']);
});

it('does not invent charts when the capture definition list is empty',()=>{
 expect(buildChartSpecs({...sessionDetailFixture,definitions:[]})).toEqual([]);
});

it('keeps missing tooltip values distinct from a measured zero',async()=>{
 const {buildMetricChartOption}=await import('./chart');
 const spec=buildChartSpecs(sessionDetailFixture)[0];
 const option=buildMetricChartOption(sessionDetailFixture,spec);
 const formatter=(option.tooltip as {formatter:(value:unknown)=>string}).formatter;
 expect(formatter([{value:[10,null]}])).toContain('—');
});

it('breaks lines across adjacent source epochs without a state event',async()=>{
 const {buildGapAwareLineData}=await import('./chart');
 const points=[{ts:'2026-05-19 12:00:01',elapsed_sec:1,window_sec:1,value:10,source_epoch:1},{ts:'2026-05-19 12:00:02',elapsed_sec:2,window_sec:1,value:20,source_epoch:2}];
 expect(buildGapAwareLineData(points,[],sessionDetailFixture)).toEqual([[1,10],[2,null],[2,20]]);
});
