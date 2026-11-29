/**
 * test-stbchannel.js - lib/stbchannel.js: a channel number sent to a set-top
 * box through LG's universal control, switching to its input first, and
 * tried again, with a toast, while the Magic Remote is asleep.
 *
 * Strict ES5: runs on node 0.10.
 */
var assert = require('assert');
var clock = require('./fake-clock');
clock.install();
var stb = require('../server/lib/stbchannel');

var front, sent, launched, toasts, asleep;

// Answers as the C6 (webOS 11.1) did with a Formuler set up in Device Connector.
function luna(uri, params, cb) {
  process.nextTick(function () {
    if (uri === 'com.webos.applicationManager/getForegroundAppInfo') return cb({ returnValue: true, appId: front });
    if (uri === 'com.webos.applicationManager/launch') {
      launched.push(params.id);
      setTimeout(function () { front = params.id; }, 1200);
      return cb({ returnValue: true });
    }
    if (uri === 'com.webos.service.universalcontrolmanager/sendCommand') {
      sent.push(params);
      if (asleep > 0) { asleep--; return cb({ Request: params, returnValue: false, Response: 'invalid_condition_requested' }); }
      return cb({ Request: params, returnValue: true, Response: 'ir_cmd_called' });
    }
    cb({ returnValue: false });
  });
}

function setup(app) {
  front = app;
  sent = [];
  launched = [];
  toasts = [];
  asleep = 0;
  stb.init({ luna: luna, toast: function (t) { toasts.push(t); } });
}

var steps = [];
function step(fn) { steps.push(fn); }
function next() {
  var fn = steps.shift();
  if (!fn) return console.log('ALL test-stbchannel.js assertions passed!');
  fn(next);
}

// The box's input in front: sent at once, as LG's input app sends a key.
step(function (done) {
  setup('com.webos.app.hdmi1');
  stb.tune('30', function (r) {
    assert.deepEqual(r, { ok: true, channel: '30', input: 'HDMI_1' });
    assert.deepEqual(sent, [{ channel: '30', connectedInput: 'HDMI_1', key: '', type: 'channel' }]);
    assert.deepEqual(launched, []);
    assert.deepEqual(toasts, []);
    done();
  });
});

// Another app in front: switched to the input named, then sent.
step(function (done) {
  setup('com.webos.app.home');
  stb.tune('{"channel":13,"input":"HDMI1","name":"V Sport Premium"}', function (r) {
    assert.strictEqual(r.ok, true);
    assert.deepEqual(launched, ['com.webos.app.hdmi1']);
    assert.strictEqual(sent[0].channel, '13');
    assert.strictEqual(sent[0].connectedInput, 'HDMI_1');
    done();
  });
});

// The remote asleep: asked once on the TV, sent once it wakes.
step(function (done) {
  setup('com.webos.app.hdmi1');
  asleep = 3;
  stb.tune({ channel: 51, name: 'Eurosport 2' }, function (r) {
    assert.strictEqual(r.ok, true);
    assert.strictEqual(sent.length, 4);
    assert.deepEqual(toasts, ['Move the remote to switch to Eurosport 2']);
    done();
  });
});

// Never woken: given up on, with the reason.
step(function (done) {
  setup('com.webos.app.hdmi1');
  asleep = 1000;
  stb.tune(51, function (r) {
    assert.strictEqual(r.ok, false);
    assert.ok(/did not wake/.test(r.error), r.error);
    assert.ok(sent.length > 5 && sent.length < 15, 'tried for a while, not for ever: ' + sent.length);
    done();
  });
});

// A later channel stops an earlier one still waiting for the remote.
step(function (done) {
  setup('com.webos.app.hdmi1');
  asleep = 2;
  var first = null;
  stb.tune(16, function (r) { first = r; });
  stb.tune(18, function (r) {
    assert.strictEqual(r.ok, true);
    assert.deepEqual(first, { ok: false, error: 'superseded' });
    assert.strictEqual(sent[sent.length - 1].channel, '18');
    done();
  });
});

// Not a channel, not an HDMI input, or no input to go by.
step(function (done) {
  assert.ok(stb.parse('3a').error);
  assert.ok(stb.parse('12345').error);
  assert.ok(stb.parse({ channel: 3, input: 'livetv' }).error);
  assert.deepEqual(stb.parse({ channel: 3, input: 'hdmi_2' }), { channel: '3', input: 'HDMI_2', name: '' });
  setup('com.webos.app.home');
  stb.tune('30', function (r) {
    assert.strictEqual(r.ok, false);
    assert.ok(/no HDMI input/.test(r.error));
    assert.deepEqual(sent, []);
    done();
  });
});

next();
