import { Panel } from '@/components/ui';
import { reportBreakdown } from '@/lib/analytics-preview.mjs';
import styles from './analytics-workspace.module.css';
const LABELS = ['Waiting', 'Called', 'Serving', 'Completed', 'No-show', 'Cancelled', 'Expired'];
const COLORS = ['#d6a23f', '#8275c8', '#329d89', '#147e76', '#b44849', '#788c90', '#a9b8b9'];
export default function ReportBreakdown({
  report
}) {
  const breakdown = reportBreakdown(report);
  let start = 0;
  const segments = breakdown?.total ? breakdown.counts.map((count, index) => {
    const end = start + 100 * count / breakdown.total;
    const segment = `${COLORS[index]} ${start}% ${end}%`;
    start = end;
    return segment;
  }) : [];
  return <Panel title="Queue status breakdown">
    {!breakdown ? <p className={styles.muted}>A complete, consistent status breakdown is not available from the report API.</p> : <div className={styles.chart}>
      <div
        className={styles.donut}
        aria-hidden="true"
        style={{
        background: segments.length ? `conic-gradient(${segments.join(', ')})` : 'var(--line)'
      }}
      >
        <div className={styles.donutCenter}>
          <strong>
            {breakdown.total}
          </strong>
          <span className={styles.muted}>Tickets</span>
        </div>
      </div>
      <div className={styles.legend}>
        {LABELS.map((label, index) => <div className={styles.row} key={label}>
          <span>
            <span className={styles.dot} style={{
              background: COLORS[index]
            }} />
            {label}
          </span>
          <strong>
            {breakdown.counts[index]}
            {breakdown.total > 0 ? ` · ${(100 * breakdown.counts[index] / breakdown.total).toFixed(1)}%` : ''}
          </strong>
        </div>)}
      </div>
    </div>}
  </Panel>;
}
