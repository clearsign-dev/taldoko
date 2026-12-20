import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { compileFunction } from 'node:vm';
import ts from 'typescript';
import * as payload from '../src/core/reviewPayload.ts';

// Run the shipped TSX handlers with in-memory hook slots and controlled native
// promises. No renderer, user files, clipboard, device or network is involved.
const read = name => readFileSync(new URL('../' + name, import.meta.url), 'utf8');
function compile(file) {
  const { outputText } = ts.transpileModule(read('src/' + file), {
    fileName: file,
    compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX },
  });
  const load = compileFunction(outputText, ['exports', 'require', 'requestAnimationFrame', 'cancelAnimationFrame']);
  return (modules, frames) => {
    const exports = {};
    load(exports, name => {
      if (name.startsWith('../../assets/fixtures/')) return JSON.parse(read(name.slice(6)));
      assert.ok(Object.hasOwn(modules, name), 'unmocked dependency ' + name);
      return modules[name];
    }, callback => frames.push(callback), id => { frames[id - 1] = () => {}; });
    return exports;
  };
}
const screen = { review: compile('app/index.tsx'), payments: compile('app/payments.tsx'), scope: compile('app/scope.tsx') };
const form = compile('core/useDraftForm.ts');
const notice = compile('components/DraftNotice.tsx');
const { ImportError } = compile('core/importFile.ts')({ 'expo-document-picker': {}, 'expo-file-system': {} });
const jsx = (type, props) => ({ type, props });
const text = element => Array.isArray(element) ? element.map(text).join('')
  : typeof element === 'string' ? element : element?.props ? text(element.props.children) : '';

function mount(name, platform = 'ios') {
  let slot = 0;
  const hooks = [], frames = [], calls = [], limits = [], announcements = [], scrolls = [];
  const io = {
    pick: () => { throw Error('unexpected picker'); },
    paste: () => { throw Error('unexpected clipboard'); },
    engine: async () => ({ ok: true }),
    open: () => { throw Error('unexpected browser launch'); },
  };
  const submit = (...args) => {
    calls.push(args);
    return io.engine();
  };
  const modules = {
    react: {
      useRef(initial) { return hooks[slot++] ??= { current: initial }; },
      useState(initial) {
        const i = slot++;
        if (!(i in hooks)) hooks[i] = initial;
        return [hooks[i], value => { hooks[i] = value; }];
      },
    },
    'react/jsx-runtime': { jsx, jsxs: jsx },
    'react-native': {
      Linking: { openURL: (...args) => io.open(...args) },
      ActivityIndicator: 'ActivityIndicator', Pressable: 'Pressable', TextInput: 'TextInput', Text: 'Text',
      ScrollView: 'ScrollView', View: 'View', KeyboardAvoidingView: 'KeyboardAvoidingView',
      Keyboard: { dismiss() {} }, StyleSheet: { create: styles => styles }, Platform: { OS: platform },
      AccessibilityInfo: { announceForAccessibility: message => announcements.push(message) },
      useWindowDimensions: () => ({ width: 360, fontScale: 1 }),
    },
    'react-native-safe-area-context': { SafeAreaView: 'SafeAreaView' },
    '@expo/vector-icons': { Ionicons: 'Ionicons' },
    'expo-clipboard': { getStringAsync: () => io.paste() },
    '../theme': { useColors: () => ({}) },
    '../components/BrandHeader': { BrandHeader: 'BrandHeader' },
    '../components/PaymentResult': { PaymentResult: 'PaymentResult' },
    '../components/ReviewResult': { ReviewResult: 'ReviewResult' },
    '../core/review': { engineAvailable: true, paymentsAvailable: true, checkPayments: submit, reviewSafeJson: submit },
    '../core/reviewPayload': payload, './reviewPayload': payload,
    './importFile': { ImportError, pickJsonFile(limit) { limits.push(limit); return io.pick(); } },
  };
  const { DraftNotice } = notice(modules, frames);
  modules['../components/DraftNotice'] = { DraftNotice };
  modules['../core/useDraftForm'] = form(modules, frames);
  const Screen = screen[name](modules, frames).default;
  const scroll = { scrollTo: options => scrolls.push(options), getInnerViewRef: () => ({}) };

  function render() {
    slot = 0;
    const nodes = [];
    function visit(node) {
      if (Array.isArray(node)) return node.forEach(visit);
      if (!node?.props) return;
      nodes.push(node);
      if (node.type === 'ScrollView' && name !== 'scope') node.props.ref.current = scroll;
      visit(node.props.children);
    }
    visit(Screen());
    return nodes;
  }
  function control(label) {
    const found = render().filter(el => ['TextInput', 'Pressable'].includes(el.type)
      && (el.props.accessibilityLabel || text(el)) === label);
    assert.equal(found.length, 1, label);
    return found[0].props;
  }
  const issue = label => render().find(el => el.type === DraftNotice && el.props.field.label === label)?.props;
  function showIssue(label, measureLayout) {
    const props = issue(label);
    let layout;
    const react = { useRef: () => ({ current: { measureLayout } }), useLayoutEffect: effect => { layout = effect; } };
    const box = notice({ ...modules, react }, frames).DraftNotice(props);
    assert.equal(box.props.children[0].props.accessibilityRole, 'alert');
    return { cleanup: layout(), keep: box.props.children[1]?.props?.onPress };
  }
  return {
    io, calls, limits, control, issue, showIssue, announcements, scrolls,
    tap: label => control(label).onPress(),
    edit: (label, value) => control(label).onChangeText(value),
    shows: phrase => render().some(el => el.type === 'Text' && text(el).includes(phrase)),
    hasReport: () => render().some(el => ['ReviewResult', 'PaymentResult'].includes(el.type)),
    hasExample: () => render().some(el => el.props.testID === 'payment-example'),
    flush: () => frames.splice(0).forEach(callback => callback()),
  };
}

