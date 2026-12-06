import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const source = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');

test('public sample routes are excluded from production by default', () => {
  const layout = source('src/app/preview/layout.jsx');
  assert.match(layout, /process\.env\.NODE_ENV === 'production'/);
  assert.match(layout, /process\.env\.QUEUEBEE_ENABLE_PUBLIC_PREVIEWS !== 'true'/);
  assert.match(layout, /notFound\(\)/);
  assert.match(layout, /index: false, follow: false/);
  assert.match(layout, /dynamic = 'force-dynamic'/);
  assert.doesNotMatch(layout, /NEXT_PUBLIC_|use client/);
});

test('branch management tabs defer loading until needed', () => {
  const workspace = source('src/components/branch-workspace.jsx');
  for (const [name, file] of [
    ['ServicesWorkspace', 'services-workspace'],
    ['CountersWorkspace', 'counters-workspace'],
    ['TeamWorkspace', 'team-workspace'],
  ]) {
    assert.ok(workspace.includes(`const ${name} = dynamic(() => import('./${file}'));`));
    assert.doesNotMatch(workspace, new RegExp(`import ${name} from`));
  }
  assert.match(workspace, /role === 'OWNER' && can\('queue', 'view'\)/);
});
