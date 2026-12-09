'use client';

import { ErrorAlert } from '@/components/error-toast';
import { useState } from 'react';
import { BarChart3, CheckCheck, Clock3, Download, Star } from 'lucide-react';
import { Button, Field, Panel, StatCard, TableWrap } from '@/components/ui';
import { BulkActions, SelectAll, SelectionCheckbox, useBulkSelection } from './bulk-selection';
import { DIMENSIONS, SAMPLE_ANALYTICS_ROWS, filterSampleVisits, groupSampleVisits, sampleCsv, summarizeSampleVisits, detailedSampleAnalytics, sampleSatisfaction } from '@/lib/analytics-preview.mjs';
import styles from './analytics-workspace.module.css';
const START = '2026-11-26';
const END = '2026-12-02';
const options = Object.fromEntries(DIMENSIONS.map(([key]) => [key, [...new Set(SAMPLE_ANALYTICS_ROWS.filter(row => !row.test).map(row => row[key]))].sort()]));
const format = (value, suffix = '') => value == null ? '—' : `${Number(value.toFixed(1))}${suffix}`;
function FilterGroup({
  field,
  label,
  value,
  onChange
}) {
  const all = options[field];
  const selected = value ?? all;
  const selection = {
    all: selected.length === all.length,
    mixed: selected.length > 0 && selected.length < all.length,
    total: all.length,
    selectAll: checked => onChange(checked ? all : [])
  };
  return <fieldset className={styles.filterGroup}>
    <legend>
      {label}
    </legend>
    <SelectAll selection={selection} label={`Select all ${label.toLowerCase()} options`} />
    {all.map(item => <label key={item}>
      <SelectionCheckbox
        label={`${label}: ${item}`}
        checked={selected.includes(item)}
        onChange={checked => onChange(checked ? [...selected, item] : selected.filter(entry => entry !== item))}
      />
      <span>
        {item}
      </span>
    </label>)}
  </fieldset>;
}
export default function AnalyticsPreview({ onBack }) {
  const [from, setFrom] = useState(START);
  const [to, setTo] = useState(END);
  const [filters, setFilters] = useState({});
  const [more, setMore] = useState(false);
  const [dimension, setDimension] = useState('staff');
  const [records, setRecords] = useState(false);
  const [analysisView, setAnalysisView] = useState('hour');
  const rows = filterSampleVisits(SAMPLE_ANALYTICS_ROWS, filters, from, to);
  const stats = summarizeSampleVisits(rows);
  const groups = groupSampleVisits(rows, dimension);
  const branches = groupSampleVisits(rows, 'branch');
  const selection = useBulkSelection(rows.map(row => row.id), JSON.stringify([from, to, filters]));
  const invalidDates = !from || !to || from > to;
  function clear() {
    setFrom(START);
    setTo(END);
    setFilters({});
    selection.clear();
  }
  function exportCsv(selectedOnly) {
    const exported = selectedOnly ? rows.filter(row => selection.has(row.id)) : rows;
    if (!exported.length || invalidDates) return;
    const url = URL.createObjectURL(new Blob([sampleCsv(exported)], {
      type: 'text/csv;charset=utf-8'
    }));
    const link = document.createElement('a');
    link.href = url;
    link.download = 'queuebee-sample-report.csv';
    document.body.appendChild(link);
    link.click();
    link.remove();
    // Give the browser time to start consuming the download URL.
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return <section aria-label="Sample analytics workspace">
    <div className={styles.toolbar}>
      <div className={styles.actions}>
        <Button size="sm" variant="outline" onClick={onBack}>Back to live reports</Button>
        <h2>Service performance</h2>
        <span className={styles.preview}>Design preview</span>
      </div>
      <Button
        variant="outline"
        size="sm"
        icon={Download}
        disabled={!rows.length}
        onClick={() => exportCsv(false)}
      >Export sample CSV</Button>
    </div>
    <p className={`${styles.muted} ${styles.compactNote}`}>Synthetic records only · no live report data, no customer information. Test visits are excluded.</p>
    <Panel>
      <div className={styles.filterLine}>
        <Field label="From">
          <input
            type="date"
            value={from}
            max={END}
            onChange={event => setFrom(event.target.value)}
          />
        </Field>
        <Field label="To">
          <input
            type="date"
            value={to}
            max={END}
            onChange={event => setTo(event.target.value)}
          />
        </Field>
        {DIMENSIONS.slice(0, 2).map(([key, label]) => <Field key={key} label={label}>
          <select
            value={filters[key]?.length === 1 ? filters[key][0] : filters[key] == null || filters[key].length === options[key].length ? '' : '__multiple'}
            onChange={event => setFilters(old => ({
            ...old,
            [key]: event.target.value ? [event.target.value] : undefined
          }))}
          >
            <option value="">{key === 'branch' ? 'All branches' : 'All services'}</option>
            {filters[key] != null && filters[key].length !== 1 && filters[key].length !== options[key].length && <option value="__multiple" disabled>{filters[key].length} selected</option>}
            {options[key].map(item => <option key={item}>
              {item}
            </option>)}
          </select>
        </Field>)}
        <Button
          size="sm"
          variant="outline"
          aria-expanded={more}
          onClick={() => setMore(!more)}
        >
          {more ? 'Hide filters' : 'More filters'}
        </Button>
        <Button size="sm" variant="outline" onClick={clear}>Clear filters</Button>
      </div>
      {invalidDates && <ErrorAlert>Choose a valid date range.</ErrorAlert>}
      {more && <div className={styles.filterGrid}>
        {DIMENSIONS.map(([key, label]) => <FilterGroup
          key={key}
          field={key}
          label={label}
          value={filters[key]}
          onChange={value => setFilters(old => ({
          ...old,
          [key]: value
        }))}
        />)}
      </div>}
      <p className={`${styles.muted} ${styles.compactNote}`} role="status">{new Set(rows.map(row => row.visitId ?? row.id)).size} matching sample visits · {rows.length} stage records · {DIMENSIONS.filter(([key]) => filters[key] != null && filters[key].length !== options[key].length).length} restricted filters</p>
    </Panel>
    <div className="grid-4 compact-stats-grid">
      <StatCard label="Completed visits" value={stats.completed} icon={CheckCheck} />
      <StatCard label="Service stages" value={stats.stages} icon={BarChart3} />
      <StatCard label="Avg. waiting" value={format(stats.wait, 'm')} icon={Clock3} />
      <StatCard label="Sample verified rating" value={format(stats.rating)} icon={Star} />
    </div>
    <div className={styles.grid}>
      <Panel
        title="Performance breakdown"
        action={<select
          aria-label="Group sample performance by"
          value={dimension}
          onChange={event => setDimension(event.target.value)}
        >
          {DIMENSIONS.map(([key, label]) => <option key={key} value={key}>
            {label}
          </option>)}
        </select>}
      >
        <div
          className={styles.tableRegion}
          role="region"
          aria-label="Sample performance breakdown"
          tabIndex={0}
        >
          <TableWrap>
            <thead>
              <tr>
                <th>
                  {DIMENSIONS.find(([key]) => key === dimension)?.[1]}
                </th>
                <th className="numeric-cell">Completed</th>
                <th className="numeric-cell">Avg. service</th>
                <th className="numeric-cell">Rating</th>
              </tr>
            </thead>
            <tbody>
              {groups.map(group => <tr key={group.name}>
                <td>
                  {group.name}
                </td>
                <td className="numeric-cell">
                  {group.completed}
                </td>
                <td className="numeric-cell">
                  {format(group.service, ' min')}
                </td>
                <td className="numeric-cell">
                  {format(group.rating)}
                </td>
              </tr>)}
            </tbody>
          </TableWrap>
        </div>
        {!groups.length && <p className={styles.muted}>No matching sample records.</p>}
      </Panel>
      <Panel title="Branch breakdown">
        {branches.map(branch => <div key={branch.name}>
          <div className={styles.row}>
            <span>
              {branch.name}
            </span>
            <strong>{branch.completed} completed visits</strong>
          </div>
          <div className={styles.track} aria-hidden="true">
            <span style={{
              width: `${stats.completed ? branch.completed / stats.completed * 100 : 0}%`
            }} />
          </div>
        </div>)}
        <p className={styles.muted}>Unique sample visits are counted once. Actual shared-queue aggregation, utilization and historical recommendations require server data.</p>
      </Panel>
    </div>
    <Panel title="Detailed analytics · Synthetic data">
      <div className={styles.tabs} aria-label="Sample analytics views">
        {[['hour', 'Hourly peaks'], ['weekday', 'Weekday peaks'], ['service', 'Services'], ['staff', 'Staff'], ['counter', 'Counter utilization'], ['branch', 'Branches'], ['satisfaction', 'Satisfaction']].map(([id, label]) => (
          <button key={id} type="button" className={`${styles.tab} ${analysisView === id ? styles.activeTab : ''}`} aria-pressed={analysisView === id} onClick={() => setAnalysisView(id)}>{label}</button>
        ))}
      </div>
      {analysisView === 'satisfaction' ? <SatisfactionView rows={rows} /> : <DetailedView rows={rows} dimension={analysisView} />}
    </Panel>
    <Panel
      title="Sample export records"
      action={<Button
        size="sm"
        variant="outline"
        aria-expanded={records}
        onClick={() => setRecords(!records)}
      >
        {records ? 'Hide records' : 'Show records'}
      </Button>}
    >
      {records && <>
        <div
          className={styles.tableRegion}
          role="region"
          aria-label="Sample export records"
          tabIndex={0}
        >
          <TableWrap>
            <thead>
              <tr>
                <th>
                  <SelectionCheckbox
                    label="Select all sample records"
                    checked={selection.all}
                    mixed={selection.mixed}
                    disabled={!selection.total}
                    onChange={selection.selectAll}
                  />
                </th>
                <th>Visit</th>
                <th>Date</th>
                <th>Branch</th>
                <th>Service</th>
                <th className="bulk-action-cell" data-column-label="Status">
                  {selection.selected.length ? (
                    <BulkActions selection={selection} actions={[
                      { label: 'Export selected CSV', onSelect: () => exportCsv(true) },
                    ]} />
                  ) : 'Status'}
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map(row => <tr key={row.id}>
                <td>
                  <SelectionCheckbox
                    label={`Select ${row.id}`}
                    checked={selection.has(row.id)}
                    onChange={checked => selection.toggle(row.id, checked)}
                  />
                </td>
                <td>
                  {row.visitId ?? row.id} / {row.stageId ?? row.id}
                </td>
                <td>
                  {row.date}
                </td>
                <td>
                  {row.branch}
                </td>
                <td>
                  {row.service}
                </td>
                <td>
                  {row.status}
                </td>
              </tr>)}
            </tbody>
          </TableWrap>
        </div>
      </>}
    </Panel>
  </section>;
}