test('Scope only hands the fixed policy address to the browser on request', async () => {
  const address = 'https://clearsign-dev.github.io/clearsign.dev/privacy/';
  const label = 'Privacy policy';
  for (const platform of ['android', 'ios', 'web']) {
    const app = mount('scope', platform);
    const launches = [];
    app.io.open = async (...args) => launches.push(args);
    assert.ok(app.shows('Use Clear on each screen'));
    assert.equal(app.control(label).accessibilityRole, platform === 'web' ? 'button' : 'link');
    assert.deepEqual(launches, []);
    await app.tap(label);
    assert.deepEqual(launches, [[address]]);
    assert.equal(app.shows('Could not open'), false);
    assert.deepEqual(app.calls, []);
  }
});

test('Scope keeps the offline explanation and a safe fallback if the browser is unavailable', async () => {
  const app = mount('scope');
  for (const fail of [
    () => { throw Error('sensitive system message'); },
    async () => { throw Error('sensitive system message'); },
  ]) {
    app.io.open = fail;
    await app.tap('Privacy policy');
    assert.ok(app.shows('Could not open the browser'));
    assert.ok(app.shows('https://clearsign-dev.github.io/clearsign.dev/privacy/'));
    assert.ok(app.shows('Paste reads the clipboard'));
    assert.equal(app.shows('sensitive system message'), false);
    app.io.open = async () => {};
    await app.tap('Privacy policy');
    assert.equal(app.shows('Could not open'), false);
  }
});

const tx = 'Safe transaction JSON', list = 'Payment list JSON', record = 'Proposed Safe JSON';
const importList = 'Import 01   Payment list', importRecord = 'Import 02   Safe proposal';
const review = 'Review transaction', compare = 'Compare files';

