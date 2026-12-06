// Pure, API-independent guidance. The backend remains authoritative for every action.
// Use only the data already returned to the current screen; no extra requests.
export function canManageGlobalServices(role, branchScope=null) {
  return role === 'OWNER' || (role === 'MANAGER' && branchScope == null);
}

export function getCounterGuidance({role, branchScope=null, branches=[], services=[], offerings=[], counters=[], mappings=[]}) {
  const canConfigure = role === 'OWNER' || role === 'MANAGER';
  const activeServices = services.filter(item => item.is_active !== false);
  const activeOfferings = offerings.filter(item => item.is_active !== false && activeServices.some(service => String(service.id) === String(item.service)));
  const activeCounters = counters.filter(item => item.is_active !== false);
  const mappedCounters = activeCounters.filter(counter => mappings.some(mapping =>
    String(mapping.counter) === String(counter.id) && mapping.is_active !== false &&
    activeOfferings.some(offering => String(offering.id) === String(mapping.branch_service))
  ));
  // Configurers are ready only when a mapped, eligible counter is open.
  // Staff cannot read service mappings, so use their authorized open counters.
  const openCounters = (canConfigure ? mappedCounters : activeCounters).filter(counter => counter.is_open);
  const steps = canConfigure ? [
    {label:'Branch',done:branches.length>0},
    {label:'Service',done:activeServices.length>0},
    {label:'Branch offering',done:activeOfferings.length>0},
    {label:'Counter',done:activeCounters.length>0},
    {label:'Service mapping',done:mappedCounters.length>0},
    {label:'Open counter',done:openCounters.length>0}
  ] : [];
  const result = (key,title,description,actionLabel=null,href=null) => ({
    key,title,description,actionLabel,href,steps,
    targetCounterId: key === 'open'
      ? (canConfigure ? mappedCounters : activeCounters).find(counter => !counter.is_open)?.id ?? null
      : null
  });

  if (!branches.length) return canConfigure
    ? role==='OWNER' ? result('branch','Create your first branch','Your business needs a branch before you can set up a service counter.','Create branch','/app/branches')
                     : result('branch-access','No branches available','Ask your business owner to create a branch or assign access.')
    : result('branch-access','No branch access','Ask your business owner to give you access to a branch.');

  if (!canConfigure) {
    if (!activeCounters.length) return result('staff-wait','No counters assigned yet','Your owner or manager needs to configure an active counter for this branch.');
    if (!openCounters.length) return result('open','Your counters are closed','Open an available counter to begin serving customers.','Open counter');
    return result('ready','Your counters are open','You can start serving from the live queue.','Open live queue','/app/queue');
  }

  if (!activeServices.length) return canManageGlobalServices(role, branchScope)
    ? result('service','First, add a service','Customers need a service to join, such as Consultation or Billing.','Create service','/app/services')
    : result('service-access','An active service is needed first','Ask the business owner or a business-wide manager to create or activate a service.');
  if (!activeOfferings.length) return result('offering','Offer a service at this branch','Connect an active service to the branch so customers can join it.','Configure branch offering','/app/services');
  if (!counters.length) return result('counter','Create your first counter','Now add a counter where staff can call customers.','Create counter');
  if (!activeCounters.length) return result('activate','Activate a counter','All counters are inactive. Activate one before opening it.','Activate counter');
  if (!mappedCounters.length) return result('mapping','Connect a counter to a service','Counters need a service mapping before they can call customers.','Configure eligibility');
  if (!openCounters.length) return result('open','Ready to start serving','Your counter is configured. Open it to begin calling tickets.','Open counter');
  return result('ready','Your queue is ready','At least one configured counter is open.','Open live queue','/app/queue');
}

export function getServiceGuidance({tab, role='OWNER', branchScope=null, branches=[], services=[], offerings=[], counters=[], mappings=[], search=''}) {
  const result=(title,description,action,actionLabel)=>({title,description,action,actionLabel});
  if(search.trim())return result('No matching results','Try a different search or clear the current filter.','clear','Clear search');
  const canManageServices = canManageGlobalServices(role, branchScope);
  const serviceAccess = () => result('An active service is needed first','Ask the business owner or a business-wide manager to create or activate a service.',null,null);
  if(tab==='services')return canManageServices
    ? result('No services yet','Create a service that customers can select when joining your queue.','service','Create service')
    : serviceAccess();
  if(tab==='offerings') {
    if(!branches.length)return role==='OWNER'
      ? result('A branch is needed first','Create a branch before making services available to customers.','branch','Create branch')
      : result('A branch is needed first','Ask the owner to create a branch or give you branch access.',null,null);
    if(!services.some(s=>s.is_active!==false))return canManageServices
      ? result('Create a service first','An active service is required before it can be offered at a branch.','service','Create service')
      : serviceAccess();
    return result('No branch offerings','Choose which service customers can join at this branch.','offering','Add branch offering');
  }
  if(!counters.length)return result('A counter is needed first','Create a counter before setting up its eligible services.','counter','Create counter');
  if(!offerings.some(o=>o.is_active!==false))return !canManageServices && !services.some(s=>s.is_active!==false)
    ? serviceAccess()
    : result('Create a branch offering first','Offer an active service at a branch before linking it to counters.','offering','Add branch offering');
  return result('No service mappings yet','Connect a counter to the services it can serve.','mapping','Link service to counter');
}
