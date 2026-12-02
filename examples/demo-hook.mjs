// Replay a recorded-shape payload through the real export hook and print what
// it captures. No account, no network, no browser.
//
//   node examples/demo-hook.mjs
//
// The hook source is read out of skills/x-migrate/scripts/xm.py, so this exercises the
// code that actually ships.

import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const XM = path.join(HERE, '..', 'skills', 'x-migrate', 'scripts', 'xm.py');

const src = fs.readFileSync(XM, 'utf8');
const hook = src.match(/^HOOK = r"""([\s\S]*?)"""$/m)[1];

// The shape X returned on 2026-12-01: snake_case user_results, counts outside
// core, no legacy block on users.
const handles = ['alpha_account', 'bravo_account', 'charlie_x', 'delta_dev', 'echo_ops'];
const payload = JSON.stringify({
  data: { user: { result: { timeline: { timeline: { instructions: [
    { type: 'TimelineClearCache' },
    { type: 'TimelineAddEntries', entries: handles.map((h, i) => ({
      entryId: `user-${1000 + i}`,
      content: { __typename: 'TimelineTimelineItem', itemContent: {
        __typename: 'TimelineUser', itemType: 'TimelineUser', userDisplayType: 'User',
        user_results: { result: {
          __typename: 'User', rest_id: String(1000 + i),
          core: { screen_name: h, name: h.toUpperCase() },
          relationship_counts: { followers: 17224 - i * 1371, following: 5 },
          privacy: { protected: false }, verification: { verified: false },
          is_blue_verified: true,
        } },
      } },
    })) },
  ] } } } } },
});

const win = { fetch: async () => ({ clone: () => ({ text: async () => payload }) }) };
class FakeXHR { open() {} send() {} addEventListener() {} }
const ctx = vm.createContext({ window: win, XMLHttpRequest: FakeXHR });
vm.runInContext(hook, ctx);

await win.fetch('https://x.com/i/api/graphql/abc/Following');
await new Promise((r) => setTimeout(r, 0));

const users = Object.values(win.__xmUsers || {});
console.log(`[hook] captured ${users.length} accounts from ${win.__xmEntries} timeline entries`);
console.log('[hook] endpoints seen:', (win.__xmUrls || []).join(', '));
for (const u of users) {
  console.log(`[hook]   @${u.username.padEnd(16)} followers=${String(u.followers).padEnd(7)} verified=${u.verified} protected=${u.protected}`);
}
