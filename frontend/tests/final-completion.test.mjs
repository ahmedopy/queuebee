import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { mappingAvailability, relationshipCounts, branchEligibilitySnapshot } from '../src/lib/service-workspace.mjs';
import { effectiveSampleSetting, inheritedSampleHours, SAMPLE_BUSINESS_DEFAULTS } from '../src/lib/branch-policy.mjs';
import { counterDraftErrors, COUNTER_DRAFT, operatorTransition, shiftDraftValid } from '../src/lib/operation-preview.mjs';
import { exceptionDestination, uniqueWaitingCount } from '../src/lib/queue-presentation.mjs';
import { DEFAULT_SAMPLE_PACKAGES, DEFAULT_SAMPLE_BONUS, packageErrors, catalogSummary, configuredSampleBonus, sampleReviews, sampleStaff, eligibleSampleStaff, SAMPLE_BRANCHES, sortSampleBranches, stageProgress } from '../src/lib/customer-preview.mjs';
import { DEFAULT_APPOINTMENT_POLICY, appointmentPolicyErrors, policySlots, policySelection, appointmentSelection, policySlotAvailable, sampleArrivalAllowed, SAMPLE_DATE } from '../src/lib/appointment-preview.mjs';
import { SAMPLE_ANALYTICS_ROWS, filterSampleVisits, summarizeSampleVisits, sampleOperationalTimes, sampleCsv } from '../src/lib/analytics-preview.mjs';
import { customerText } from '../src/lib/customer-language.mjs';
const source = path => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
const service = { id: 1, is_active: true };
const offering = { id: 2, service: 1, branch: 3, is_active: true };
const counter = { id: 4, branch: 3, is_active: true, is_open: false };
const mapping = { id: 5, branch_service: 2, counter: 4, is_active: true };

