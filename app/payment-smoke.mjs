// Run inside the same disposable, offline Chrome profile as smoke-test.mjs.
import { readFileSync } from 'node:fs';

const examples = new URL('../signing-core/crates/clearsign-api/examples/', import.meta.url);
const plan = readFileSync(new URL('payments.json', examples), 'utf8');
const record = readFileSync(new URL('safe-250.json', examples), 'utf8');

// This function is evaluated in Chrome. Only user-facing controls and the
// desktop test double below are accessible, not the page's module bindings.
async function exercise(plan, record, desktop) {
  const checks = [];
  const check = (name, pass) => checks.push([name, Boolean(pass)]);
  const $ = id => document.getElementById(id);
  const find = selector => $('out').querySelector(selector);
  const text = () => $('out').innerText;
  const hash = () => find('.hash')?.textContent.replace(/\s/g, '');
  const tick = () => new Promise(resolve => setTimeout(resolve, 10));
  const waitFor = async predicate => {
    for (let i = 0; i < 200 && !predicate(); i++) await tick();
    if (!predicate()) throw new Error('Timed out waiting for ' + predicate);
  };
  const edit = (id, value) => {
    $(id).value = value;
    $(id).dispatchEvent(new Event('input', { bubbles: true }));
  };
  const file = (id, value, drop = false) => {
    const data = new DataTransfer();
    for (const item of [value].flat()) data.items.add(item);
    if (drop) {
      $(id).dispatchEvent(new DragEvent('drop', { dataTransfer: data, cancelable: true }));
    } else {
      const picker = $(id + '-file');
      picker.files = data.files;
      picker.dispatchEvent(new Event('change'));
    }
  };
  const compare = async () => { $('review').click(); await tick(); };
  const shortcut = (metaKey = false) => document.dispatchEvent(new KeyboardEvent('keydown', {
    key: 'Enter', ctrlKey: !metaKey, metaKey, bubbles: true, cancelable: true,
  }));
  const cleared = () => !text() && !hash() && $('record').hidden && !$('domain-note').textContent;
  const refused = () => find('.refused') && !find('.payment-summary') && !hash() && $('record').hidden;
  const issue = id => $(id + '-issue');
  const keep = id => issue(id).querySelector('button').click();
  const walletChecks = async (scope, confirmed, expectedStop, caution = false) => {
    const computed = hash();
    const different = computed.slice(0, -1) + (computed.endsWith('0') ? '1' : '0');
    const source = confirmed ? 'hash in the Safe record matches' : 'Safe record supplied no hash';
    let copied;
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true, value: { writeText: async value => { copied = value; } },
    });
    try {
      for (const [description, value, status, note] of [
        ['new review', '', 'UNENTERED', 'Compare the full hash'],
        ['prefix alone', '0x', 'INCOMPLETE', 'Incomplete'],
        ['invalid digit', '0x' + 'g'.repeat(64), 'INCOMPLETE', 'Incomplete'],
        ['different digit', different, 'MISMATCH', 'Stop. Do not sign.'],
        ['cleared', '  ', 'UNENTERED', 'Compare the full hash'],
        ['bare uppercase', '  ' + computed.slice(2).toUpperCase() + '  ', 'MATCH', 'All warnings still apply'],
        ['full hash', computed, 'MATCH', 'All warnings still apply'],
      ]) {
        if (value) edit('compare-hash', value);
        copied = undefined;
        $('record').click();
        await tick();
        const problem = status === 'MISMATCH' || status === 'INCOMPLETE';
        const stop = status === 'MISMATCH' ? 'Wallet hash mismatch · Do not sign'
          : status === 'INCOMPLETE' ? 'Incomplete wallet hash · Do not sign' : expectedStop;
        const summary = find('.payment-summary');
        const held = status === 'MATCH' && (Boolean(stop) || caution);
        check(scope + ' wallet ' + status + ' agrees on screen and in the copy (' + description + ')',
          $('wallet-status').textContent.includes(note) && text().includes(source)
          && copied?.startsWith('Taldoko review — ')
          && copied.includes('Wallet display comparison (manual): ' + status)
          && copied.includes(source) && copied.includes(computed)
          && Boolean(find('.cmp-bad')) === problem
          && Boolean(find('.cmp-hold')) === held
          && Boolean(find('.cmp-ok')) === (status === 'MATCH' && !held)
          && (!problem || copied.includes(status + ' — Stop. Do not sign.'))
          && (!(problem || (status === 'MATCH' && stop)) || $('wallet-status').textContent.includes('Do not sign'))
          && (stop ? copied.split('\n')[1] === stop : !copied.split('\n')[1].includes('Do not sign'))
          && (!summary || (stop ? stopFirst(stop, copied) : !summary.querySelector('.payment-stop')))
          && !copied.includes(different) && !copied.includes('g'.repeat(64))
          && !copied.includes('  ' + computed.slice(2).toUpperCase() + '  '));
      }
    } finally {
      delete navigator.clipboard;
    }
    return copied;
  };
  const stopFirst = (message, copy) => {
    const summary = find('.payment-summary[role="status"]');
    return summary?.firstElementChild?.textContent === message
      && summary.firstElementChild.offsetHeight > 0
      && summary.querySelector('h3') === summary.firstElementChild.nextElementSibling
      && copy.split('\n')[1] === message;
  };
  const list = 'payment-plan';
  const proposal = 'payment-record';
  const expectedHash = JSON.parse(record).safeTxHash;
  const historyBefore = localStorage.getItem('clearsign.history.v1');
  check('payment comparison is opt-in', $('pane-payments').hidden && $('tab-payments').getAttribute('aria-selected') === 'false');
  $('tab-payments').click();
  check('switching modes drops the old result and starts empty', cleared() && !$(list).value && !$(proposal).value);
  check('payment guidance covers the ordered fields and limits of a match',
    $('payment-help').offsetHeight > 0 && /in order.*recipient.*token address.*raw amount/s.test($('payment-help').innerText)
    && $('payment-help').innerText.includes('cannot tell you what the contract will do'));

  if (desktop) {
    const exact = ' \r\n' + plan.replaceAll('\n', '\r\n') + ' ';
    file(list, new File([exact], 'plan.json'));
    file(proposal, new File([record], 'record.json'), true);
    await waitFor(() => !$('review').disabled);
    const broken = new File(['{}'], 'unreadable.json');
    broken.arrayBuffer = async () => { throw new Error('synthetic read failure'); };
    file(list, broken);
    await waitFor(() => !issue(list).hidden);
    $('load-example').click();
    check('a failed import cannot be replaced by the demo', $('load-example').disabled && !issue(list).hidden);
    shortcut();
    shortcut(true);
    await compare();
    check('a failed read cannot submit the retained file via button or either shortcut',
      !window.calls.length && cleared() && $('review').disabled && $('plan-source').textContent.includes('plan.json'));
    keep(list);
    check('keeping a draft only enables review and returns focus', document.activeElement === $(list)
      && !window.calls.length && !$('review').disabled && cleared());
    await compare();
    const first = window.calls[0];
    check('desktop receives both original files including CRLF after recovery', first?.plan === exact && first.record === record);
    edit(list, plan);
    first.resolve(window.reply);
    await tick();
    check('late native reply cannot restore an edited result', cleared());
    await compare();
    window.calls[1].resolve(window.reply);
    await tick();
    check('desktop renders complete values, CRITICAL and acknowledgements as text',
      text().includes('CRITICAL') && text().includes('1:TEST_CRITICAL') && hash() === expectedHash
      && text().includes('<b>text</b>') && !find('b') && text().includes('18446744073709551615'));
    const copied = await walletChecks('desktop', true, 'CRITICAL · Do not sign');
    check('a manual match retains the desktop critical warning', copied.includes('1:TEST_CRITICAL'));
    check('a critical finding leads on screen and in the copy', stopFirst('CRITICAL · Do not sign', copied));
    const reply = async (severity, changes) => {
      await compare();
      window.calls.at(-1).resolve({
        ...window.reply, changes,
        candidate: { ...window.reply.candidate, severity, findings: [], mustAcknowledge: [] },
      });
      await tick();
    };
    await reply('critical', []);
    check('matching rows cannot remove a critical stop', text().includes('No differences')
      && stopFirst('CRITICAL · Do not sign', await walletChecks('critical match', true, 'CRITICAL · Do not sign')));
    await reply('clear', window.reply.changes);
    check('a difference alone is enough to stop', stopFirst('Do not sign · Check the differences',
      await walletChecks('difference alone', true, 'Do not sign · Check the differences')));
    await reply('clear', []);
    const clean = await walletChecks('matched without findings', true, '');
    check('an unflagged match has no stale stop or authority to sign',
      !find('.payment-stop') && !clean.includes('Do not sign') && clean.includes('Agreement cannot authorize signing')
      && find('.payment-summary').firstElementChild.textContent.includes('No differences'));
    await reply('warning', []);
    await walletChecks('warning alone', true, '', true);
    await reply('unknown', []);
    check('an unknown candidate severity cannot return a match', refused());
    await compare();
    $('tab-paste').click();
    window.calls.at(-1).resolve(window.reply);
    await tick();
    check('leaving payment mode discards a pending comparison and both files',
      cleared() && !$(list).value && !$(proposal).value);
    return checks;
  }

  await compare();
  check('missing inputs refuse without exposing a result', refused());
  $('load-example').click();
  await waitFor(() => !!find('.payment-summary'));
  const normal = value => value.replaceAll('\r\n', '\n');
  const values = [...$('out').querySelectorAll('.payment-diff dd')].map(n => n.textContent.toLowerCase());
  const recipient = JSON.parse(plan).payments[0].recipient;
  const changed = recipient.slice(0, -1) + '7';
  const editedHash = '0x9e7bee87533b96f73e98d156bc8c4a0c9a9c7164358069de7d2ea664b400e694';
  const changedRecord = JSON.parse(record);
  changedRecord.data = changedRecord.data.replace(recipient.slice(2), changed.slice(2));
  delete changedRecord.safeTxHash;
  check('ENS demo changes one proposal digit and omits the obsolete hash',
    $(list).value === normal(plan) && $(proposal).value === JSON.stringify(changedRecord, null, 2)
    && $('toggle-recipient').textContent === 'Original batch');
  check('the one complete recipient difference is oriented list to proposal',
    values.length === 2 && values[0] === recipient && values[1] === changed
    && text().includes('Payment 1 · recipient') && text().includes('1 difference'));
  check('the candidate hash, four rows, BLIND and acknowledgement survive the difference',
    hash() === editedHash && text().includes('BLIND') && text().includes('1:SELECTOR_IS_NOT_BEHAVIOUR')
    && $('out').querySelectorAll('.payment-rows li').length === 4);
  const copied = await walletChecks('payments', false, 'BLIND · Do not sign');
  check('a matching hash cannot clear a BLIND warning',
    !!find('.cmp-hold') && !find('.cmp-ok') && $('wallet-status').textContent.includes('Hash matches. Do not sign.'));
  check('the changed proposal leads with a stop in the live summary and copy',
    stopFirst('BLIND · Do not sign', copied) && copied.includes('Verdict: BLIND · Do not sign'));
  check('copied report includes the demo, difference, hash and warning',
    copied?.includes('ENS demo') && copied.includes(editedHash) && !copied.includes(expectedHash)
    && copied.toLowerCase().includes(changed)
    && copied.toLowerCase().includes(recipient) && copied.includes('1:SELECTOR_IS_NOT_BEHAVIOUR'));
  $('toggle-recipient').click();
  await tick();
  check('the original batch keeps the BLIND finding and restores the public hash',
    $(list).value === normal(plan) && $(proposal).value === normal(record)
    && text().includes('hash in the Safe record matches') && $('toggle-recipient').textContent === 'Changed recipient' &&
    text().includes('No differences') && !find('.payment-diff') && text().includes('BLIND')
    && hash() === expectedHash && !find('.cmp-ok, .cmp-bad, .cmp-hold') && !$('compare-hash').value);

  const originalCopy = await walletChecks('original batch', true, 'BLIND · Do not sign');
  check('even a matching wallet hash and payment list lead with a stop in both places',
    stopFirst('BLIND · Do not sign', originalCopy) && originalCopy.includes('Verdict: BLIND · Do not sign')
    && originalCopy.includes('No differences in the payment list'));
  $('toggle-recipient').click();
  await tick();
  check('switching back to the demo removes the original hash confirmation',
    hash() === editedHash && text().includes('Safe record supplied no hash')
    && !text().includes('hash in the Safe record matches') && !$('compare-hash').value);
  edit(proposal, JSON.stringify({ ...changedRecord, safeTxHash: expectedHash }));
  await compare();
  check('the public hash is refused on the test copy', refused());
  edit(proposal, record);
  edit(list, plan.replace(recipient, changed));
  $('load-example').click();
  await compare();
  const reversed = [...$('out').querySelectorAll('.payment-diff dd')].map(n => n.textContent.toLowerCase());
  check('the demo cannot replace edited files, a list edit reverses the difference without changing the proposal hash',
    $('load-example').disabled && $('payment-demo').hidden && hash() === expectedHash
    && reversed.length === 2 && reversed[0] === changed && reversed[1] === recipient);

  const shorter = JSON.parse(plan);
  shorter.payments.pop();
  edit(list, JSON.stringify(shorter));
  await compare();
  check('missing rows show absent on the list side of all three fields',
    $('out').querySelectorAll('.payment-diff li').length === 3
    && [...$('out').querySelectorAll('.payment-diff dd:first-of-type')].every(cell => cell.textContent === 'absent')
    && text().includes('Payment 4 · amount'));
  edit(list, plan.replace('{', '{"chainId":1,'));
  check('editing the list invalidates the comparison', cleared());
  await compare();
  check('duplicate keys reach the Rust reader', refused() && /duplicate/i.test(text()));
  file(list, new File([plan.replace('{', '{"chainId":1,')], 'duplicate.json'));
  await waitFor(() => !$('review').disabled);
  await compare();
  check('file import also preserves duplicate keys for Rust to refuse', refused() && /duplicate/i.test(text()));
  edit(list, plan.replace('{', '{"<b>text</b>":1,'));
  await compare();
  check('refusal text stays inert', refused() && text().includes('<b>text</b>') && !find('b'));
  edit(list, plan.replace('5500000000', '5500000001').replace(recipient, changed));
  await compare();
  check('all changed fields and raw values are visible', $('out').querySelectorAll('.payment-diff li').length === 2
    && text().includes('5500000001') && text().includes('5500000000'));
  edit(proposal, record.replace(expectedHash, '0x' + '0'.repeat(64)));
  check('editing the proposal invalidates the comparison', cleared());
  await compare();
  check('inconsistent hash refuses without a stale comparison', refused());
  edit(list, plan.replace('"chainId": 1', '"chainId": 10'));
  edit(proposal, record.replace('{', '{"chainId":1,'));
  await compare();
  check('a chain conflict refuses', refused() && /chain/i.test(text()));

  const direct = JSON.parse(record);
  const one = JSON.parse(plan);
  one.executor = 'direct';
  one.payments.length = 1;
  delete direct.safeTxHash;
  direct.operation = 0;
  direct.to = one.payments[0].token;
  direct.data = '0x' + direct.data.match(/a9059cbb[0-9a-f]{128}/)[0];
  const large = '18446744073709551615';
  const largePlan = JSON.stringify(one).replace('"chainId":1', '"chainId":' + large);
  file(list, new File([largePlan], 'large-chain.json'));
  edit(proposal, JSON.stringify(direct));
  await waitFor(() => !$('review').disabled);
  await compare();
  const directHash = hash();
  check('file import preserves the full u64 chain ID and identifies an absent hash',
    $(list).value === largePlan && find('.payment-summary')?.textContent.includes(large)
    && !!directHash && text().includes('Computed only'));
  await walletChecks('no proposal hash', false, 'BLIND · Do not sign');

  const previous = [$(list).value, $(proposal).value];
  for (const [id, max] of [[list, 32768], [proposal, 1048576]]) {
    let read = false;
    const largeFile = new File([' '.repeat(max + 1)], 'large.json');
    largeFile.arrayBuffer = () => { read = true; };
    file(id, largeFile, true);
    check(id + ' rejects oversized files before reading and preserves both drafts',
      !read && cleared() && !issue(id).hidden && $('review').disabled
      && $(list).value === previous[0] && $(proposal).value === previous[1]);
  }
  keep(proposal);
  shortcut();
  check('resolving the proposal alone leaves the list blocked',
    issue(proposal).hidden && !issue(list).hidden && $('review').disabled && cleared());
  edit(proposal, previous[1] + ' ');
  check('editing the other field cannot clear an import error', !issue(list).hidden && $('review').disabled);
  file(list, new File([new Uint8Array([255])], 'invalid.json'));
  await waitFor(() => !issue(list).hidden);
  check('invalid UTF-8 cannot replace the prior list', issue(list).innerText.includes('UTF-8')
    && $(list).value === previous[0] && cleared() && $('review').disabled);
  edit(list, previous[0] + ' ');
  check('a direct edit resolves only its own field', issue(list).hidden && !$('review').disabled && cleared());
  await compare();
  check('edited inputs can be reviewed again', hash() === directHash);
  for (const [invalid, reason] of [[' ', 'empty'], ['{', 'invalid JSON'], ['[]', 'JSON object']]) {
    file(list, new File([invalid], 'bad.json'));
    await waitFor(() => !issue(list).hidden);
    check('file rejection preserves the draft and explains ' + reason,
      cleared() && issue(list).innerText.includes(reason) && $(list).value === previous[0] + ' ' && $('review').disabled);
  }
  file(proposal, [new File(['{}'], 'one.json'), new File(['{}'], 'two.json')], true);
  check('multiple dropped files preserve the proposal', !issue(proposal).hidden
    && issue(proposal).innerText.includes('one file') && $(proposal).value === previous[1] + ' ');
  file(list, new File([plan], 'list.json'));
  await waitFor(() => $('plan-source').textContent.includes('list.json'));
  check('successful import leaves the other error actionable', issue(list).hidden
    && !issue(proposal).hidden && $('review').disabled && cleared());
  const replacement = new File([record], 'proposal.json');
  let complete;
  replacement.arrayBuffer = () => new Promise(resolve => { complete = resolve; });
  file(proposal, replacement, true);
  file(list, new File([plan], 'other.json'));
  await waitFor(() => $('plan-source').textContent.includes('other.json'));
  check('a pending proposal still blocks review after a new list arrives', $('review').disabled && cleared());
  complete(new TextEncoder().encode(record).buffer);
  await waitFor(() => !$('review').disabled);
  await compare();
  check('concurrent picker and drop reads compare the two files', hash() === expectedHash && text().includes('No differences'));
  let rejectOld;
  const slow = new File(['{}'], 'slow.json');
  slow.arrayBuffer = () => new Promise((_, reject) => { rejectOld = reject; });
  file(list, slow);
  shortcut(true);
  check('pending imports clear the old report and block the shortcut', $('review').disabled && cleared());
  file(list, new File([plan], 'new.json'));
  await waitFor(() => !$('review').disabled);
  await compare();
  rejectOld(new Error('late failure'));
  await tick();
  check('a stale failure cannot block or erase a newer review',
    issue(list).hidden && !$('review').disabled && hash() === expectedHash);
  edit(list, plan + 'é'.repeat(16384));
  await compare();
  check('paste limits count bytes before comparison', refused() && text().includes('32 KiB'));
  let finish;
  const delayed = new File(['{}'], 'delayed.json');
  delayed.arrayBuffer = () => new Promise(resolve => { finish = resolve; });
  file(proposal, delayed, true);
  $('clear').click();
  finish(new TextEncoder().encode(record).buffer);
  await tick();
  check('clear cancels delayed imports', !$(list).value && !$(proposal).value && cleared() && !$('review').disabled);
  file(list, new File([''], 'empty.json'));
  await waitFor(() => !issue(list).hidden);
  check('an empty field offers no nonexistent draft', issue(list).querySelector('button').hidden && $('review').disabled);
  check('no payment input or report entered history', localStorage.getItem('clearsign.history.v1') === historyBefore);
  $('tab-paste').click();
  check('leaving payments clears unresolved imports', issue(list).hidden && !$('review').disabled);
  edit('json', JSON.stringify(direct));
  edit('chain', large);
  edit('version', '3');
  await compare();
  check('single review preserves the same full-width chain and hash', !!directHash && hash() === directHash);
  const historySize = $('history').childElementCount;
  edit('version', '1');
  $('history').querySelector('button').click();
  await waitFor(() => hash() === directHash);
  check('reopening a review restores the version and exact chain without duplicating it',
    $('version').value === '3' && $('chain').value === large
    && $('history').childElementCount === historySize);
  const prior = $('json').value;
  file('json', new File([new Uint8Array([255])], 'bad.json'), true);
  await waitFor(() => !issue('json').hidden);
  edit('chain', large);
  shortcut(true);
  check('single-record drop keeps the draft and requires resolution after a settings edit',
    $('json').value === prior && issue('json').innerText.includes('UTF-8') && $('review').disabled && cleared());
  keep('json');
  check('keeping the single record does not run it', !$('review').disabled && cleared());
  file('json', new File([prior], 'retry.json'), true);
  await waitFor(() => hash() === directHash);
  check('a valid single-record retry reviews the replacement', issue('json').hidden && !$('review').disabled);
  $('load-example').click();
  await tick();
  check('single-record Bybit review remains available', /do not sign/i.test(text())
    && text().includes('SAFE_DELEGATECALL') && !find('.payment-summary'));
  const single = await walletChecks('single record', true, 'CRITICAL · Do not sign');
  check('single-record copy retains the original warning', single.includes('SAFE_DELEGATECALL'));
  check('the copied sample identifies itself', single.includes('Example · Bybit, 21 February 2025'));
  const example = $('history').querySelector('button');
  check('the example is named in history', example.textContent.includes('Bybit example'));
  example.click();
  await waitFor(() => !!find('.example-flag'));
  check('the reopened sample stays labelled', text().includes('Bybit') && text().includes('SAFE_DELEGATECALL'));
  return checks;
}

