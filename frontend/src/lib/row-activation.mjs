const INTERACTIVE = [
  'a', 'button', 'input', 'select', 'textarea', 'label', 'summary',
  '[role="button"]', '[role="link"]', '[role="switch"]', '[role="checkbox"]',
  '[contenteditable]:not([contenteditable="false"])', '[data-row-ignore]',
  '[data-row-action-ignore]',
].join(', ');

export function shouldIgnoreTableRowActivation(target) {
  return Boolean(target?.closest?.(INTERACTIVE));
}

export function activateTableRow(event, onOpen) {
  if (!event || event.defaultPrevented || event.button !== 0 ||
      event.ctrlKey || event.metaKey || event.shiftKey || event.altKey ||
      shouldIgnoreTableRowActivation(event.target) ||
      event.currentTarget?.ownerDocument?.getSelection?.()?.toString()) return;
  onOpen?.();
}

export function handleTableRowKeyDown(event, onOpen) {
  if (!event || event.defaultPrevented || event.target !== event.currentTarget ||
      event.repeat || !['Enter', ' '].includes(event.key)) return;
  event.preventDefault();
  onOpen?.();
}

export function rowActivationProps(onOpen, label) {
  if (!onOpen) return {};
  return {
    'data-clickable-row': 'true',
    tabIndex: 0,
    'aria-label': label,
    onClick: (event) => activateTableRow(event, onOpen),
    onKeyDown: (event) => handleTableRowKeyDown(event, onOpen),
  };
}
