// Browser-only preview adapter. NEVER use in production. It stores fabricated queue data
// in localStorage to make the frontend testable while Django is developed separately.
import { ApiError } from './api-error';
import { todayDhaka, slugify, ACTIVE_STATUSES } from './format.mjs';
import { defaultPermissions, normalizePermissions, permissionAllowed } from './permissions.mjs';
const DB_KEY='queuebee_demo_db_v3', USER_KEY='queuebee_demo_user_v3', SESSION_KEY='queuebee_demo_anonymous_session_v3';
const ACTIVE_BUSINESS_KEY =
  'queuebee_demo_active_business_v9';

function activeBusinessId() {
  const raw = localStorage.getItem(ACTIVE_BUSINESS_KEY);
  const id = Number(raw);
  return Number.isSafeInteger(id) && id > 0 ? id : null;
}

function setActiveBusiness(id) {
  localStorage.setItem(ACTIVE_BUSINESS_KEY, String(id));
}

const uuid=()=>crypto.randomUUID();
const iso=(shift=0)=>new Date(Date.now()+shift*60000).toISOString();
const fail=(code,detail,status=409,fields={})=>{throw new ApiError(code,detail,status,fields);};
const pageable=(items,params={})=>{const p=Math.max(1,Number(params.page)||1),size=Math.max(1,Math.min(100,Number(params.page_size)||20)),start=(p-1)*size;return {count:items.length,next:start+size<items.length?`?page=${p+1}`:null,previous:p>1?`?page=${p-1}`:null,results:items.slice(start,start+size)};};
const bool=(v)=>v===true||v==='true';
function initial() {
  const date=todayDhaka();
  const businesses=[{id:1,name:'Brightside Health',slug:'brightside-health',business_code:'QB-BRIGHT1',status:'ACTIVE',role:'OWNER'},{id:2,name:'Little Oak Studio',slug:'little-oak-studio',business_code:'QB-LITTLE2',status:'ACTIVE',role:'OWNER'}];
  const branches=[{id:1,business:1,name:'Dhanmondi Branch',slug:'dhanmondi',address:'Dhanmondi 27, Dhaka',is_active:true},{id:2,business:1,name:'Gulshan Branch',slug:'gulshan',address:'Road 11, Gulshan 2, Dhaka',is_active:true},{id:3,business:2,name:'Banani Studio',slug:'banani',address:'Road 5, Banani, Dhaka',is_active:true}];
  const services=[{id:1,business:1,name:'General Consultation',slug:'general-consultation',description:'Doctor consultation and checkup',is_active:true},{id:2,business:1,name:'Lab Testing',slug:'lab-testing',description:'Sample collection and diagnostics',is_active:true},{id:3,business:1,name:'Patient Registration',slug:'registration',description:'New patient onboarding',is_active:true},{id:4,business:2,name:'Haircut',slug:'haircut',description:'Styling appointment check-in',is_active:true}];
  const branchServices=[{id:1,branch:1,service:1,token_prefix:'A',is_active:true},{id:2,branch:1,service:2,token_prefix:'B',is_active:true},{id:3,branch:1,service:3,token_prefix:'C',is_active:true},{id:4,branch:2,service:1,token_prefix:'A',is_active:true},{id:5,branch:2,service:2,token_prefix:'B',is_active:true},{id:6,branch:3,service:4,token_prefix:'H',is_active:true}];
  const counters=[{id:1,branch:1,number:1,label:'Front Desk 01',is_active:true,is_open:true},{id:2,branch:1,number:2,label:'Consultation 02',is_active:true,is_open:true},{id:3,branch:1,number:3,label:'Lab Counter 03',is_active:true,is_open:false},{id:4,branch:2,number:1,label:'Service Desk 01',is_active:true,is_open:true},{id:5,branch:3,number:1,label:'Reception 01',is_active:true,is_open:true}];
  const counterServices=[{id:1,counter:1,branch_service:1,is_active:true},{id:2,counter:1,branch_service:3,is_active:true},{id:3,counter:2,branch_service:1,is_active:true},{id:4,counter:3,branch_service:2,is_active:true},{id:5,counter:4,branch_service:4,is_active:true},{id:6,counter:4,branch_service:5,is_active:true},{id:7,counter:5,branch_service:6,is_active:true}];
  const queueDays=branchServices.map((o,i)=>({id:i+1,branch_service:o.id,local_date:date,last_number:0,status:'OPEN',opened_at:iso(-180),closed_at:null}));
  const tickets=[];
  const make=(offeringId,status,mins)=>{const q=queueDays.find(q=>q.branch_service===offeringId);q.last_number++;const offering=branchServices.find(x=>x.id===offeringId);const counter=status==='CALLED'||status==='SERVING'||status==='COMPLETED'? (offeringId===1&&q.last_number===4?2:offeringId===2?3:offeringId===4?4:1):null;const t={id:tickets.length+1,queue_day:q.id,number:q.last_number,prefix_snapshot:offering.token_prefix,tracking_token:uuid(),request_id:uuid(),browser_session_id:uuid(),status,counter,created_at:iso(mins),called_at:counter?iso(mins+6):null,started_at:['SERVING','COMPLETED'].includes(status)?iso(mins+7):null,completed_at:status==='COMPLETED'?iso(mins+15):null,closed_at:null};tickets.push(t);};
  for(let i=0;i<12;i++)make(1,i<3?'COMPLETED':i===3?'SERVING':i===4?'CALLED':'WAITING',-95+i*6);
  for(let i=0;i<6;i++)make(2,i<2?'COMPLETED':'WAITING',-70+i*7);
  for(let i=0;i<4;i++)make(3,i<1?'COMPLETED':'WAITING',-50+i*6);
  for(let i=0;i<3;i++)make(4,'WAITING',-30+i*5);
  return {businesses,branches,services,branchServices,counters,counterServices,queueDays,tickets,events:[],roles:seedRoles(businesses),memberships:[{id:1,business:1,user:1,email:'owner@queuebee.demo',role:'OWNER',branch:null,is_active:true},{id:2,business:1,user:2,email:'manager@queuebee.demo',role:'MANAGER',branch:null,is_active:true},{id:3,business:1,user:3,email:'staff@queuebee.demo',role:'STAFF',branch:1,is_active:true},{id:4,business:2,user:1,email:'owner@queuebee.demo',role:'OWNER',branch:null,is_active:true}],subscriptions:[{id:1,business:1,plan:'BUSINESS',status:'ACTIVE',starts_at:iso(-10000),ends_at:iso(43200)},{id:2,business:2,plan:'STARTER',status:'ACTIVE',starts_at:iso(-10000),ends_at:iso(43200)}],users:[{id:1,email:'owner@queuebee.demo',password:'password123'},{id:2,email:'manager@queuebee.demo',password:'password123'},{id:3,email:'staff@queuebee.demo',password:'password123'}]};
}
function seedRoles(businesses) {
  return businesses.flatMap((business) => ['MANAGER', 'STAFF'].map((code) => ({
    id: (business.id - 1) * 2 + (code === 'MANAGER' ? 1 : 2),
    business: business.id,
    code,
    name: code === 'MANAGER' ? 'Manager' : 'Staff',
    is_system: true,
    permissions: defaultPermissions(code),
  })));
}
function load() {
  let val;
  try { val = JSON.parse(localStorage.getItem(DB_KEY)); } catch {}
  if (!val) val = initial();
  if (!val.roles) val.roles = seedRoles(val.businesses);
  for (const business of val.businesses) {
    for (const code of ['MANAGER', 'STAFF']) {
      if (!val.roles.some((r) => r.business === business.id && r.code === code)) {
        val.roles.push({
          id: Math.max(0, ...val.roles.map((r) => r.id)) + 1,
          business: business.id,
          code,
          name: code === 'MANAGER' ? 'Manager' : 'Staff',
          is_system: true,
          permissions: defaultPermissions(code),
        });
      }
    }
  }
  for (const member of val.memberships) {
    if (member.role !== 'OWNER' && !member.role_id) {
      member.role_id = val.roles.find((r) => r.business === member.business && r.code === member.role)?.id;
    }
  }
  save(val);
  return val;
}
function save(db){localStorage.setItem(DB_KEY,JSON.stringify(db));}
function currentUser(db){const email=localStorage.getItem(USER_KEY);return db.users.find(u=>u.email===email)||null;}
function me(db){const u=currentUser(db);if(!u)fail('NOT_AUTHENTICATED','Please sign in to continue.',401);return u;}