async function checkLayout({ check, evaluate, send }) {
  const resize = (width, height) => send('Emulation.setDeviceMetricsOverride', {
    width, height, mobile: false, deviceScaleFactor: 1,
  });
  const press = async (key, windowsVirtualKeyCode, modifiers = 0) => {
    for (const type of ['keyDown', 'keyUp']) {
      // Chrome emits the Enter keypress that activates a focused button
      // only when the unmodified keydown carries its text.
      const text = type === 'keyDown' && key === 'Enter' && !modifiers ? '\r' : '';
      await send('Input.dispatchKeyEvent', { type, key, windowsVirtualKeyCode, modifiers, text });
    }
  };
  const waitFor = async expression => {
    for (let i = 0; i < 80; i++) {
      if (await evaluate(expression)) return true;
      await new Promise(resolve => setTimeout(resolve, 25));
    }
    return false;
  };
  // Clicking a clipped button can scroll it into view and conceal the bug.
  // Wheel over the column header and hit-test both ends of each control.
  const checkScroll = async (label, last) => {
    // Font metrics and wrapping change the distance to the final entry.
    // Measure the whole range but still require an actual wheel event to
    // reach it. Overflow hidden, clipped panels and covered buttons fail.
    const distance = await evaluate(`(() => {
      window.scrollTo(0, 0);
      const column = document.querySelector('.left');
      column.scrollTop = 0;
      return column.scrollHeight - column.clientHeight;
    })()`);
    await send('Input.dispatchMouseEvent', { type: 'mouseWheel', x: 45, y: 140, deltaX: 0, deltaY: distance });
    check(label, distance > 0 && await waitFor(`document.querySelector('.left').scrollTop > 0
      && Math.abs(document.querySelector('.left').scrollTop - ${distance}) <= 1
      && ['#review', '#clear', '${last}'].every(selector => {
        const node = document.querySelector(selector);
        if (!node) return false;
        const r = node.getBoundingClientRect();
        return [r.top + 1, r.bottom - 1].every(y =>
          node.contains(document.elementFromPoint(r.left + r.width / 2, y)));
      })`));
  };

  await resize(1180, 900);
  check('Auto from hash still selects version zero', await evaluate(
    `document.querySelector('#version option[value="0"]:checked')?.text === 'Auto from hash'`));
  await evaluate("document.getElementById('forget').click(); document.getElementById('json').focus()");
  for (let i = 0; i < 7; i++) await press('Enter', 13, 2); // Ctrl+Enter
  await checkScroll('seven reviews leave actions and the oldest entry reachable', '#history li:nth-child(7) button');
  check('single reviews stay in this window without a new persistent history', await evaluate(
    "localStorage.getItem('clearsign.history.v1') === null"));
  await evaluate("document.getElementById('forget').click(); document.getElementById('load-example').click()");
  await resize(1024, 600);
  await checkScroll('short windows can scroll to Review, Clear and history', '#history button');
  await evaluate("document.getElementById('tab-payments').click(); document.getElementById('load-example').click()");
  await checkScroll('short windows can scroll to Compare, Clear and the privacy notice', '#payment-privacy');
  await evaluate("document.getElementById('tab-payments').focus()");
  const activeTab = (focus, selected) => evaluate(`(() => {
    const tab = document.activeElement;
    const current = document.querySelector('.tabs [aria-selected=true]');
    return tab.id === 'tab-${focus}' && current?.id === 'tab-${selected}'
      && document.querySelectorAll('.tabs [tabindex="0"]').length === 1 && tab.tabIndex === 0
      && [...document.querySelectorAll('.tabs [role=tab]')].every(t => {
        const panel = document.getElementById(t.getAttribute('aria-controls'));
        return panel.getAttribute('role') === 'tabpanel' && panel.getAttribute('aria-labelledby') === t.id
          && panel.hidden === (t !== current);
      });
  })()`);
  await press('ArrowRight', 39);
  check('arrows wrap focus without activating a different review tab', await activeTab('fetch', 'payments'));
  await press('End', 35);
  await press('ArrowLeft', 37);
  check('keyboard navigation preserves the reviewed payment pair',
    await activeTab('paste', 'payments') && await evaluate(
      "!!document.getElementById('payment-plan').value && !!document.querySelector('.payment-summary')"));
  await press('Home', 36);
  await press('ArrowLeft', 37);
  await press('Enter', 13);
  check('reselecting the active tab keeps the visible review', await activeTab('payments', 'payments')
    && await evaluate("!!document.querySelector('.payment-summary')"));
  await evaluate("window.scrollTo(0, document.documentElement.scrollHeight)");
  check('a long report can scroll its title above the window', await waitFor(
    "document.getElementById('result-title').getBoundingClientRect().top < 0"));
  await press('Enter', 13, 2);
  check('a fresh desktop comparison brings the offscreen verdict back into view', await waitFor(`
    document.activeElement.id === 'result-title'
      && document.activeElement.getBoundingClientRect().top >= 0
      && document.querySelector('.payment-summary')?.getBoundingClientRect().top < innerHeight`));
  for (const width of [1180, 375, 320, 280, 265]) {
    await resize(width, 900);
    const layout = await evaluate(`(() => {
      const badge = document.querySelector('#out .verdict .mark');
      const fields = document.querySelectorAll('.payment-diff dd, .hash, .findings, .ackbox');
      const input = document.getElementById('compare-hash');
      const style = getComputedStyle(input);
      const pen = document.createElement('canvas').getContext('2d');
      pen.font = style.font;
      const prompt = Math.ceil(pen.measureText(input.placeholder).width);
      const space = input.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
      return {
        warning: badge?.textContent === 'BLIND' && badge.offsetWidth > 0,
        fullValues: fields.length >= 5 && [...fields].every(node => node.scrollWidth <= node.clientWidth + 1),
        groups: [...document.querySelectorAll('.hash .g')].every(node => node.getClientRects().length === 1),
        page: document.documentElement.scrollWidth <= innerWidth,
        wallet: input.placeholder.length > 0 && prompt <= space && input.getBoundingClientRect().right <= innerWidth,
        prompt, space,
      };
    })()`);
    const fits = layout.warning && layout.fullValues && layout.groups && layout.page && layout.wallet;
    if (!fits) console.error('Payment layout at ' + width + 'px', layout);
    check('payment warning, full values and wallet prompt fit at ' + width + 'px', fits);
  }
  // On macOS a 360px outer window left 328px for the WebView.
  for (const [width, height] of [[720, 600], [360, 360], [360, 328]]) {
    const size = width + ' × ' + height;
    await resize(width, height);
    // Start the next size with a clean draft after the failed import.
    if (width === 360) {
      await evaluate("document.getElementById('clear').click(); document.getElementById('load-example').click()");
      check('the demo reopens at ' + size, await waitFor("!!document.querySelector('.payment-summary')"));
    }
    await evaluate("document.getElementById('payment-plan').focus()");
    await press('Enter', 13, 2);
    check('a keyboard review focuses the stacked result heading at ' + size, await waitFor(`
      document.activeElement.id === 'result-title' && document.activeElement.tabIndex === -1
        && document.activeElement.getBoundingClientRect().top >= 0
        && document.querySelector('.payment-summary')?.getBoundingClientRect().bottom <= innerHeight`));
    await press('Tab', 9);
    check('Tab continues to Copy record at ' + size, await evaluate("document.activeElement.id === 'record'"));
    const inView = await evaluate(`(() => {
      const input = document.getElementById('compare-hash');
      input.focus();
      input.scrollIntoView({block: 'end'});
      input.value = '0x' + '0'.repeat(64);
      input.dispatchEvent(new Event('input'));
      const note = document.getElementById('wallet-status');
      return document.activeElement === input && input.getBoundingClientRect().top >= 0
        && note.textContent.includes('Do not sign') && note.getBoundingClientRect().bottom <= innerHeight;
    })()`);
    check('the focused wallet field and mismatch fit ' + size, inView);
    const recovery = await evaluate(`(() => {
      const area = document.getElementById('payment-plan');
      const draft = area.value;
      const data = new DataTransfer();
      data.items.add(new File([' '.repeat(32769)], 'oversized.json'));
      area.dispatchEvent(new DragEvent('drop', { dataTransfer: data, cancelable: true }));
      const issue = document.getElementById('payment-plan-issue');
      const action = issue.querySelector('button');
      return area.value === draft && !!draft && issue.innerText.includes('32 KiB') && action.offsetWidth > 0
        && issue.getBoundingClientRect().top >= 0 && action.getBoundingClientRect().bottom <= innerHeight;
    })()`);
    check('the import reason and recovery action are in view at ' + size, recovery);
    await press('Enter', 13, 2);
    check('a blocked shortcut returns to the unresolved input at ' + size, await evaluate(
      "document.activeElement.id === 'payment-plan' && !document.querySelector('.payment-summary')"));
  }
  await evaluate("document.getElementById('tab-payments').focus()");
  await press('ArrowLeft', 37);
  await press('Enter', 13);
  check('explicit tab activation leaves Payments and clears its inputs', await activeTab('paste', 'paste')
    && await evaluate("!document.getElementById('payment-plan').value && !document.getElementById('payment-record').value"));
  // At large type the comparison can fill the viewport before the main warning.
  // Measure the visible area at the equivalent of 200% zoom in a small window.
  await resize(360, 300);
  await evaluate(`(() => {
    const style = document.createElement('style');
    style.id = 'test-large-type';
    style.textContent = 'body * { font-size: max(24px, 1em) !important; }';
    document.head.append(style);
    document.getElementById('load-example').click();
  })()`);
  const visibleHeading = text => waitFor(`(() => {
    const cue = document.querySelector('#result-title .result-risk');
    const rect = cue?.getBoundingClientRect();
    return cue?.textContent.includes('${text}') && rect.top >= 0 && rect.bottom <= innerHeight;
  })()`);
  check('large text keeps the example warning visible', await visibleHeading('DO NOT SIGN'));
  await evaluate("document.getElementById('tab-payments').click(); document.getElementById('load-example').click()");
  check('large text keeps BLIND above a changed proposal', await visibleHeading('BLIND'));
  await evaluate("document.getElementById('toggle-recipient').click()");
  check('matching rows cannot displace BLIND at large text',
    await waitFor("document.querySelector('.payment-summary')?.textContent.includes('No differences')")
      && await visibleHeading('BLIND'));
  await resize(1180, 900);
  check('the ordinary heading returns when the warning fits', await waitFor(`
    document.getElementById('result-title').textContent === 'Payment comparison'
      && document.querySelector('#out .verdict .mark')?.textContent === 'BLIND'`));
  await resize(360, 300);
  check('the warning returns as the viewport shrinks', await visibleHeading('BLIND'));
  await evaluate("document.getElementById('payment-plan').dispatchEvent(new Event('input'))");
  check('edits remove both the old warning heading and the result', await evaluate(`
    document.getElementById('result-title').textContent === 'Payment comparison'
      && !document.querySelector('#out .verdict')`));
  await evaluate("document.getElementById('test-large-type').remove()");
  await send('Emulation.clearDeviceMetricsOverride');
}

