'use client';

import { Children, Fragment, cloneElement, isValidElement, useEffect } from 'react';
import { toastError, useErrorToast } from './error-toast';
import {
  AlertCircle,
  ArrowRight,
  Check,
  ChevronLeft,
  ChevronRight,
  Copy,
  Inbox,
  LoaderCircle,
  RefreshCw,
  Search,
  X
} from 'lucide-react';
import { describeError } from '@/lib/api';
import { statusLabel } from '@/lib/format.mjs';

export function Button({
  children,
  variant = 'primary',
  size = 'md',
  loading = false,
  disabled = false,
  icon: Icon,
  ...props
}) {
  return <button
    {...props}
    disabled={disabled || loading}
    className={`btn btn-${variant} btn-${size} ${props.className || ''}`.trim()}
  >
    {loading ? <LoaderCircle size={16} className="spin" /> : Icon ? <Icon size={16} /> : null}
    {children}
  </button>;
}
// Keep a semantic page title without using a separate visual header row.
export function PageHeading({ title }) {
  return <h1 className="sr-only">{title}</h1>;
}

export function Panel({
  title,
  subtitle,
  action,
  children,
  className = ''
}) {
  return <section className={`panel ${className}`}>
    {(title || action) && <div className="panel-heading">
      <div>
        {title && <h2>{title}</h2>}
        {subtitle && <p>{subtitle}</p>}
      </div>
      {action}
    </div>}
    {children}
  </section>;
}

export function Field({
  label,
  helper,
  error,
  children,
  required = false
}) {
  useErrorToast(error ? `${label}: ${Array.isArray(error) ? error.join(', ') : String(error)}` : '');

  return <label className="field">
    <span className="field-label">
      {label}
      {required && <span className="required"> *</span>}
    </span>
    {children}
    {helper && <span className="field-help">{helper}</span>}
    {error && <span className="field-error">
      {Array.isArray(error) ? error.join(', ') : String(error)}
    </span>}
  </label>;
}

export function StatusPill({ status, children }) {
  return <span className={`status-pill status-${String(status || 'neutral').toLowerCase()}`}>
    <i />
    {children || statusLabel(status)}
  </span>;
}

export function StatCard({
  label,
  value,
  icon: Icon,
  note,
  tone = 'neutral'
}) {
  return (
    <div className={`stat-card tone-${tone}`}>
      <div className="stat-top">
        <span>{label}</span>
        {Icon && (
          <span className="stat-icon">
            <Icon size={18} />
          </span>
        )}
      </div>
      <strong>
        {value ?? '—'}
      </strong>
      {note && <small>{note}</small>}
    </div>
  );
}

export function ErrorNotice({ error, onRetry, compact = false }) {
  const message = error ? describeError(error) : '';
  useErrorToast(message);
  if (!error) return null;
  return <div className={`notice notice-error ${compact ? 'notice-compact' : ''}`} role="alert">
    <AlertCircle size={18} />
    <span>
      <strong>
        {error.code === 'NETWORK_ERROR' ? 'Connection issue' : 'Unable to complete request'}
      </strong>
      <small>
        {message}
      </small>
    </span>
    {onRetry && <Button
      type="button"
      variant="outline"
      size="sm"
      onClick={onRetry}
      icon={RefreshCw}
    >Retry</Button>}
  </div>;
}

export function Notice({ children, tone = 'info' }) {
  useErrorToast(tone === 'error' ? textContent(children) : '');
  return <div className={`notice notice-${tone}`}>
    <AlertCircle size={17} />
    <span>{children}</span>
  </div>;
}

export function EmptyState({ title = 'Nothing here yet', description, icon: Icon = Inbox, action }) {
  return <div className="empty-state">
    <div className="empty-icon">
      <Icon size={25} />
    </div>
    <strong>{title}</strong>
    {description && <p>{description}</p>}
    {action}
  </div>;
}

export function LoadingState({ label = 'Loading your workspace…' }) {
  return <div className="loading-state">
    <LoaderCircle className="spin" size={26} />
    <span>{label}</span>
  </div>;
}

export function Modal({
  open,
  onClose,
  title,
  description,
  children,
  wide = false
}) {
  useEffect(() => {
    if (!open) return;
    const f = e => {
      if (e.key === 'Escape') onClose?.();
    };
    window.addEventListener('keydown', f);
    return () => window.removeEventListener('keydown', f);
  }, [open, onClose]);
  if (!open) return null;
  return <div className="modal-backdrop" onMouseDown={e => {
    if (e.target === e.currentTarget) onClose?.();
  }}>
    <div
      className={`modal ${wide ? 'modal-wide' : ''}`}
      role="dialog"
      aria-modal="true"
      aria-label={title}
    >
      <div className="modal-header">
        <div>
          <h2>{title}</h2>
          {description && <p>{description}</p>}
        </div>
        <button
          className="icon-button"
          type="button"
          onClick={onClose}
          aria-label="Close dialog"
        >
          <X size={20} />
        </button>
      </div>
      <div className="modal-content">{children}</div>
    </div>
  </div>;
}