test('FE-01 status checks every parent, unknown flags, mapping identity and branch boundary', () => {
  assert.equal(mappingAvailability(offering, counter, mapping, service), 'Assigned');
  assert.equal(mappingAvailability(offering, counter, mapping, { ...service, is_active: false }), 'Service inactive');
  assert.equal(mappingAvailability({ ...offering, is_active: false }, counter, mapping, service), 'Branch offering paused');
  assert.equal(mappingAvailability(offering, { ...counter, is_active: false }, mapping, service), 'Counter inactive');
  assert.equal(mappingAvailability(offering, counter, { ...mapping, is_active: false }, service), 'Mapping paused');
  assert.equal(mappingAvailability(offering, counter, null, service), 'Not assigned');
  assert.equal(mappingAvailability(offering, { ...counter, is_active: null }, mapping, service), 'Unknown eligibility');
  assert.equal(mappingAvailability(offering, { ...counter, branch: 8 }, mapping, service), 'Unknown eligibility');
  assert.equal(mappingAvailability(offering, counter, { ...mapping, counter: 8 }, service), 'Unknown eligibility');
});
test('FE-01 counts distinct usable counters separately from configured mappings and open counters', () => {
  assert.deepEqual(relationshipCounts(service,[offering],[mapping,{...mapping,id:6}],[counter]),{configured:2,usable:1,open:0});
  assert.equal(relationshipCounts(service,[offering],[mapping],[]).usable,null);
  assert.equal(relationshipCounts(service,[offering],[mapping],null).usable,null);
  assert.equal(relationshipCounts({...service,is_active:false},[offering],[mapping],[counter]).usable,0);
});
test('FE-02 priority admission removed without removing shared or independent queue configuration', () => {
  const text = source('src/components/resource-previews.jsx');
  assert.doesNotMatch(text,/Priority window/);
  assert.match(text,/Independent/); assert.match(text,/Shared/); assert.match(text,/FIFO/);
});
test('FE-03 incomplete branch eligibility never reports a verified zero', () => {
  assert.equal(branchEligibilitySnapshot({id:3},[],[offering],[counter],[mapping]).activeServices,null);
  assert.equal(branchEligibilitySnapshot({id:3},[service],[offering],[],[mapping]).usable,null);
  assert.equal(branchEligibilitySnapshot({id:3},[service],[offering],[counter],[mapping]).usable,1);
});
test('FE-04/16 equal-valued override remains independent until its explicit flag clears', () => {
  assert.equal(effectiveSampleSetting('10','5',true),'5');
  assert.equal(effectiveSampleSetting('10','5',false),'10');
  assert.equal(inheritedSampleHours({...SAMPLE_BUSINESS_DEFAULTS,hours:'10:00'}).find(row=>row.day==='Sunday').from,'10:00');
});
test('FE-06 counter draft rejects incompatible virtual resource and invalid capacity', () => {
  assert.equal(counterDraftErrors(COUNTER_DRAFT).length,0);
  assert.equal(counterDraftErrors({...COUNTER_DRAFT,type:'Virtual',capacity:'0',resources:['Treatment room']}).length,2);
  assert.equal(shiftDraftValid({start:'09:00',end:'17:00',breakStart:'18:00',breakEnd:'19:00'}),false);
});
test('FE-06 busy checkout and handover require qualification and customer consent', () => {
  assert.equal(operatorTransition('Available','Check out',{busy:true}),'Available');
  assert.equal(operatorTransition('Available','Handover',{busy:true,qualified:true,consent:false}),'Available');
  assert.equal(operatorTransition('Available','Handover',{busy:true,qualified:true,consent:true}),'Off shift');
});
test('FE-07 exception preview blocks incompatible, occupied and cross-branch destination', () => {
  const ticket={id:1,branch:3,service_name:'Haircut',status:'WAITING'};
  const target={...counter,is_open:true};
  assert.match(exceptionDestination(ticket,target,{eligible_services:['Haircut']},true),/^Blocked/);
  assert.match(exceptionDestination(ticket,{...target,branch:9},{eligible_services:['Haircut']},false),/different branch/);
  assert.match(exceptionDestination(ticket,target,{eligible_services:['Wash']},false),/incompatible/);
  assert.match(exceptionDestination(ticket,target,{eligible_services:['Haircut']},false),/^Unknown/);
  assert.equal(uniqueWaitingCount([ticket,ticket,{...ticket,id:2,status:'SERVING'}]),1);
});
test('FE-09 catalog validates branch compatibility, duplicates, discount, dates and order', () => {
  const item=DEFAULT_SAMPLE_PACKAGES[0];
  assert.deepEqual(packageErrors(item),[]);
  assert.ok(packageErrors({...item,branches:['unknown']}).length);
  assert.ok(packageErrors({...item,services:['wash','wash']}).length);
  assert.ok(packageErrors({...item,discountValue:999999}).length);
  assert.ok(packageErrors({...item,validFrom:'2026-12-31',validUntil:'2026-12-01',order:0}).length>=2);
});
test('FE-09 overlapping packages and included individual services are not charged twice; snapshot stays fixed', () => {
  const summary=catalogSummary(['haircut','wash'],['hair-care','grooming'],DEFAULT_SAMPLE_PACKAGES,'dhanmondi');
  assert.equal(summary.selectedPackages.length,1); assert.equal(summary.services.length,2); assert.equal(summary.total,650);
  const snapshot=structuredClone(summary);
  const changed=DEFAULT_SAMPLE_PACKAGES.map(row=>({...row,discountValue:0}));
  assert.equal(catalogSummary([],['hair-care'],changed,'dhanmondi').total,700); assert.equal(snapshot.total,650);
});
test('FE-10 configured bonus respects verified first-time, returning, cancellation, expiry, scope and stacking', () => {
  const summary=catalogSummary([],['hair-care'],DEFAULT_SAMPLE_PACKAGES,'dhanmondi');
  const calc=(config,scenario='new',verified=true,branchId='dhanmondi')=>configuredSampleBonus(summary,config,{scenario,verified,branchId});
  assert.equal(calc(DEFAULT_SAMPLE_BONUS).bonus,65);
  assert.equal(calc(DEFAULT_SAMPLE_BONUS,'previously-cancelled').bonus,65);
  assert.equal(calc(DEFAULT_SAMPLE_BONUS,'returning').bonus,0);
  assert.equal(calc(DEFAULT_SAMPLE_BONUS,'new',false).bonus,0);
  for(const config of [{enabled:false},{minimum:1000},{stacking:false},{until:'2026-12-01'},{branches:['gulshan']},{services:['beard']}]) assert.equal(calc({...DEFAULT_SAMPLE_BONUS,...config}).bonus,0);
});
test('FE-10 verified sample review fixture matches staff ratings and preserves new-staff eligibility', () => {
  for(const staff of sampleStaff) {
    const reviews=sampleReviews.filter(row=>row.staff===staff.id);
    assert.equal(reviews.length,staff.reviews);
    if(reviews.length) assert.equal(Number((reviews.reduce((sum,row)=>sum+row.rating,0)/reviews.length).toFixed(1)),staff.rating);
  }
  assert.ok(eligibleSampleStaff(['beard'],'rated','dhanmondi').some(row=>row.id==='arif'));
});
test('FE-11 QR has one visibility-aware refresh and blocks stale selection; customer text has Bengali labels', () => {
  const qr=source('src/app/q/[businessSlug]/[branchSlug]/page.jsx');
  assert.equal((qr.match(/useLive\(/g)||[]).length,1);
  assert.match(qr,/\[b, branch\], 15000/); assert.match(qr,/!missingSelection && selectedIds.length === 1/);
  assert.equal(customerText('bn','Choose your services'),'আপনার সেবা নির্বাচন করুন');
  assert.equal(customerText('en','Choose your services'),'Choose your services');
  assert.equal(customerText('bn','Actual service name'),'Actual service name');
});
test('FE-11 branch ranking distinguishes wait-only from travel plus wait and excludes unsupported services', () => {
  assert.equal(sortSampleBranches(SAMPLE_BRANCHES,'Least wait')[0].id,'gulshan');
  assert.equal(sortSampleBranches(SAMPLE_BRANCHES,'Best fit')[0].id,'dhanmondi');
  assert.ok(sortSampleBranches(SAMPLE_BRANCHES,'Nearest',['beard']).every(row=>row.services.includes('beard')));
});
test('FE-12 stage transition preserves completed stages and pending future stages', () => {
  assert.deepEqual(stageProgress([{id:1},{id:2},{id:3}],1,'SERVING').map(row=>row.status),['COMPLETED','SERVING','PENDING']);
});
test('FE-13 payment policy is frozen in confirmation and after-service leads to payment before feedback', () => {
  const preview=source('src/components/customer-preview.jsx');
  assert.match(preview,/confirmed.paymentTiming === 'after' \? 'payment' : 'feedback'/);
  assert.match(preview,/structuredClone/); assert.doesNotMatch(preview,/\bapi\(/);
});
test('FE-14 scheduling policy validates limits and changes slots, capacity and check-in', () => {
  const policy=DEFAULT_APPOINTMENT_POLICY;
  assert.deepEqual(appointmentPolicyErrors(policy),[]);
  assert.ok(appointmentPolicyErrors({...policy,noShow:0,late:10}).length);
  assert.equal(policySlots({...policy,opens:'10:00'})[0],'10:00');
  const selection=policySelection(appointmentSelection([],true),policy);
  const input={date:SAMPLE_DATE,time:'09:00',stages:selection.stages,staffByService:{haircut:'rafi',wash:'rafi'}};
  assert.equal(policySlotAvailable(input,policy,[]),true);
  assert.equal(policySlotAvailable(input,{...policy,walkIn:100},[]),false);
  assert.equal(policySlotAvailable(input,{...policy,minAdvance:2},[]),false);
  assert.equal(policySlotAvailable(input,{...policy,operators:{rafi:false,sumi:true}},[]),false);
  assert.equal(policySelection(selection,{...policy,durationMode:'fixed'}).minutes,60);
  assert.equal(sampleArrivalAllowed(-10,5,10),false);
});
test('FE-14 sequential resource conflicts and confirmed check-in guard', () => {
  const selection=appointmentSelection(['haircut','wash'],false);
  const input={date:SAMPLE_DATE,time:'09:00',stages:selection.stages,staffByService:{haircut:'rafi',wash:'sumi'}};
  assert.equal(policySlotAvailable(input,DEFAULT_APPOINTMENT_POLICY,[{id:'x',date:SAMPLE_DATE,time:'09:30',staff:'sumi',service:'wash',status:'Reserved'}]),false);
  const preview=source('src/components/customer-appointment-preview.jsx');
  assert.match(preview,/booking.status === 'Reserved'/); assert.match(preview,/summary: structuredClone\(bookingService\)/); assert.doesNotMatch(preview,/\bapi\(/);
});
test('FE-15 filtered sample analytics distinct visits/stages, explicit denominators and export', () => {
  const rows=filterSampleVisits(SAMPLE_ANALYTICS_ROWS,{},'2026-11-26','2026-12-02');
  assert.equal(summarizeSampleVisits(rows).completed,4); assert.equal(summarizeSampleVisits(rows).stages,5);
  const one=rows.filter(row=>row.id==='v1');
  assert.equal(sampleOperationalTimes([...one,...one]).busyMinutes,28);
  assert.equal(sampleOperationalTimes(one).utilization,28/60*100);
  assert.equal(sampleOperationalTimes(rows).utilization,null);
  assert.match(sampleCsv(rows),/Stage ID/); assert.doesNotMatch(sampleCsv(rows),/test-1/);
});
