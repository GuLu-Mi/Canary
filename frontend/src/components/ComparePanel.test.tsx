import {cleanup,render,screen} from '@testing-library/react';
import {afterEach,expect,it} from 'vitest';
import { androidScreenDefinition, androidDefinitions, iosDefinitions } from "../test/presentation-fixtures";
import {CompareDetail} from './ComparePanel';
afterEach(cleanup);
it.each(['cpu_usage', 'android_cpu_usage'])('shows %s differences in percentage points', (metricId) => {
 render(<CompareDetail result={{left:null,right:null,diff:{[metricId]:{comparable:true,left_avg:10,right_avg:20,avg_delta:10,max_delta:10}}}}/>);
 expect(screen.getAllByText('+10.00 个百分点')).toHaveLength(2);
});
it('shows noncomparable metrics side by side without a misleading numeric delta',()=>{
 render(<CompareDetail result={{left:null,right:null,diff:{android_pss_mib:{comparable:false,reason:'iOS footprint 与 Android PSS 口径不同',left_avg:null,right_avg:0,avg_delta:90,max_delta:90}}}}/>);
 expect(screen.getByText('口径不同，分别查看')).toBeVisible();
 expect(screen.getByText('无采样数据')).toBeVisible();
 expect(screen.queryByText('+90')).not.toBeInTheDocument();
 expect(screen.getByText('0.00MiB')).toBeVisible();
});

it('shows current platform titles and ordering without merging incompatible scopes', () => {
 const diff = Object.fromEntries([...androidDefinitions, ...iosDefinitions].map(def => [def.metric_id, {comparable:false, reason:'来源或范围不同', left_avg:12.5, right_avg:null, avg_delta:null, max_delta:null}]));
 const {container} = render(<CompareDetail result={{left:null,right:null,leftDefinitions:androidDefinitions,rightDefinitions:iosDefinitions,diff}}/>);
 expect([...container.querySelectorAll('.compare-metric h2')].map(node=>node.textContent)).toEqual([
  '内存占用（PSS · 主进程）', '内存占用（Footprint · 主进程）',
  '常驻内存（RSS · 主进程）', '常驻内存（RSS · 主进程）',
  '屏幕帧率', '屏幕帧率',
 ]);
 expect(screen.getAllByText('口径不同，分别查看')).toHaveLength(6);
 expect(screen.getAllByText('12.50MiB')).toHaveLength(2);
 expect(screen.getAllByText('12.50MB')).toHaveLength(2);
 expect(screen.queryByText('平均差异')).not.toBeInTheDocument();
});

it('retains each side scope and unit when the same metric is not comparable', () => {
 const leftDefinition = androidDefinitions[0];
 const rightDefinition = {...leftDefinition, scope:'selected_process' as const, unit:'MB'};
 render(<CompareDetail result={{left:null,right:null,leftDefinitions:[leftDefinition],rightDefinitions:[rightDefinition],diff:{android_pss_mib:{comparable:false,reason:'采集范围和单位不同',left_avg:100,right_avg:110,avg_delta:null,max_delta:null}}}}/>);
 expect(screen.getByRole('heading',{name:'内存占用（A：PSS · 主进程；B：PSS · 所选进程）'})).toBeVisible();
 expect(screen.getByText('100.00MiB')).toBeVisible();
 expect(screen.getByText('110.00MB')).toBeVisible();
});

it('keeps Android and iOS frame results separate without numeric deltas', () => {
 const definitions = [androidScreenDefinition, iosDefinitions[0]];
 const diff = Object.fromEntries(definitions.map(def => [def.metric_id, {
  comparable:false, reason:'来源或范围不同', left_avg:30, right_avg:60, avg_delta:30, max_delta:30,
 }]));
 const {container} = render(<CompareDetail result={{left:null,right:null,leftDefinitions:definitions,diff}}/>);
 expect([...container.querySelectorAll('.compare-metric h2')].map(node=>node.textContent)).toEqual(['屏幕帧率', '屏幕帧率']);
 expect(screen.getAllByText('口径不同，分别查看')).toHaveLength(2);
 expect(screen.queryByText('平均差异')).not.toBeInTheDocument();
 expect(screen.queryByText('+30.00FPS')).not.toBeInTheDocument();
});
