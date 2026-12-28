'use client';

import { useState } from 'react';
import Link from 'next/link';
import { CheckCircle2, Circle, HelpCircle } from 'lucide-react';
import { useWorkspace } from '@/components/auth-context';
import { Button, ErrorNotice, Panel } from '@/components/ui';
import { useLive } from '@/hooks/use-live';
import { api } from '@/lib/api';
import { readCompleteConfiguration } from '@/lib/complete-configuration.mjs';
import { getAuthorizedBranches } from '@/lib/branch-access';
import { assignedToBranch } from './branch-resources';
import { granularConfigurationChecks } from '@/lib/branch-policy.mjs';
import styles from './branch-policy.module.css';

export default function BranchReadiness() {
  const {
    business,
    access,
    branchAccessKey,
    can,
    canAccessBranch,
    role
  } = useWorkspace();
  const allowed = role === 'OWNER' && Boolean(business?.id) && can('branches', 'view');
  const {
    data,
    loading,
    error,
    refresh
  } = useLive(() => allowed ? getAuthorizedBranches({
    businessId: business.id,
    access
  }) : Promise.resolve([]), [business?.id, branchAccessKey, allowed]);
  const branches = (allowed && !loading && !error ? data || [] : []).filter(row => canAccessBranch(row.id));
  const [selectedId, setSelectedId] = useState('');
  const branch = branches.find(row => String(row.id) === selectedId) || (!selectedId ? branches[0] : null);
  if (!allowed) return null;
  return <>
    <Panel
      title="Branch setup checklist"
      action={<div className="button-row">
        {!loading && branches.length > 0 && <select
          className="filter-select"
          aria-label="Branch"
          value={branch ? String(branch.id) : ''}
          onChange={event => setSelectedId(event.target.value)}
        >
          <option value="" disabled>Select branch</option>
          {branches.map(row => <option key={row.id} value={String(row.id)}>
            {row.name}
          </option>)}
        </select>}
        <Button size="sm" variant="outline" onClick={refresh}>Refresh branches</Button>
      </div>}
    >
      <ErrorNotice error={error} onRetry={refresh} />
      {loading && <p role="status">Loading authorized branches…</p>}
      {!loading && !error && !branches.length && <p className={styles.note}>No authorized branches loaded. Use the existing setup wizard to create your first branch.</p>}
    </Panel>
    {branch && <Checklist
      key={JSON.stringify([business.id, branchAccessKey, branch.id, can('services', 'view'), can('counters', 'view'), can('team', 'view')])}
      branch={branch}
    />}
  </>;
}
function Checklist({
  branch
}) {
  const {
    business,
    can,
    canAccessBranch
  } = useWorkspace();
  const allowed = can('branches', 'view') && canAccessBranch(branch.id);
  const servicesAllowed = allowed && can('services', 'view');
  const countersAllowed = allowed && can('counters', 'view');
  const teamAllowed = allowed && can('team', 'view');
  const mappingsAllowed = servicesAllowed && countersAllowed;
  const {
    data,
    loading,
    error,
    refresh
  } = useLive(async () => {
    const params = {
      business: business.id
    };
    const reads = {
      services: servicesAllowed ? readCompleteConfiguration(api, '/services/', params) : null,
      offerings: servicesAllowed ? readCompleteConfiguration(api, '/branch-services/', params) : null,
      counters: countersAllowed ? readCompleteConfiguration(api, '/counters/', params) : null,
      mappings: mappingsAllowed ? readCompleteConfiguration(api, '/counter-services/', params) : null,
      members: teamAllowed ? readCompleteConfiguration(api, '/memberships/', params) : null
    };
    const results = await Promise.allSettled(Object.values(reads));
    return Object.fromEntries(Object.keys(reads).map((key, index) => [key, results[index].status === 'fulfilled' ? results[index].value : null]));
  }, [business.id, branch.id, allowed, servicesAllowed, countersAllowed, teamAllowed, mappingsAllowed]);
  if (!allowed) return null;
  const scopedMembers = teamAllowed && Array.isArray(data?.members) ? data.members.filter(row => assignedToBranch(row, branch.id)) : null;
  const checks = granularConfigurationChecks({
    branch,
    ...(loading || error ? {} : {
      services: servicesAllowed ? data?.services : null,
      offerings: servicesAllowed ? data?.offerings : null,
      counters: countersAllowed ? data?.counters : null,
      mappings: mappingsAllowed ? data?.mappings : null,
      members: scopedMembers
    })
  });
  const completed = checks.filter(check => check.value === true).length;
  const next = checks.find(check => check.value !== true);
  const permitted = section => !section || can(['settings', 'overview'].includes(section) ? 'branches' : section, 'view');
  const href = section => section === 'plan' ? '/app/plan' : `/app/branches/${encodeURIComponent(branch.id)}?section=${section}`;
  return <div className={styles.grid}>
    <Panel
      title={`${completed} of ${checks.length} configuration checks`}
      action={<Button size="sm" variant="outline" onClick={refresh}>Refresh checks</Button>}
    >
      <ErrorNotice error={error} onRetry={refresh} />
      {loading && <p role="status">Checking saved records…</p>}
      <div className={styles.checklist}>
        {checks.map(check => <div key={check.label} className={styles.row}>
          <div className="button-row">
            {check.value === true ? <CheckCircle2 size={17} color="var(--teal)" /> : check.value === null ? <HelpCircle size={17} /> : <Circle size={17} />}
            <div>
              <strong>
                {check.label}
              </strong>
              <small>{check.value === true ? 'Configured' : check.value === false ? 'Needs attention' : 'Not verified'} · {check.detail}</small>
            </div>
          </div>
          {check.section && permitted(check.section) && <Link className="btn btn-outline btn-sm" href={href(check.section)}>Review</Link>}
        </div>)}
      </div>
    </Panel>
    <Panel title={next?.label || 'Review configuration'}>
      <p className={styles.note}>Continue configuring the branch using saved records, then review the server readiness checks before launch.</p>
      <p>
        {next?.detail}
      </p>
      {next?.section && permitted(next.section) && <Link className="btn btn-primary btn-sm" href={href(next.section)}>Continue in branch workspace</Link>}
      <LiveLaunch branch={branch} onApplied={refresh} />
    </Panel>
  </div>;
}