test('Review keeps prior text on rejected paste, file or edit until explicit resolution', async () => {
  const app = mount('review');
  const original = ' {"n":1,"n":2} \r\n';
  app.edit(tx, original);
  await app.tap(review);
  assert.ok(app.hasReport());
  const queued = app.control(review).onPress;
  for (const replacement of ['', '  \n', 'a'.repeat(1048577), '\ud800', Error('private clipboard')]) {
    app.io.paste = () => replacement instanceof Error ? Promise.reject(replacement) : replacement;
    await app.tap('Paste');
    assert.equal(app.control(tx).value, original);
    assert.equal(app.hasReport(), false);
    assert.doesNotMatch(app.issue('Safe transaction').field.issue, /private/);
    app.edit('Chain ID', '2');
    app.tap('v1.3+');
    assert.equal(app.control(review).disabled, true);
    await queued();
    await app.tap(review); // deliberately invoke a disabled handler
    assert.equal(app.calls.length, 1);
  }
  app.io.pick = () => null;
  await app.tap('Import file');
  assert.match(app.issue('Safe transaction').field.issue, /canceled/);
  app.edit(tx, '🚦'.repeat(262144) + 'x');
  assert.equal(app.control(tx).value, original);
  app.edit(tx, original); // echo of the retained value
  assert.equal(app.control(review).disabled, true);
  app.issue('Safe transaction').onKeep();
  assert.equal(app.calls.length, 1);
  await app.tap(review);
  assert.deepEqual(app.calls.at(-1), [original, '2', 3]);
  app.edit(tx, '');
  assert.equal(app.control(tx).value, '');
  assert.equal(app.control(review).disabled, true);
  assert.equal(app.hasReport(), false);
});

test('Payments errors are independent and neither edits nor retries on the other input unlock a failed draft', async () => {
  const app = mount('payments');
  await app.tap('Load payment example');
  assert.ok(app.hasReport());
  const [plan, proposal] = app.calls[0];
  app.io.pick = () => { throw new ImportError('The selected file exceeds the 32,768-byte limit.'); };
  await app.tap(importList);
  assert.equal(app.hasReport(), false);
  assert.match(app.issue('Payment list').field.issue, /32,768/);
  app.io.pick = () => { throw Error('private filename'); };
  await app.tap(importRecord);
  assert.doesNotMatch(app.issue('Safe proposal').field.issue, /private/);
  assert.equal(app.control(list).value, plan);
  assert.equal(app.control(record).value, proposal);
  app.edit(record, proposal + ' ');
  assert.equal(app.issue('Safe proposal'), undefined);
  assert.ok(app.issue('Payment list'));
  app.io.pick = () => proposal;
  await app.tap(importRecord);
  assert.equal(app.control(compare).disabled, true);
  await app.tap(compare);
  assert.equal(app.calls.length, 1);
  app.io.pick = () => ' \n';
  await app.tap(importList);
  assert.equal(app.control(list).value, plan);
  assert.match(app.issue('Payment list').field.issue, /empty/);
  app.io.pick = () => plan;
  await app.tap(importList);
  assert.deepEqual(app.limits, [32768, 1048576, 1048576, 32768, 32768]);
  assert.equal(app.control(compare).disabled, false);
  assert.equal(app.calls.length, 1);
  await app.tap(compare);
  assert.deepEqual(app.calls.at(-1), [plan, proposal]);
});

test('exact UTF-8 bounds apply to both editors, replacement by file, and clipboard without trimming', async () => {
  for (const [key, label, button, limit] of [[list, 'Payment list', importList, 32768],
                                           [record, 'Safe proposal', importRecord, 1048576]]) {
    const app = mount('payments');
    const value = '🚦'.repeat(limit / 4 - 1) + '  \r\n';
    app.io.pick = () => value;
    await app.tap(button);
    assert.equal(app.control(key).value, value);
    for (const invalid of [value + 'x', '\ud800']) {
      app.edit(key, invalid);
      assert.ok(app.issue(label));
      assert.equal(app.control(key).value, value);
      app.io.pick = () => invalid;
      await app.tap(button);
      assert.ok(app.issue(label));
      assert.equal(app.control(key).value, value);
    }
  }
  const app = mount('review');
  const exact = 'é'.repeat(524288);
  app.io.paste = () => exact;
  await app.tap('Paste');
  assert.equal(app.control(tx).value, exact);
  assert.equal(app.control(review).disabled, false);
});