function scoped(db, businessId) {
  const user = me(db);
  const current = activeBusinessId();
  const requested = Number(businessId ?? current);

  if (
    current === null ||
    !Number.isSafeInteger(requested) ||
    requested !== current
  ) {
    fail(
      'TENANT_FORBIDDEN',
      'Business context does not match the active session.',
      403
    );
  }

  const membership = db.memberships.find(
    m => m.user === user.id &&
         m.business === requested &&
         m.is_active
  );

  if (!membership) {
    fail('TENANT_FORBIDDEN', 'Business access denied.', 403);
  }

  return membership;
}

function allowedBranches(membership) {
  if (membership.role === 'OWNER') return null;

  if (membership.all_branches === true) return null;

  if (Array.isArray(membership.branch_ids)) {
    return [...new Set(
      membership.branch_ids.map(Number)
        .filter(id => Number.isSafeInteger(id) && id > 0)
    )];
  }

  return membership.branch == null
    ? []
    : [Number(membership.branch)];
}

function branchScoped(db, membership, branchId) {
  const id = Number(branchId);

  const branch = db.branches.find(
    item => item.id === id &&
            item.business === membership.business
  );

  const scope = allowedBranches(membership);

  if (!branch || (scope !== null && !scope.includes(id))) {
    fail('BRANCH_SCOPE_DENIED', 'Branch access denied.', 403);
  }
}

function requireQueueScope(db, membership, params = {}) {
  const scope = allowedBranches(membership);

  if (scope !== null && scope.length === 0) {
    fail(
      'BRANCH_SCOPE_DENIED',
      'No branches are assigned to your account.',
      403
    );
  }

  if (params.branch != null && params.branch !== '') {
    branchScoped(db, membership, params.branch);
  }
}

function effectiveMembership(db, member) {
  const owner = member.role === 'OWNER';

  const selected = owner ? null : db.roles.find(
    role => role.id === member.role_id &&
            role.business === member.business &&
            role.code !== 'OWNER'
  );

  const permissions = owner
    ? defaultPermissions('OWNER')
    : normalizePermissions(selected?.permissions || {});

  if (!owner) {
    for (const page of ['team', 'plan', 'setup']) {
      permissions[page].edit = false;
      permissions[page].delete = false;
    }
  }

  let ids = owner || selected
    ? allowedBranches(member)
    : [];

  if (Array.isArray(ids)) {
    ids = ids.filter(id => db.branches.some(
      branch => branch.id === id &&
                branch.business === member.business
    ));
  }

  return {
    role_id: selected?.id ?? null,
    role_code: owner ? 'OWNER' : selected?.code || member.role,
    role_name: owner ? 'Owner' : selected?.name || member.role,
    permissions,
    all_branches: ids === null,
    branch_ids: ids,
  };
}

function membershipPayload(db, member) {
  const effective = effectiveMembership(db, member);
  const ids = effective.branch_ids;

  return {
    ...member,
    role_id: effective.role_id,
    role_code: effective.role_code,
    role_name: effective.role_name,
    role: member.role === 'OWNER'
      ? 'OWNER'
      : ['MANAGER', 'STAFF'].includes(effective.role_code)
        ? effective.role_code
        : 'STAFF',
    branch: ids?.length === 1 ? ids[0] : null,
    all_branches: effective.all_branches,
    branch_ids: ids,
    branches: ids === null ? [] : db.branches
      .filter(branch =>
        branch.business === member.business &&
        ids.includes(branch.id)
      )
      .map(({ id, name, slug }) => ({ id, name, slug })),
  };
}

function permissionFor(db, membership, page, action = 'view') {
  return permissionAllowed(
    effectiveMembership(db, membership).permissions,
    page,
    action
  );
}

function requirePermission(db, membership, page, action = 'view') {
  if (!permissionFor(db, membership, page, action)) {
    fail(
      'PERMISSION_DENIED',
      `You do not have ${action} access to ${page}.`,
      403
    );
  }
}
function roleChoice(db, businessId, data) {
  const role = db.roles.find((r) => r.business === Number(businessId) &&
    (data.role_id ? r.id === Number(data.role_id) : r.code === data.role));
  if (!role || role.code === 'OWNER') fail('INVALID_ROLE', 'Choose an existing non-owner role.', 400);
  return role;
}