export function Toggle({ checked, onChange, disabled = false, label }) {
  return <button
    type="button"
    role="switch"
    aria-checked={!!checked}
    aria-label={label || 'Toggle'}
    disabled={disabled}
    onClick={() => onChange(!checked)}
    className={`toggle ${checked ? 'is-on' : ''}`}
  >
    <span />
  </button>;
}

// Retain native table structure and handlers. Add column labels for the
// narrow container layout without measuring the DOM or using a resize listener.
function mapTableNodes(nodes, visit) {
  return Children.map(nodes, (node) => {
    if (!isValidElement(node)) return node;
    if (node.type === Fragment) {
      return cloneElement(node, {}, mapTableNodes(node.props.children, visit));
    }
    return visit(node);
  });
}

function textContent(nodes) {
  return Children.toArray(nodes).map((node) => {
    if (typeof node === 'string' || typeof node === 'number') return String(node);
    if (isValidElement(node)) return textContent(node.props.children);
    return '';
  }).join(' ').trim();
}

export function TableWrap({ children }) {
  const labels = [];
  const sections = Children.toArray(children);

  for (const section of sections) {
    if (!isValidElement(section) || section.type !== 'thead') continue;
    mapTableNodes(section.props.children, (row) => {
      if (row.type !== 'tr') return row;
      mapTableNodes(row.props.children, (cell) => {
        if (cell.type === 'th') {
          const label = cell.props['data-column-label'] || textContent(cell.props.children) || 'Select';
          for (let i = 0; i < (cell.props.colSpan || 1); i += 1) labels.push(label);
        }
        return cell;
      });
      return row;
    });
  }

  const content = mapTableNodes(children, (section) => {
    if (!['thead', 'tbody', 'tfoot'].includes(section.type)) return section;
    return cloneElement(section, { role: 'rowgroup' }, mapTableNodes(section.props.children, (row) => {
      if (row.type !== 'tr') return row;
      let column = 0;
      return cloneElement(row, { role: 'row' }, mapTableNodes(row.props.children, (cell) => {
        if (!['th', 'td'].includes(cell.type)) return cell;
        const label = labels[column] || '';
        const span = cell.props.colSpan || 1;
        column += span;
        return cloneElement(cell, {
          role: cell.type === 'th' ? 'columnheader' : 'cell',
          ...(cell.type === 'td' ? { 'data-cell-label': span > 1 ? '' : label } : {}),
        });
      }));
    }));
  });

  return (
    <div className="table-scroll responsive-table">
      <table className="data-table" role="table">{content}</table>
    </div>
  );
}

export function SearchField({ value, onChange, placeholder = 'Search…' }) {
  return <div className="search-field">
    <Search size={17} />
    <input
      aria-label="Search"
      value={value}
      onChange={e => onChange(e.target.value)}
      placeholder={placeholder}
    />
  </div>;
}

export function Pagination({ page, setPage, total, pageSize = 20 }) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  if (pages < 2) return null;
  return <div className="pagination">
    <span>Page {page} of {pages} · {total} total</span>
    <div>
      <Button
        size="sm"
        variant="outline"
        disabled={page <= 1}
        onClick={() => setPage(page - 1)}
        icon={ChevronLeft}
      >Previous</Button>
      <Button
        size="sm"
        variant="outline"
        disabled={page >= pages}
        onClick={() => setPage(page + 1)}
      >Next <ChevronRight size={15} />
      </Button>
    </div>
  </div>;
}

export function ActionLink({ href, children }) {
  return <a href={href} className="action-link">
    {children}
    <ArrowRight size={15} />
  </a>;
}

export function CopyButton({ value, label = 'Copy link', variant = 'outline' }) {
  return <Button
    variant={variant}
    size="sm"
    icon={Copy}
    onClick={async () => {
      try {
        await navigator.clipboard.writeText(value);
      } catch {
        toastError('Clipboard access is unavailable. Copy the link manually.');
        window.prompt('Copy this link:', value);
      }
    }}
  >{label}</Button>;
}

export function DemoNotice() {
  if (process.env.NEXT_PUBLIC_DEMO_MODE !== 'true') return null;
  return <div className="demo-notice">
    <span className="demo-dot" /> Preview mode — sample local data, not connected to Django. <strong>Set NEXT_PUBLIC_DEMO_MODE=false to connect real APIs.</strong>
  </div>;
}

export function IconInfo({ children }) {
  return <div className="icon-info">
    <Check size={15} />
    {children}
  </div>;
}

export function FormActions({ saving, submit = 'Save changes', cancel }) {
  return <div className="form-actions">
    {cancel && <Button type="button" variant="outline" onClick={cancel}>Cancel</Button>}
    <Button type="submit" loading={saving}>{submit}</Button>
  </div>;
}