test('a pending replacement drops the report at once and a late picker cannot overwrite an edit or Clear', async () => {
  const app = mount('payments');
  await app.tap('Load payment example');
  const queued = app.control(compare).onPress;
  const picking = Promise.withResolvers();
  app.io.pick = () => picking.promise;
  const pending = app.tap(importList);
  assert.equal(app.hasReport(), false);
  await queued();
  assert.equal(app.calls.length, 1);
  app.edit(record, 'new proposal');
  picking.resolve('late list');
  await pending;
  assert.equal(app.control(list).value, app.calls[0][0]);
  assert.equal(app.control(record).value, 'new proposal');
  assert.match(app.issue('Payment list').field.issue, /interrupted/);
  assert.equal(app.control(compare).disabled, true);
  app.edit(list, 'new list');
  assert.equal(app.control(compare).disabled, false);
  const late = Promise.withResolvers();
  app.io.pick = () => late.promise;
  const second = app.tap(importRecord);
  app.tap('Clear payments');
  late.reject(Error('late failure'));
  await second;
  assert.equal(app.control(list).value, '');
  assert.equal(app.control(record).value, '');
  assert.equal(app.issue('Safe proposal'), undefined);
  app.flush();
  assert.deepEqual(app.scrolls, [{ y: 0, animated: false }]);
});

test('confirming a retained list cannot silently restore an interrupted proposal', async () => {
  const app = mount('payments');
  await app.tap('Load payment example');
  app.io.pick = () => null;
  await app.tap(importList);
  const pending = Promise.withResolvers();
  app.io.pick = () => pending.promise;
  const read = app.tap(importRecord);
  app.issue('Payment list').onKeep();
  pending.resolve('superseded proposal');
  await read;
  assert.equal(app.issue('Payment list'), undefined);
  assert.equal(app.control(record).value, app.calls[0][1]);
  assert.equal(app.control(compare).disabled, true);
  assert.match(app.issue('Safe proposal').field.issue, /interrupted/);
  app.issue('Safe proposal').onKeep();
  assert.equal(app.control(compare).disabled, false);
  assert.equal(app.calls.length, 1);
});

test('Review ignores an old file and older native reply when a later paste fails', async () => {
  const app = mount('review');
  app.tap('Load attack example');
  const old = app.control(tx).value;
  const native = Promise.withResolvers(), file = Promise.withResolvers();
  app.io.engine = () => native.promise;
  app.io.pick = () => file.promise;
  const reviewing = app.tap(review);
  const picking = app.tap('Import file');
  app.io.paste = () => '';
  await app.tap('Paste');
  file.resolve('late file');
  native.resolve({ ok: true });
  await Promise.all([reviewing, picking]);
  app.flush();
  assert.deepEqual(app.scrolls, []);
  assert.equal(app.control(tx).value, old);
  assert.equal(app.hasReport(), false);
  assert.equal(app.control(review).disabled, true);
  assert.match(app.issue('Safe transaction').field.issue, /clipboard is empty/);
  app.io.pick = () => ' new input ';
  await app.tap('Import file');
  assert.deepEqual(app.limits, [1048576, 1048576]);
  assert.equal(app.control(tx).value, ' new input ');
  assert.equal(app.control(review).disabled, false);
});

test('only the latest comparison may show a report or schedule a result scroll', async () => {
  const app = mount('payments');
  const native = Promise.withResolvers();
  app.io.engine = () => native.promise;
  const first = app.tap('Load payment example');
  app.edit(list, 'manual list');
  app.io.engine = async () => ({ ok: true });
  await app.tap(compare);
  native.reject(Error('late native failure'));
  await first;
  assert.equal(app.hasReport(), true);
  assert.equal(app.calls[1][0], 'manual list');
  app.edit(record, 'x'.repeat(1048577));
  app.flush();
  assert.deepEqual(app.scrolls, []);
  assert.equal(app.hasReport(), false);
  assert.equal(app.control(compare).disabled, true);
});

