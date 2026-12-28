'use client';
import {useState} from 'react';
import {api,toUrl,apiAll} from '@/lib/api';
import {useLive} from '@/hooks/use-live';
import {useWorkspace} from '@/components/auth-context';
import {Button,Field,Panel,StatCard,ErrorNotice,Notice} from '@/components/ui';
import {todayDhaka,duration} from '@/lib/format.mjs';

const GROUPS=[['by_day','By date','queue_date'],['by_branch','By branch','branch__name'],['by_service','By service','service__name'],['by_counter','By counter','counter__label'],['by_staff','By staff','journey_stage__assigned_staff__user__first_name'],['by_hour','By hour','hour'],['by_status','By status','status']];
export default function AnalyticsLive({onBack}){
 const {business,canAccessBranch,branchAccessKey}=useWorkspace();
 const [end,setEnd]=useState(todayDhaka()),[start,setStart]=useState(()=>{const d=new Date(`${todayDhaka()}T12:00:00Z`);d.setUTCDate(d.getUTCDate()-6);return d.toISOString().slice(0,10);});
 const [branch,setBranch]=useState(''),[service,setService]=useState(''),[counter,setCounter]=useState(''),[staff,setStaff]=useState(''),[status,setStatus]=useState(''),[hour,setHour]=useState(''),[page,setPage]=useState(1);
 const params={business:business?.id,start,end,branch,service,counter,staff,status,hour};
 const {data,error,loading,refresh}=useLive(async()=>({summary:await api('/reports/advanced/',{params}),records:await api('/reports/records/',{params:{...params,page}})}),[business?.id,branchAccessKey,start,end,branch,service,counter,staff,status,hour,page]);
 const {data:branches}=useLive(async()=>(await apiAll('/branches/',{business:business?.id})).filter(b=>canAccessBranch(b.id)),[business?.id,branchAccessKey]);
 const summary=data?.summary,records=data?.records;
 const [group,setGroup]=useState('by_service');
 const groupInfo=GROUPS.find(g=>g[0]===group);
 const change=setter=>e=>{setter(e.target.value);setPage(1);};
 return <>
 <Panel title="Historical analytics" subtitle="Live data · Asia/Dhaka · Customer visits and individual service stages are counted separately." action={<Button size="sm" variant="outline" onClick={onBack}>Back to overview</Button>}>
 <div className="filter-row"><Field label="From"><input type="date" max={end} value={start} onChange={change(setStart)}/></Field><Field label="To"><input type="date" min={start} max={todayDhaka()} value={end} onChange={change(setEnd)}/></Field><Field label="Branch"><select value={branch} onChange={e=>{setBranch(e.target.value);setService('');setCounter('');setStaff('');setPage(1);}}><option value="">All authorized branches</option>{branches?.map(b=><option key={b.id} value={b.id}>{b.name}</option>)}</select></Field>
 {[[service,setService,'Service ID'],[counter,setCounter,'Counter ID'],[staff,setStaff,'Staff ID']].map(([v,set,label])=><Field key={label} label={label}><input type="number" min="1" value={v} onChange={change(set)} placeholder="All"/></Field>)}
 <Field label="Status"><select value={status} onChange={change(setStatus)}><option value="">All</option>{["WAITING","CALLED","SERVING","HOLD","COMPLETED","CANCELLED","NO_SHOW","EXPIRED","TERMINATED"].map(s=><option key={s}>{s}</option>)}</select></Field><Field label="Arrival hour (Dhaka)"><select value={hour} onChange={change(setHour)}><option value="">All</option>{Array.from({length:24},(_,i)=><option value={i} key={i}>{String(i).padStart(2,"0")}:00</option>)}</select></Field>
 <Button size="sm" variant="outline" onClick={refresh}>Refresh</Button></div>
 <div className="filter-row"><a className="btn btn-outline btn-sm" href={toUrl('/reports/export/',{...params,file:'csv'})}>Export CSV</a><a className="btn btn-outline btn-sm" href={toUrl('/reports/export/',{...params,file:'xlsx'})}>Export Excel</a></div>
 <ErrorNotice error={error} onRetry={refresh}/></Panel>
 {loading&&<p>Loading live report…</p>}
 {summary&&<><div className="grid-4 compact-stats-grid">
 <StatCard label="Customer visits" value={summary.customer_visits}/><StatCard label="Service stages" value={summary.service_stages}/><StatCard label="Average wait" value={duration(summary.average_wait_seconds)}/><StatCard label="Average service" value={duration(summary.average_service_seconds)}/>
 <StatCard label="Verified satisfaction" value={summary.satisfaction.average??'—'}/><StatCard label="Verified reviews" value={summary.satisfaction.count}/><StatCard label="Utilization" value={summary.utilization==null?'—':`${summary.utilization}%`}/><StatCard label="Peak hour" value={summary.peak_hour?`${summary.peak_hour.hour}:00`:'—'}/>
 </div>
 <Panel title="Breakdown" action={<select aria-label="Breakdown" value={group} onChange={e=>setGroup(e.target.value)}>{GROUPS.map(g=><option key={g[0]} value={g[0]}>{g[1]}</option>)}</select>}>
 <div className="table-wrap"><table><thead><tr><th>{groupInfo[1]}</th><th>Stages</th></tr></thead><tbody>{summary[group]?.map((r,i)=><tr key={i}><td>{r[groupInfo[2]]??'Unknown'}</td><td>{r.count}</td></tr>)}</tbody></table></div>
 <Notice>{summary.utilization_reason} {summary.utilization_coverage?.eligible_completed_shifts!=null&&`Coverage: ${summary.utilization_coverage.covered_completed_shifts}/${summary.utilization_coverage.eligible_completed_shifts} completed shifts.`}</Notice>{summary.observations?.map(o=><p key={o.kind}>{o.message} · {o.kind==="OBSERVED_PEAK"?`${o.hour}:00 · ${o.count} stages`:`${o.count}/${o.sample_size} stages`}</p>)}</Panel></>}
 {records&&<Panel title="Historical records" subtitle={`${records.count} matching service stages`}>
 <div className="table-wrap"><table><thead><tr>{records.columns.map(c=><th key={c}>{c}</th>)}</tr></thead><tbody>{records.results.map((r,i)=><tr key={i}>{r.map((v,j)=><td key={j}>{v||'—'}</td>)}</tr>)}</tbody></table></div>
 <div className="filter-row"><Button size="sm" variant="outline" disabled={page<=1} onClick={()=>setPage(p=>p-1)}>Previous</Button><span>Page {page}</span><Button size="sm" variant="outline" disabled={page*50>=records.count} onClick={()=>setPage(p=>p+1)}>Next</Button></div>
 </Panel>}
 </>;
}