// The native command has Rust tests. Drive the generated desktop page with
// delayed IPC responses to exercise races that synchronous Wasm cannot model.
function desktopBridge(hash) {
  window.calls = [];
  window.reply = {
    ok: true, chainId: '18446744073709551615', payments: [],
    changes: [{ field: 'Test', before: '<b>text</b>', after: 'absent' }],
    candidate: {
      ok: true, severity: 'critical', hash, hashConfirmed: true, chainBound: true, domain: 'v1.3.0',
      sections: [], findings: [{ severity: 'CRITICAL', code: 'TEST_CRITICAL', message: 'Test finding' }],
      mustAcknowledge: [{ number: 1, code: 'TEST_CRITICAL' }],
    },
  };
  window.__TAURI__ = { core: { invoke: async (name, args) => {
    if (name === 'build_info') return { name: 'bridge', version: 'test' };
    if (name === 'review_transaction') return { ok: false, message: 'single' };
    if (name !== 'check_payments') throw new Error('Unexpected command ' + name);
    return new Promise(resolve => window.calls.push({ ...args, resolve }));
  } } };
}

export async function paymentSmoke({ check, evaluate, send }) {
  for (const desktop of [false, true]) {
    console.log(desktop ? 'desktop payment UI with delayed test bridge:' : 'standalone payment review:');
    if (desktop) {
      await send('Page.addScriptToEvaluateOnNewDocument', {
        source: '(' + desktopBridge + ')(' + JSON.stringify(JSON.parse(record).safeTxHash) + ')',
      });
      await send('Page.navigate', { url: new URL('../desktop/src/index.html', import.meta.url).href });
      for (let i = 0; i < 100; i++) {
        if (await evaluate("document.getElementById('version-line')?.textContent.includes('Taldoko desktop test')")) break;
        await new Promise(resolve => setTimeout(resolve, 30));
      }
      check('desktop shows Taldoko and the version supplied by the host', await evaluate(`
        document.title === 'Taldoko' && document.querySelector('.brand h1')?.innerText === 'Taldoko'
        && document.getElementById('version-line').innerText.includes('Taldoko desktop test')`));
    }
    const results = await evaluate('(' + exercise + ')(...' + JSON.stringify([plan, record, desktop]) + ')');
    check('payment checks completed', results?.length > 0);
    for (const [label, pass] of results || []) check(label, pass);
    if (!desktop) await checkLayout({ check, evaluate, send });
  }
}