test('an inline error announces only the affected field and reveals its measured position once', async () => {
  const app = mount('payments');
  await app.tap('Load payment example');
  app.io.pick = () => { throw Error('SENSITIVE_NATIVE_PATH'); };
  await app.tap(importRecord);
  const alert = app.showIssue('Safe proposal', (_, measured) => measured(0, 922));
  app.flush();
  assert.deepEqual(app.scrolls, [{ y: 910, animated: false }]);
  assert.equal(app.announcements.length, 1);
  assert.match(app.announcements[0], /^Safe proposal.*Could not read.*Previous text kept/);
  assert.doesNotMatch(app.announcements[0], /SENSITIVE_NATIVE_PATH|0x/);
  alert.keep();
  alert.cleanup();
  assert.equal(app.control(compare).disabled, false);
  assert.equal(app.hasReport(), false);
  assert.equal(app.calls.length, 1);
});

test('no empty restore action or stale alert scroll after clearing a failed first paste', async () => {
  const app = mount('review');
  app.io.paste = () => '  ';
  await app.tap('Paste');
  let measured;
  const alert = app.showIssue('Safe transaction', (_, callback) => { measured = callback; });
  app.flush();
  assert.equal(alert.keep, undefined);
  app.tap('Clear transaction');
  alert.cleanup();
  measured(0, 900);
  assert.deepEqual(app.scrolls, [{ y: 0, animated: false }]);
  assert.equal(app.issue('Safe transaction'), undefined);
  assert.equal(app.control(review).disabled, true);
});

test('a delayed layout for the first error cannot move focus away from a second failed field', async () => {
  const app = mount('payments');
  await app.tap('Load payment example');
  app.edit(list, 'x'.repeat(32769));
  let lateMeasurement;
  const first = app.showIssue('Payment list', (_, measured) => { lateMeasurement = measured; });
  app.flush();
  app.io.pick = () => null;
  await app.tap(importRecord);
  assert.equal(app.issue('Payment list').active, false);
  assert.equal(app.issue('Safe proposal').active, true);
  first.cleanup(); // React runs cleanup when the active prop changes.
  const second = app.showIssue('Safe proposal', (_, measured) => measured(0, 812));
  app.flush();
  lateMeasurement(0, 440);
  assert.deepEqual(app.scrolls, [{ y: 800, animated: false }]);
  assert.match(app.announcements.at(-1), /Safe proposal.*canceled/);
  second.keep();
  second.cleanup();
  assert.equal(app.issue('Payment list').active, false);
  assert.equal(app.control(compare).disabled, true);
  app.issue('Payment list').onKeep();
  assert.equal(app.control(compare).disabled, false);
  assert.equal(app.calls.length, 1);
});

test('loading the public Review example resets the previous result', async () => {
  const single = mount('review');
  assert.ok(single.shows('Tap Example, then Review transaction'));
  assert.equal(single.control(review).disabled, true);
  single.tap('Load attack example');
  assert.ok(single.shows('Example replaces the current text'));
  assert.equal(single.calls.length, 0);
  await single.tap(review);
  assert.equal(single.hasReport(), true);
  single.tap('Load attack example');
  assert.equal(single.hasReport(), false);
});