function DetailedView({ rows, dimension }) {
  const groups = detailedSampleAnalytics(rows, dimension);
  const peak = ['hour', 'weekday'].includes(dimension) && groups.length
    ? [...groups].sort((a, b) => b.visits - a.visits || a.name.localeCompare(b.name))[0] : null;
  return <>
    {peak && <p className={styles.muted}>Sample peak: {peak.name} · {peak.visits} unique visits</p>}
    <div className={styles.tableRegion} role="region" aria-label={`${dimension} sample analytics`} tabIndex={0}>
      <TableWrap>
        <thead><tr>
          <th>{dimension === 'counter' ? 'Branch / counter / type' : 'Group'}</th>
          <th className="numeric-cell">Visits</th><th className="numeric-cell">Completed</th>
          <th className="numeric-cell">Stages</th><th className="numeric-cell">Waiting</th>
          <th className="numeric-cell">Cancelled</th><th className="numeric-cell">No-show</th>
          <th className="numeric-cell">Avg wait</th><th className="numeric-cell">Avg duration</th>
          <th className="numeric-cell">Rating / reviews</th>
          {['counter', 'staff', 'branch'].includes(dimension) && <th className="numeric-cell">Utilization</th>}
        </tr></thead>
        <tbody>{groups.map((group) => <tr key={group.name}>
          <td><details><summary>{group.name}</summary><small>Sample detail: {group.visits} unique visits · {group.stages} completed stages. No live navigation or production records.</small>
          <ul>{group.records.map(record => <li key={record.stageId ?? record.id}>
            {record.visitId ?? record.id} · {record.stageId ?? record.id} · {record.date} · {record.branch} · {record.service} · {record.staff} · {record.status} · Wait {format(record.wait, 'm')} · Duration {format(record.minutes, 'm')}
          </li>)}</ul></details></td><td className="numeric-cell">{group.visits}</td>
          <td className="numeric-cell">{group.completed}</td><td className="numeric-cell">{group.stages}</td>
          <td className="numeric-cell">{group.waiting}</td><td className="numeric-cell">{group.cancelled}</td>
          <td className="numeric-cell">{group.noShow}</td><td className="numeric-cell">{format(group.wait, 'm')}</td>
          <td className="numeric-cell">{format(group.service, 'm')}</td><td className="numeric-cell">{format(group.rating)} / {group.reviews}</td>
          {['counter', 'staff', 'branch'].includes(dimension) && <td className="numeric-cell">{format(group.utilization, '%')}<br /><small>Busy {format(group.busyMinutes, 'm')} · Idle {format(group.idleMinutes, 'm')}<br />Open {format(group.openMinutes, 'm')} · Closed {format(group.closedMinutes, 'm')}</small></td>}
        </tr>)}</tbody>
      </TableWrap>
    </div>
    {!groups.length && <p className={styles.muted}>No matching sample records.</p>}
    {['counter', 'staff', 'branch'].includes(dimension) && <p className={styles.muted}>Utilization is calculated only for groups with complete synthetic observation windows and a valid staffed-time denominator. Unknown groups show —.</p>}
  </>;
}

function SatisfactionView({ rows }) {
  const ratings = sampleSatisfaction(rows);
  return <>
    <p className={styles.muted}>Average rating: {format(ratings.average)} · {ratings.count} completed-visit verified sample reviews</p>
    {ratings.distribution.map(({ star, count }) => <div key={star}>
      <div className={styles.row}><span>{star} stars</span><strong>{count}</strong></div>
      <div className={styles.track}><span style={{ width: `${ratings.count ? count / ratings.count * 100 : 0}%` }} /></div>
    </div>)}
    {ratings.feedback.map((item) => <div className={styles.row} key={item.id}>
      <span>{item.branch} · {item.service} · {item.staff}<br />{item.text}</span>
      <strong>{item.rating}/5 · Verified sample</strong>
    </div>)}
    <p className={styles.muted}>Service, staff and branch rating breakdowns are available in their respective tabs. No reviews are persisted.</p>
  </>;
}
