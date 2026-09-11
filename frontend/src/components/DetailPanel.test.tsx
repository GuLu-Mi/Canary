import {render,screen,fireEvent,cleanup} from '@testing-library/react';
import {it,expect,vi,afterEach} from 'vitest';
import {DetailPanel} from './DetailPanel';
import {sessionDetailFixture} from '../test/fixtures';
vi.mock('./MetricChartGrid',()=>({MetricChartGrid:()=>null}));
afterEach(cleanup);
it('shows saved initial target details collapsed and keeps UUID out of the footer',()=>{
 const detail={...sessionDetailFixture,session:{...sessionDetailFixture.session,started_at:'2026-09-11T04:05:06.123456+00:00',target:{pid:22,starttime:1234,process_name:'com.demo:video',uid:10001,intervals_ms:{cpu:1000},warnings:['Limited rendering coverage'],app_version:'1.2',app_name_source:'apk',device_api_level:36,build_version:'BUILD'}}};
 render(<DetailPanel detail={detail} collectionLocked={false} onBackHome={()=>{}} actionMode='start' onAction={()=>{}}/>);
 const summary=screen.getByText('初始采集目标');
 expect(summary.closest('details')).not.toHaveAttribute('open');
 expect(document.querySelector('.source-info')).not.toHaveTextContent(detail.session.device_id);
 fireEvent.click(summary);
 expect(screen.getByText('com.demo:video')).toBeVisible();
 expect(screen.getByText('Limited rendering coverage')).toBeVisible();
 expect(screen.queryByText('2026-09-11T04:05:06.123456+00:00')).not.toBeInTheDocument();
});

it('shows a waiting app instead of PID zero before a process is running', () => {
 const detail = {...sessionDetailFixture, session:{...sessionDetailFixture.session, target:{pid:0,starttime:0,process_name:'com.example.app'}}};
 render(<DetailPanel detail={detail} collectionLocked={false} onBackHome={()=>{}} actionMode='start' onAction={()=>{}}/>);
 fireEvent.click(screen.getByText('初始采集目标'));
 expect(screen.getByText('PID').nextElementSibling).toHaveTextContent('等待应用');
 expect(screen.getByText('进程启动标识').nextElementSibling).toHaveTextContent('—');
});