for (const platform of ['ios', 'android']) {
  test(platform + ' ENS demo preserves the list and switches only the proposal back to the public batch', async () => {
    const app = mount('payments', platform);
    const plan = JSON.parse(read('assets/fixtures/payments.json'));
    const original = JSON.parse(read('assets/fixtures/safe-250.json'));
    const { safeTxHash, ...copy } = original;
    const address = plan.payments[0].recipient.slice(2);
    const start = original.data.indexOf(address);
    assert.ok(start >= 0 && address.endsWith('6'));
    const digit = start + address.length - 1;
    copy.data = original.data.slice(0, digit) + '7' + original.data.slice(digit + 1);
    const listText = JSON.stringify(plan, null, 2);
    const changedText = JSON.stringify(copy, null, 2);
    const publicText = JSON.stringify(original, null, 2);

    assert.ok(app.shows('Try the ENS example'));
    assert.ok(app.shows('Try ENS example'));
    assert.equal(app.control('Load payment example').testID, 'payment-example');
    await app.tap('Load payment example');
    assert.equal(app.shows('Try the ENS example'), false);
    assert.ok(app.shows('Original batch'));
    assert.equal(app.control('Original batch').testID, 'payment-example');
    assert.deepEqual(app.calls, [[listText, changedText]]);
    assert.equal(app.control(list).value, listText);
    assert.equal(app.control(record).value, changedText);
    assert.equal(app.hasReport(), true);

    const pending = Promise.withResolvers();
    app.io.engine = () => pending.promise;
    const restore = app.tap('Original batch');
    assert.equal(app.hasReport(), false);
    app.flush();
    assert.deepEqual(app.scrolls, []);
    assert.equal(app.control(list).value, listText);
    assert.equal(app.control(record).value, publicText);
    assert.equal(JSON.parse(app.control(record).value).safeTxHash, safeTxHash);
    assert.equal(app.control('Load payment example').disabled, true);
    app.tap('Load payment example'); // invoke even the disabled handler
    assert.deepEqual(app.calls, [[listText, changedText], [listText, publicText]]);
    pending.resolve({ ok: true });
    await restore;
    assert.equal(app.hasReport(), true);
    app.tap('Clear payments');
    assert.ok(app.shows('Try the ENS example'));
    assert.equal(app.hasReport(), false);
    assert.equal(app.control(compare).disabled, true);
  });
}

test('queued and disabled demo taps cannot replace either pending or completed import', async () => {
  for (const [button, input] of [[importList, list], [importRecord, record]]) {
    for (const action of ['Load payment example', 'Original batch']) {
      const app = mount('payments');
      if (action === 'Original batch') await app.tap('Load payment example');
      const queued = app.control(action).onPress;
      const count = app.calls.length;
      const picker = Promise.withResolvers();
      app.io.pick = () => picker.promise;
      const pending = app.tap(button);
      const during = app.control(action);
      assert.equal(during.disabled, true);
      await queued();
      await during.onPress();
      assert.equal(app.calls.length, count);
      // Even identical text from a file now belongs to the user.
      const imported = app.control(input).value || 'new input';
      picker.resolve(imported);
      await pending;
      await queued();
      assert.equal(app.hasExample(), false);
      assert.equal(app.control(input).value, imported);
      assert.equal(app.calls.length, count);
      assert.equal(app.hasReport(), false);
    }
  }
});

test('editing either example field invalidates the toggle and a late successful review', async () => {
  for (const input of [list, record]) {
    const app = mount('payments');
    const native = Promise.withResolvers();
    app.io.engine = () => native.promise;
    const pending = app.tap('Load payment example');
    const toggle = app.control('Original batch');
    assert.equal(toggle.disabled, true);
    toggle.onPress();
    const edited = app.control(input).value + ' ';
    app.edit(input, edited);
    await toggle.onPress();
    native.resolve({ ok: true });
    await pending;
    app.flush();
    assert.equal(app.hasExample(), false);
    assert.equal(app.control(input).value, edited);
    assert.equal(app.calls.length, 1);
    assert.equal(app.hasReport(), false);
    assert.deepEqual(app.scrolls, []);
  }
});

test('an old demo tap cannot clear a failed first import or replace an edited draft', async () => {
  for (const [button, input, label] of [[importList, list, 'Payment list'], [importRecord, record, 'Safe proposal']]) {
    const app = mount('payments');
    const queued = app.control('Load payment example').onPress;
    app.io.pick = () => null;
    await app.tap(button);
    await queued();
    assert.equal(app.hasExample(), false);
    assert.match(app.issue(label).field.issue, /canceled/);
    app.tap('Clear payments');
    const next = app.control('Load payment example').onPress;
    app.edit(input, 'user draft');
    await next();
    assert.equal(app.hasExample(), false);
    assert.equal(app.control(input).value, 'user draft');
    assert.equal(app.calls.length, 0);
  }
});