function validateBranchAssignment(db, businessId, data) {
  if (
    'branch' in data &&
    ('all_branches' in data || 'branch_ids' in data)
  ) {
    fail('VALIDATION_ERROR', 'Conflicting branch fields.', 400);
  }

  if (
    'all_branches' in data &&
    typeof data.all_branches !== 'boolean'
  ) {
    fail('VALIDATION_ERROR', 'A Boolean is required.', 400);
  }

  if (
    'branch_ids' in data &&
    !Array.isArray(data.branch_ids)
  ) {
    fail('VALIDATION_ERROR', 'Branch IDs must be an array.', 400);
  }

  const ids = Array.isArray(data.branch_ids)
    ? data.branch_ids.map(Number)
    : data.branch == null ? [] : [Number(data.branch)];

  if (new Set(ids).size !== ids.length) {
    fail('VALIDATION_ERROR', 'Duplicate branch IDs.', 400);
  }

  if (data.all_branches === true && ids.length) {
    fail('VALIDATION_ERROR', 'Conflicting branch scope.', 400);
  }

  if (ids.some(id => !db.branches.some(
    branch => branch.id === id &&
              branch.business === Number(businessId) &&
              branch.is_active
  ))) {
    fail('VALIDATION_ERROR', 'Choose valid active branches.', 400);
  }

  // Empty assignment is valid and grants no branch access.
  return ids;
}
function requireRole(m,roles=['OWNER','MANAGER']){if(!roles.includes(m.role))fail('TENANT_FORBIDDEN','This action is not available for your role.',403);}
function checkPlan(db,businessId,resource,existingId=null){const s=db.subscriptions.find(s=>s.business===Number(businessId)&&s.status==='ACTIVE');if(!s||Date.parse(s.ends_at)<Date.now())fail('SUBSCRIPTION_INACTIVE','The subscription is no longer active.');const limits={STARTER:{branches:1,counters:2,memberships:3},BUSINESS:{branches:3,counters:10,memberships:15},ENTERPRISE:{branches:10,counters:50,memberships:100}}[s.plan];const items=resource==='branches'?db.branches.filter(x=>x.business===Number(businessId)):resource==='counters'?db.counters.filter(x=>db.branches.some(b=>b.id===x.branch&&b.business===Number(businessId))):db.memberships.filter(x=>x.business===Number(businessId));const count=items.filter(x=>x.is_active&&x.id!==existingId).length;if(count>=limits[resource])fail('PLAN_LIMIT_REACHED',`The ${s.plan} plan allows a maximum of ${limits[resource]} active ${resource}.`);}
function scopeRecords(db,table,businessId){const b=Number(businessId);switch(table){case 'businesses': return db.businesses.filter(x=>db.memberships.some(m=>m.business===x.id&&m.user===me(db).id&&m.is_active));case 'branches':case 'services':case 'memberships':return db[table].filter(x=>x.business===b);case 'branchServices':case 'counters':return db[table].filter(x=>db.branches.some(z=>z.id===x.branch&&z.business===b));case 'counterServices':return db[table].filter(x=>db.counters.some(c=>c.id===x.counter&&db.branches.some(z=>z.id===c.branch&&z.business===b)));case 'queueDays':return db.queueDays.filter(x=>db.branchServices.some(o=>o.id===x.branch_service&&db.branches.some(z=>z.id===o.branch&&z.business===b)));case 'tickets':return db.tickets.filter(x=>db.queueDays.some(q=>q.id===x.queue_day&&db.branchServices.some(o=>o.id===q.branch_service&&db.branches.some(z=>z.id===o.branch&&z.business===b))));default:return [];}}
function enrichTicket(db,t){const day=db.queueDays.find(x=>x.id===t.queue_day),offering=db.branchServices.find(x=>x.id===day?.branch_service),service=db.services.find(s=>s.id===offering?.service),branch=db.branches.find(b=>b.id===offering?.branch);return {...t,display_token:`${t.prefix_snapshot}-${String(t.number).padStart(3,'0')}`,service:service?.name,service_name:service?.name,branch:branch?.id,branch_name:branch?.name,branch_service:offering?.id,local_date:day?.local_date,counter_number:db.counters.find(c=>c.id===t.counter)?.number??null};}
function sessionId(){let id=sessionStorage.getItem(SESSION_KEY);if(!id){id=uuid();sessionStorage.setItem(SESSION_KEY,id);}return id;}
function apiPublic(db,parts,method,data){
  if(parts[1]==='tickets'){
    const t=db.tickets.find(x=>x.tracking_token===parts[2]);if(!t)fail('NOT_FOUND','Ticket not found.',404);
    if(parts[3]==='cancel'&&method==='POST'){
      if(t.browser_session_id!==sessionId())fail('TENANT_FORBIDDEN','Only the original browser session can cancel this ticket.',403);
      if(t.status!=='WAITING')fail('INVALID_TRANSITION','Only waiting tickets can be cancelled.');t.status='CANCELLED';t.closed_at=iso();save(db);return publicTicket(db,t);
    }
    return publicTicket(db,t);
  }
  const business=db.businesses.find(b=>b.slug===parts[1]);const branch=db.branches.find(b=>b.business===business?.id&&b.slug===parts[2]);
  if(!business||!branch||business.status!=='ACTIVE'||!branch.is_active)fail('SERVICE_UNAVAILABLE','This branch is currently unavailable.',404);
  const subscription=db.subscriptions.find(s=>s.business===business.id&&s.status==='ACTIVE');if(!subscription||Date.parse(subscription.ends_at)<Date.now())fail('SUBSCRIPTION_INACTIVE','This branch is not accepting new tickets.',403);
  const offerings=db.branchServices.filter(o=>o.branch===branch.id&&o.is_active&&db.services.some(s=>s.id===o.service&&s.is_active)).map(o=>({...o,name:db.services.find(s=>s.id===o.service)?.name,description:db.services.find(s=>s.id===o.service)?.description,service_name:db.services.find(s=>s.id===o.service)?.name}));
  if(parts[3]==='services')return {business:business.name,branch:branch.name,address:branch.address,services:offerings,counters_open:db.counters.some(c=>c.branch===branch.id&&c.is_active&&c.is_open)};
  if(parts[3]==='display'){
    const active=db.tickets.map(t=>enrichTicket(db,t)).filter(t=>t.branch===branch.id&&['CALLED','SERVING'].includes(t.status));
    return {branch:branch.name,now_serving:active.map(t=>({token:t.display_token,counter:db.counters.find(c=>c.id===t.counter)?.label||`Counter ${t.counter_number}`,state:t.status})),up_next:offerings.map(o=>({service:o.name,tokens:db.tickets.map(t=>enrichTicket(db,t)).filter(t=>t.branch_service===o.id&&t.status==='WAITING').sort((a,b)=>Date.parse(a.created_at)-Date.parse(b.created_at)||a.id-b.id).slice(0,5).map(t=>t.display_token)})),updated_at:iso()};
  }
  if(parts[3]==='join'&&method==='POST'){
    const o=offerings.find(o=>o.id===Number(data?.branch_service_id));if(!o)fail('SERVICE_UNAVAILABLE','This service is not available.');
    const requestId=String(data?.request_id||'');if(!/^[a-f0-9-]{36}$/i.test(requestId))fail('VALIDATION_ERROR','A UUID request_id is required.',400);
    const reused=db.tickets.find(t=>t.request_id===requestId);if(reused){const day=db.queueDays.find(q=>q.id===reused.queue_day);if(day?.branch_service!==o.id||reused.browser_session_id!==sessionId())fail('IDEMPOTENCY_CONFLICT','Request ID has already been used for a different join.');return {...publicTicket(db,reused),tracking_url:`/t/${reused.tracking_token}`,tracking_token:reused.tracking_token};}
    let day=db.queueDays.find(q=>q.branch_service===o.id&&q.local_date===todayDhaka());if(day?.status==='CLOSED')fail('QUEUE_CLOSED','This service queue is closed for today.');
    if(day){const active=db.tickets.find(t=>t.queue_day===day.id&&t.browser_session_id===sessionId()&&ACTIVE_STATUSES.includes(t.status));if(active){const e=new ApiError('ACTIVE_TICKET_EXISTS','You already have an active ticket in this queue.',409,{}, {tracking_url:`/t/${active.tracking_token}`});throw e;}}
    if(!day){day={id:Math.max(0,...db.queueDays.map(x=>x.id))+1,branch_service:o.id,local_date:todayDhaka(),last_number:0,status:'OPEN',opened_at:iso()};db.queueDays.push(day);}
    day.last_number+=1;const ticket={id:Math.max(0,...db.tickets.map(x=>x.id))+1,queue_day:day.id,number:day.last_number,prefix_snapshot:o.token_prefix,tracking_token:uuid(),request_id:requestId,browser_session_id:sessionId(),status:'WAITING',counter:null,created_at:iso(),called_at:null,started_at:null,completed_at:null,closed_at:null};db.tickets.push(ticket);save(db);return {...publicTicket(db,ticket),tracking_token:ticket.tracking_token,tracking_url:`/t/${ticket.tracking_token}`};
  }
  fail('NOT_FOUND','Endpoint not found.',404);
}
function publicTicket(db,t){const full=enrichTicket(db,t),q=db.queueDays.find(x=>x.id===t.queue_day);const ahead=t.status==='WAITING'?db.tickets.filter(x=>x.queue_day===q.id&&x.status==='WAITING'&&(Date.parse(x.created_at)<Date.parse(t.created_at)||Date.parse(x.created_at)===Date.parse(t.created_at)&&x.id<t.id)).length:['CALLED','SERVING'].includes(t.status)?0:null;return {display_token:full.display_token,service:full.service,status:t.status,number_ahead:ahead,counter_number:full.counter_number,created_at:t.created_at,can_cancel:t.status==='WAITING'&&t.browser_session_id===sessionId(),tracking_token:t.tracking_token};}
function saveTransition(db,t,action){const previous=t.status;const possible={start:{from:'CALLED',to:'SERVING'},complete:{from:'SERVING',to:'COMPLETED'},'no-show':{from:'CALLED',to:'NO_SHOW'}}[action];if(!possible||previous!==possible.from)fail('INVALID_TRANSITION',`Cannot ${action} a ${previous} ticket.`);t.status=possible.to;if(action==='start')t.started_at=iso();if(action==='complete'){t.completed_at=iso();t.closed_at=iso();}if(action==='no-show')t.closed_at=iso();db.events.push({ticket:t.id,from_status:previous,to_status:t.status,created_at:iso()});save(db);return enrichTicket(db,t);}
function modify(db,table,id,data,method,businessId){const arr=db[table];const base=scopeRecords(db,table,businessId);const existing=base.find(x=>x.id===id);if(method==='DELETE'){if(!existing)fail('NOT_FOUND','Resource not found.',404);if(table==='memberships'&&existing.role==='OWNER')fail('TENANT_FORBIDDEN','Owner membership cannot be deleted.',403);if(table==='branches'&&(db.branchServices.some(o=>o.branch===id)||db.counters.some(c=>c.branch===id)||db.memberships.some(m=>m.branch===id)))fail('RESOURCE_IN_USE','This branch has configuration/history. Deactivate it instead.');
    if(table==='services'&&db.branchServices.some(o=>o.service===id))fail('RESOURCE_IN_USE','This service has branch offerings. Deactivate it instead.');
    if(table==='branchServices'&&(db.queueDays.some(q=>q.branch_service===id)||db.counterServices.some(cs=>cs.branch_service===id)))fail('RESOURCE_IN_USE','This branch offering is used. Deactivate it instead.');
    if(table==='counters'&&db.tickets.some(t=>t.counter===id))fail('RESOURCE_IN_USE','This counter has ticket history. Deactivate it instead.');
    if(table==='counters')db.counterServices=db.counterServices.filter(cs=>cs.counter!==id);
    if(table==='memberships'){
      existing.is_active=false;
      save(db);
      return null;
    }
    arr.splice(arr.indexOf(existing),1);save(db);return null;}
  if(method==='PATCH'||method==='PUT'){
    if(!existing)fail('NOT_FOUND','Resource not found.',404);
    if(table==='memberships'){
      if(existing.role==='OWNER')fail('TENANT_FORBIDDEN','Owner membership is protected.',403);
      if (data.role || data.role_id) {
        const selected = roleChoice(db, businessId, data);
        data.role = selected.code;
        data.role_id = selected.id;
      }
      if ('branch_ids' in data || 'all_branches' in data || 'branch' in data) {
        const ids = validateBranchAssignment(db, businessId, data);
        data.branch_ids = ids;
        data.all_branches = data.all_branches === true;
        data.branch = !data.all_branches && ids.length === 1 ? ids[0] : null;
      }
    }
    if(data.is_active===true&&!existing.is_active&&['branches','counters','memberships'].includes(table))checkPlan(db,businessId,table,existing.id);
    if(table==='counters'&&data.is_open===true&&!existing.is_open&&!db.counterServices.some(c=>c.counter===existing.id&&c.is_active))fail('SERVICE_UNAVAILABLE','Map at least one service before opening the counter.');
    if(table==='counters'&&((data.is_open===false&&existing.is_open)||(data.is_active===false&&existing.is_active))&&db.tickets.some(t=>t.counter===existing.id&&['CALLED','SERVING'].includes(t.status)))fail('COUNTER_BUSY','Complete or mark the active ticket no-show before closing this counter.');
    Object.assign(existing,data);save(db);return existing;
  }
  if(method==='POST'){
    if(['branches','counters','memberships'].includes(table)&&data.is_active!==false)checkPlan(db,businessId,table);
    const row={...data,id:Math.max(0,...arr.map(x=>x.id))+1,is_active:data.is_active??true};
    if(['branches','services'].includes(table)){row.business=Number(businessId);row.slug=row.slug||slugify(row.name);if(arr.some(x=>x.business===row.business&&x.slug===row.slug))fail('DUPLICATE_SLUG','A resource with this slug already exists.');}
    if(table==='counters') {row.branch=Number(row.branch);row.number=Number(row.number);row.is_open=false;if(arr.some(x=>x.branch===row.branch&&x.number===row.number))fail('DUPLICATE_COUNTER','Counter number already exists in this branch.');}
    if(table==='branchServices'){row.branch=Number(row.branch);row.service=Number(row.service);row.token_prefix=String(row.token_prefix||'').toUpperCase();if(arr.some(x=>x.branch===row.branch&&(x.service===row.service||(x.is_active&&x.token_prefix===row.token_prefix))))fail('INVALID_MAPPING','This service or prefix is already configured for the branch.');}
    if(table==='counterServices'){row.counter=Number(row.counter);row.branch_service=Number(row.branch_service);if(arr.some(x=>x.counter===row.counter&&x.branch_service===row.branch_service))fail('INVALID_MAPPING','This mapping already exists.');const c=db.counters.find(c=>c.id===row.counter),o=db.branchServices.find(o=>o.id===row.branch_service);if(!c||!o||c.branch!==o.branch)fail('INVALID_MAPPING','Counter and service must belong to the same branch.');}
    if(table==='memberships') {
      // Owner provisions a NEW account and a membership together.
      // An existing email must never be taken over by another owner.
      const email=String(data.email||'').toLowerCase().trim();
      const temp=String(data.temporary_password||'');
      if(!email.includes('@')||temp.length<8)fail('VALIDATION_ERROR','Valid email and temporary password (8+ characters) are required.',400);
      const selectedRole = roleChoice(db, businessId, data);
      if(db.users.some(u=>u.email===email))fail('EMAIL_EXISTS','This email is already in use. Use a different email or contact your administrator.',409);
      const ids = validateBranchAssignment(db, businessId, data);
      const allBranches = data.all_branches === true;
      const branch = !allBranches && ids.length === 1 ? ids[0] : null;
      const user={id:Math.max(0,...db.users.map(u=>u.id))+1,email,password:temp,must_change_password:true};
      db.users.push(user);
      row.email=email;row.user=user.id;row.business=Number(businessId);row.role=selectedRole.code;row.role_id=selectedRole.id;row.branch=branch;row.branch_ids=ids;row.all_branches=allBranches;
      delete row.temporary_password;
    }
    arr.push(row);save(db);return row;
  }
}
// The demo adapter models business-scoped subscriptions; in Django these
// operations MUST be atomic and enforced in server-side service functions.
function makeBusiness(db,user,{name,slug,plan_code}) {
  const businessName=String(name||'').trim(),businessSlug=String(slug||slugify(businessName)),code=String(plan_code||'').toUpperCase();
  if(!businessName||!/^[a-z0-9-]{1,80}$/.test(businessSlug))fail('VALIDATION_ERROR','Valid business name and slug are required.',400);
  if(!['STARTER','BUSINESS','ENTERPRISE'].includes(code))fail('PLAN_REQUIRED','Select a valid subscription plan.',400);
  if(db.businesses.some(b=>b.slug===businessSlug))fail('DUPLICATE_SLUG','That business slug is already used.',409);
  const id=Math.max(0,...db.businesses.map(b=>b.id))+1;
  // The backend must generate and guarantee uniqueness of this code, not accept it from the browser.
  let businessCode;
  do{businessCode=`QB-${uuid().replace(/-/g,'').slice(0,8).toUpperCase()}`;}
  while(db.businesses.some(b=>b.business_code===businessCode));
  const business={id,name:businessName,slug:businessSlug,business_code:businessCode,status:'ACTIVE',role:'OWNER'};
  const subscription={id:Math.max(0,...db.subscriptions.map(s=>s.id))+1,business:id,plan:code,status:'ACTIVE',starts_at:iso(),ends_at:iso(43200)};
  const membership={id:Math.max(0,...db.memberships.map(m=>m.id))+1,business:id,user:user.id,email:user.email,role:'OWNER',branch:null,is_active:true};
  db.businesses.push(business);db.subscriptions.push(subscription);db.memberships.push(membership);
  db.roles.push(...['MANAGER', 'STAFF'].map((code) => ({
    id: Math.max(0, ...db.roles.map((r) => r.id)) + (code === 'MANAGER' ? 1 : 2),
    business: id,
    name: code === 'MANAGER' ? 'Manager' : 'Staff',
    code,
    is_system: true,
    permissions: defaultPermissions(code),
  })));
  return {business,subscription};
}
function subscriptionDetail(db,businessId){
  const s=db.subscriptions.find(x=>x.business===Number(businessId));
  if(!s)fail('SUBSCRIPTION_INACTIVE','No subscription has been found.',404);
  const limits={STARTER:{max_branches:1,max_counters:2,max_staff:3},BUSINESS:{max_branches:3,max_counters:10,max_staff:15},ENTERPRISE:{max_branches:10,max_counters:50,max_staff:100}}[s.plan];
  return {...s,plan_code:s.plan,plan:{code:s.plan,name:s.plan,...limits},...limits};
}
function changeSubscription(db,businessId,planCode){
  const code=String(planCode||'').toUpperCase();
  if(!['STARTER','BUSINESS','ENTERPRISE'].includes(code))fail('VALIDATION_ERROR','Choose a valid plan.',400);
  const subscription=db.subscriptions.find(x=>x.business===Number(businessId));
  if(!subscription||subscription.status!=='ACTIVE'||Date.parse(subscription.ends_at)<=Date.now())fail('SUBSCRIPTION_INACTIVE','This subscription cannot be changed while inactive.',409);
  const limits={STARTER:[1,2,3],BUSINESS:[3,10,15],ENTERPRISE:[10,50,100]}[code];
  const branchIds=db.branches.filter(x=>x.business===Number(businessId)).map(x=>x.id);
  const usage=[db.branches.filter(x=>branchIds.includes(x.id)&&x.is_active).length,db.counters.filter(x=>branchIds.includes(x.branch)&&x.is_active).length,db.memberships.filter(x=>x.business===Number(businessId)&&x.is_active).length];
  if(usage.some((v,i)=>v>limits[i]))fail('PLAN_LIMIT_REACHED','Your active resources exceed the chosen plan. Deactivate excess resources before switching.',409);
  subscription.plan=code;
  subscription.plan_changed_at=iso();
  save(db);
  return subscriptionDetail(db,businessId);
}
export async function demoRequest(path,{method='GET',data={},params={}}={}) {
  // Adds a tiny latency without implying this is a real backend.
  await new Promise(resolve=>setTimeout(resolve,110));
  const db=load(),parts=path.replace(/\?.*$/,'').split('/').filter(Boolean),root=parts[0];
  if(root==='auth'){
    if(parts[1]==='csrf')return {csrfToken:'demo'};
    if(parts[1]==='login'&&method==='POST'){
      const code=String(data?.business_code||'').trim().toUpperCase();
      const u=db.users.find(x=>x.email===String(data?.email||'').trim().toLowerCase()&&x.password===data?.password);
      const business=db.businesses.find(x=>x.business_code===code);
      const member=business&&u&&db.memberships.find(m=>m.business===business.id&&m.user===u.id&&m.is_active);
      if(!u||!business||!member)fail('INVALID_CREDENTIALS','Invalid business code, email, or password.',401);
      localStorage.setItem(USER_KEY,u.email);
      setActiveBusiness(business.id);
      return {id:u.id,email:u.email,business_id:business.id,must_change_password:!!u.must_change_password};
    }
    if(parts[1]==='register-business'&&method==='POST'){
      const email=String(data?.email||'').toLowerCase().trim(),password=String(data?.password||'');
      if(!email.includes('@')||password.length<8)fail('VALIDATION_ERROR','Enter a valid email and password with at least 8 characters.',400);
      if(db.users.some(u=>u.email===email))fail('EMAIL_EXISTS','This email is already registered.',409);
      // Validate all inputs before inserting the new user. One save = one demo transaction.
      const name=String(data?.business_name||'').trim(),slug=String(data?.business_slug||slugify(name));
      const code=String(data?.plan_code||'').toUpperCase();
      if(!name||!/^[a-z0-9-]{1,80}$/.test(slug))fail('VALIDATION_ERROR','Business name and slug are required.',400);
      if(!['STARTER','BUSINESS','ENTERPRISE'].includes(code))fail('PLAN_REQUIRED','Select your business plan.',400);
      if(db.businesses.some(b=>b.slug===slug))fail('DUPLICATE_SLUG','Business URL is already in use.',409);
      const user={id:Math.max(0,...db.users.map(u=>u.id))+1,email,password};
      db.users.push(user);
      const {business,subscription}=makeBusiness(db,user,{name,slug,plan_code:code});
      save(db);localStorage.setItem(USER_KEY,email);
      setActiveBusiness(business.id);
      return {id:user.id,email,business,business_code:business.business_code,subscription:subscriptionDetail(db,business.id),plan_code:code};
    }
    if(parts[1]==='register'&&method==='POST')fail('REGISTRATION_DISABLED','Only business owners can register publicly. Team accounts are created by the owner.',403);
    if(parts[1]==='change-password'&&method==='POST'){
      const u=me(db);
      if(u.password!==data?.current_password)fail('INVALID_CREDENTIALS','Current password is incorrect.',400);
      if(String(data?.new_password||'').length<8)fail('VALIDATION_ERROR','Use a new password with at least 8 characters.',400);
      u.password=data.new_password;
      u.must_change_password=false;
      save(db);
      return {detail:'Password changed.'};
    }
    if(parts[1]==='logout'){
      localStorage.removeItem(USER_KEY);
      localStorage.removeItem(ACTIVE_BUSINESS_KEY);
      return {detail:'Logged out'};
    }

    if(parts[1]==='switch-business' && method==='POST'){
      const user = me(db);

      if (user.must_change_password) {
        fail('PASSWORD_CHANGE_REQUIRED',
          'Change your temporary password first.', 403);
      }

      const id = Number(data?.business_id);

      if (
        Object.keys(data || {}).some(key => key !== 'business_id') ||
        typeof data?.business_id === 'boolean' ||
        !Number.isSafeInteger(id) ||
        id <= 0
      ) {
        fail('VALIDATION_ERROR', 'Invalid business ID.', 400);
      }

      const member = db.memberships.find(
        m => m.user === user.id &&
             m.business === id &&
             m.is_active
      );

      if (!member) {
        fail('TENANT_FORBIDDEN', 'Business access denied.', 403);
      }

      const effective = effectiveMembership(db, member);

      setActiveBusiness(id);

      return {
        business_id: id,
        ...effective,
      };
    }
    // Profile editing is isolated from login and business membership behavior.
    if(parts[1]==='profile'&&method==='PATCH'){
      const user=me(db);
      const email=String(data?.email||'').trim().toLowerCase();
      const name=String(data?.name||'').trim();
      if(!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)||name.length>80){
        fail('VALIDATION_ERROR','Enter a valid email and a name of up to 80 characters.',400);
      }
      if(db.users.some(u=>u.id!==user.id&&u.email===email)){
        fail('EMAIL_EXISTS','That email address belongs to another account.',409);
      }
      if(data?.avatar_data_url && !/^data:image\/(jpeg|png|webp);base64,/.test(data.avatar_data_url)){
        fail('INVALID_IMAGE','Choose a JPG, PNG, or WebP photo.',400);
      }
      if(data?.avatar_data_url && data.avatar_data_url.length>3*1024*1024){
        fail('INVALID_IMAGE','Image is too large.',400);
      }
      const oldEmail=user.email;
      user.name=name;
      user.email=email;
      if(data?.remove_avatar)user.avatar_url=null;
      if(data?.avatar_data_url)user.avatar_url=data.avatar_data_url;
      for(const membership of db.memberships.filter(m=>m.user===user.id)){
        membership.email=email;
      }
      if(oldEmail!==email)localStorage.setItem(USER_KEY,email);
      save(db);
      return {id:user.id,email:user.email,name:user.name,avatar_url:user.avatar_url||null};
    }
    if(parts[1]==='me'){
      const user=me(db);
      return {id:user.id,email:user.email,name:user.name||'',avatar_url:user.avatar_url||null,must_change_password:!!user.must_change_password,business_id:activeBusinessId(),memberships:db.memberships.filter(m=>m.user===user.id&&m.is_active).map(m=>membershipPayload(db,m))};
    }
  }
  if(root==='public')return apiPublic(db,parts,method,data);
  const signedIn=currentUser(db);
  if(signedIn?.must_change_password)fail('PASSWORD_CHANGE_REQUIRED','Change your temporary password to access this workspace.',403);
  if(root==='businesses'){
    if(method==='POST'){const u=me(db);requireRole(scoped(db,activeBusinessId()),['OWNER']);const {business,subscription}=makeBusiness(db,u,{name:data?.name,slug:data?.slug,plan_code:data?.plan_code});save(db);setActiveBusiness(business.id);return {...business,plan:subscription.plan,plan_code:subscription.plan,ends_at:subscription.ends_at};}
    if(method==='GET'){const list=scopeRecords(db,'businesses').map(business=>{
      const member=db.memberships.find(m=>
        m.user===me(db).id &&
        m.business===business.id &&
        m.is_active
      );

      const effective=effectiveMembership(db,member);

      const row={
        ...business,
        role:member.role,
        role_code:effective.role_code,
        role_name:effective.role_name,
      };

      if(member.role!=='OWNER') delete row.business_code;

      return row;
    });return parts[1]?list.find(x=>x.id===Number(parts[1]))||fail('NOT_FOUND','Business not found.',404):pageable(list,params);}
  }
  const b = Number(params.business ?? activeBusinessId()), m = scoped(db, b);


  if (
    root === 'permissions' &&
    parts[1] === 'effective' &&
    method === 'GET'
  ) {
    return effectiveMembership(db, m);
  }
  if (root === 'roles') {
    requireRole(m, ['OWNER']);
    const roles = db.roles.filter((item) => item.business === b);
    if (method === 'GET') return pageable(roles, params);

    if (method === 'POST') {
      const name = String(data.name || '').trim();
      if (!name || name.length > 80) fail('VALIDATION_ERROR', 'Role name must be 1–80 characters.', 400);
      const code = slugify(name).replaceAll('-', '_').toUpperCase();
      if (!code || roles.some((item) => item.code === code)) fail('DUPLICATE_ROLE', 'Role already exists.', 409);
      const role = {
        id: Math.max(0, ...db.roles.map((r) => r.id)) + 1,
        business: b,
        name,
        code,
        is_system: false,
        permissions: normalizePermissions(data.permissions),
      };
      db.roles.push(role);
      save(db);
      return role;
    }

    const existing = roles.find((item) => item.id === Number(parts[1]));
    if (!existing) fail('NOT_FOUND', 'Role not found.', 404);
    if (method === 'DELETE') {
      if (existing.is_system || db.memberships.some((member) => member.role_id === existing.id)) {
        fail('ROLE_IN_USE', 'Built-in or assigned roles cannot be deleted.', 409);
      }
      db.roles.splice(db.roles.indexOf(existing), 1);
      save(db);
      return null;
    }
    if (method === 'PATCH') {
      if (data.name && String(data.name).trim().length <= 80) existing.name = String(data.name).trim();
      existing.permissions = normalizePermissions(data.permissions);
      save(db);
      return existing;
    }
  }
  if(root==='subscription'){if(method==='GET'){requirePermission(db,m,'plan','view');return subscriptionDetail(db,b);}requireRole(m,['OWNER']);if(parts[1]==='change-plan'&&method==='POST')return changeSubscription(db,b,data?.plan_code);}
  if(root==='reports'&&parts[1]==='overview'){
    requirePermission(db,m,'reports','view');requireQueueScope(db,m,params);const date=params.date||todayDhaka();const rows=scopeRecords(db,'tickets',b).map(x=>enrichTicket(db,x)).filter(t=>t.local_date===date&&(!params.branch||t.branch===Number(params.branch))&&(allowedBranches(m)===null||allowedBranches(m).includes(t.branch)));const counts={total:rows.length,waiting:0,called:0,serving:0,completed:0,no_show:0,cancelled:0,expired:0};for(const x of rows)counts[x.status.toLowerCase()]++;
    const wait=rows.filter(t=>t.called_at),served=rows.filter(t=>t.started_at&&t.completed_at);const avg=(xs,fn)=>xs.length?Math.round(xs.reduce((s,t)=>s+fn(t),0)/xs.length):null;
    return {...counts,date,average_wait_seconds:avg(wait,t=>(Date.parse(t.called_at)-Date.parse(t.created_at))/1000),average_service_seconds:avg(served,t=>(Date.parse(t.completed_at)-Date.parse(t.started_at))/1000),service_counts:[...new Set(rows.map(t=>t.service))].map(service=>({service,count:rows.filter(t=>t.service===service).length}))};
  }
  if(root==='tickets'){
    requirePermission(db,m,'queue',parts[2]&&method==='POST'?'edit':'view');
    requireQueueScope(db,m,params);
    const rows=scopeRecords(db,'tickets',b).map(t=>enrichTicket(db,t));if(parts[1]){
      const t=rows.find(x=>x.id===Number(parts[1]));if(!t)fail('NOT_FOUND','Ticket not found.',404);branchScoped(db,m,t.branch);
      if(['start','complete','no-show'].includes(parts[2])&&method==='POST')return saveTransition(db,db.tickets.find(x=>x.id===t.id),parts[2]);
      return t;
    }
    const filtered=rows.filter(t=>(!params.branch||t.branch===Number(params.branch))&&(!params.status||t.status===params.status)&&(!params.local_date||t.local_date===params.local_date)&&(!params.counter||t.counter===Number(params.counter))&&(!params.branch_service||t.branch_service===Number(params.branch_service))).filter(t=>allowedBranches(m)===null||allowedBranches(m).includes(t.branch)).sort((a,b)=>Date.parse(b.created_at)-Date.parse(a.created_at)||b.id-a.id);return pageable(filtered,params);
  }
  if(root==='queue-days'){
    requirePermission(db,m,'queue',method==='POST'?'edit':'view');
    requireQueueScope(db,m,params);
    const rows=scopeRecords(db,'queueDays',b).filter(x=>{const off=db.branchServices.find(o=>o.id===x.branch_service);return (!params.branch||off.branch===Number(params.branch))&&(!params.local_date||x.local_date===params.local_date)&&(allowedBranches(m)===null||allowedBranches(m).includes(off.branch));});
    if(parts[2]==='close'&&method==='POST'){if(effectiveMembership(db,m).role_code==='STAFF')fail('PERMISSION_DENIED','Staff cannot close queue days.',403);const q=rows.find(x=>x.id===Number(parts[1]));if(!q)fail('NOT_FOUND','Queue day not found.',404);if(q.status==='CLOSED')fail('QUEUE_CLOSED','Queue day is already closed.');q.status='CLOSED';q.closed_at=iso();db.tickets.filter(t=>t.queue_day===q.id&&['WAITING','CALLED'].includes(t.status)).forEach(t=>{t.status='EXPIRED';t.closed_at=iso();});save(db);return q;}
    return pageable(rows.sort((a,b)=>b.id-a.id),params);
  }
  if(root==='counters'&&parts[2]==='call-next'&&method==='POST'){
    requirePermission(db,m,'queue','edit');
    requireQueueScope(db,m,params);
    const counter=scopeRecords(db,'counters',b).find(c=>c.id===Number(parts[1]));if(!counter)fail('TENANT_FORBIDDEN','Counter unavailable.',403);branchScoped(db,m,counter.branch);if(!counter.is_active||!counter.is_open)fail('SERVICE_UNAVAILABLE','Open the counter before calling.');if(db.tickets.some(t=>t.counter===counter.id&&['CALLED','SERVING'].includes(t.status)))fail('COUNTER_BUSY','Finish the active ticket first.');
    const mapped=db.counterServices.filter(cs=>cs.counter===counter.id&&cs.is_active).map(cs=>cs.branch_service);
    const eligible=db.tickets.filter(t=>t.status==='WAITING'&&mapped.includes(db.queueDays.find(q=>q.id===t.queue_day)?.branch_service)&&db.queueDays.some(q=>q.id===t.queue_day&&q.local_date===todayDhaka()&&q.status==='OPEN')).sort((a,b)=>Date.parse(a.created_at)-Date.parse(b.created_at)||a.id-b.id);
    if(!eligible.length)fail('QUEUE_EMPTY','There are no eligible waiting tickets for this counter.');const t=eligible[0];t.status='CALLED';t.counter=counter.id;t.called_at=iso();save(db);return {ticket_id:t.id,display_token:enrichTicket(db,t).display_token,status:'CALLED',counter_number:counter.number,called_at:t.called_at};
  }
  const table={branches:'branches',services:'services','branch-services':'branchServices',counters:'counters','counter-services':'counterServices',memberships:'memberships'}[root];
  if(table){
    const page = {
      branches: 'branches', services: 'services', branchServices: 'services',
      counters: 'counters', counterServices: 'services', memberships: 'team',
    }[table];
    const action = method === 'GET' ? 'view' : method === 'DELETE' ? 'delete' : 'edit';

    let lookup = null;

    if (!permissionFor(db, m, page, action)) {
      if (
        method === 'GET' &&
        table === 'branches' &&
        ['queue','services','counters','reports','team'].some(
          page => permissionFor(db,m,page,'view')
        )
      ) {
        lookup = 'branch';
      } else if (
        method === 'GET' &&
        table === 'counters' &&
        !parts[1] &&
        permissionFor(db,m,'queue','view')
      ) {
        lookup = 'operational-counter';
      } else if (
        method === 'GET' &&
        table === 'counters' &&
        !parts[1] &&
        permissionFor(db,m,'services','view')
      ) {
        lookup = 'counter';
      } else {
        requirePermission(db,m,page,action);
      }
    }
    if (table === 'memberships' && method !== 'GET') {
      requireRole(m, ['OWNER']);
    }

    if (
      method !== 'GET' &&
      (
        table === 'services' ||
        (table === 'branches' && method === 'POST')
      ) &&
      allowedBranches(m) !== null
    ) {
      fail('BRANCH_SCOPE_DENIED',
        'Business-wide branch access is required.',403);
    }

    if (method === 'POST') {
      if (table === 'counters' || table === 'branchServices') {
        branchScoped(db,m,data.branch);
      }

      if (table === 'branchServices' && !db.services.some(
        service=>service.id===Number(data.service) &&
                 service.business===b
      )) {
        fail('VALIDATION_ERROR','Invalid service.',400);
      }

      if (table === 'counterServices') {
        const counter=db.counters.find(c=>c.id===Number(data.counter));
        const offering=db.branchServices.find(
          o=>o.id===Number(data.branch_service)
        );

        if (!counter || !offering || counter.branch!==offering.branch) {
          fail('INVALID_MAPPING','Invalid counter mapping.',400);
        }

        branchScoped(db,m,counter.branch);
      }
    }
    if (table === 'counters' && method === 'PATCH' && Object.keys(data || {}).every((key) => key === 'is_open')) {
      // Opening and closing operational counters is covered by counters.edit.
    }
    let rows=scopeRecords(db,table,b);
    if(allowedBranches(m)!==null){rows=rows.filter(x=>{const branch=table==='branches'?x.id:table==='services'?null:table==='branchServices'||table==='counters'?x.branch:table==='counterServices'?db.counters.find(c=>c.id===x.counter)?.branch:null;return branch==null||allowedBranches(m).includes(branch);});}

    if(table==='services' && allowedBranches(m)?.length === 0) {
      rows = [];
    }

    if(method==='GET'){
      if(table==='memberships') {
        rows=rows.map(member=>membershipPayload(db,member));
      }

      if(lookup==='branch') {
        rows=rows.map(({id,name,slug,is_active})=>({
          id,name,slug,is_active
        }));
      }

      if(lookup==='counter') {
        rows=rows.map(({id,number,label,branch})=>({
          id,number,label,branch
        }));
      }

      if(lookup==='operational-counter') {
        rows=rows.map(({id,number,label,branch,is_active,is_open})=>({
          id,number,label,branch,is_active,is_open
        }));
      }

      if(parts[1])return rows.find(x=>x.id===Number(parts[1]))||fail('NOT_FOUND','Resource not found.',404);
      const filtered=rows.filter(x=>!params.branch||x.branch===Number(params.branch)||table==='counterServices'&&db.counters.find(c=>c.id===x.counter)?.branch===Number(params.branch)).filter(x=>params.is_active===undefined||x.is_active===bool(params.is_active)).filter(x=>!params.role||x.role===params.role).filter(x=>!params.is_open||x.is_open===bool(params.is_open)).filter(x=>!params.search||String(x.name||x.label||'').toLowerCase().includes(String(params.search).toLowerCase()));
      return pageable(filtered,params);
    }
    if(parts[1]){const existing=rows.find(x=>x.id===Number(parts[1]));if(!existing)fail('NOT_FOUND','Resource not found.',404);const targetBranch=table==='branches'?existing.id:table==='counters'||table==='branchServices'?existing.branch:table==='counterServices'?db.counters.find(c=>c.id===existing.counter)?.branch:null;if(targetBranch)branchScoped(db,m,targetBranch);return modify(db,table,existing.id,data,method,b);}
    return modify(db,table,null,data,method,b);
  }
  fail('NOT_FOUND','Endpoint not found in preview mode.',404);
}