function LiveLaunch({branch,onApplied}) {
  const {business,role}=useWorkspace();
  const [busy,setBusy]=useState(false),[problem,setProblem]=useState(null);
  const url=`/branches/${branch.id}/lifecycle/`;
  const {data,error,refresh}=useLive(()=>api(url,{params:{business:business.id}}),[business.id,branch.id]);
  async function launch(){
    if(!data?.readiness?.ready||busy)return;
    if(!window.confirm(`Open ${branch.name} for customer admissions?`))return;
    setBusy(true);setProblem(null);
    try{
      await api(url,{method:'PATCH',params:{business:business.id},data:{revision:data.revision,state:'OPEN'}});
      await refresh();await onApplied?.();
    }catch(e){setProblem(e);}finally{setBusy(false);}
  }
  const names={active_branch:'Branch is active',active_offerings:'Active service offerings',active_counters:'Active counters',all_offerings_mapped:'All offerings assigned to counters'};
  return <div>
    <h3>Launch readiness</h3>
    <ErrorNotice error={error||problem} onRetry={refresh}/>
    {data&&<>
      <p>Branch status: {data.state}</p>
      {Object.entries(data.readiness.checks).map(([key,ok])=><p key={key}>{ok?'✓':'•'} {names[key]||key}: {ok?'Ready':'Needs attention'}</p>)}
      {data.state==='OPEN'?<Link className="btn btn-outline btn-sm" href={`/app/queue?branch=${branch.id}`}>Open live queue</Link>:data.state!=='ARCHIVED'&&role==='OWNER'&&<Button size="sm" loading={busy} disabled={!data.readiness.ready||busy} onClick={launch}>Launch branch</Button>}
      <Button size="sm" variant="outline" disabled={busy} onClick={refresh}>Recheck readiness</Button>
    </>}
  </div>;
}
