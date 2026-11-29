/*
 * lib/stbchannel.js - tunes a set-top box on an HDMI input to a channel
 * number, through LG's universal control
 *
 * A box set up as a set-top box in LG's Device Connector (with its brand's IR
 * codes, not only SIMPLINK) is controlled by the Magic Remote's IR blaster:
 * the input app asks com.webos.service.universalcontrolmanager, which has the
 * remote send the box's codes. Asked for a channel, the service sends its
 * digits itself. SIMPLINK alone does not do: over HDMI-CEC a playback device
 * such as a Formuler Z11 Pro Max gets no digits, and the service refuses
 * them.
 *
 * The remote has to be awake. Asleep, the service answers
 * invalid_condition_requested, and the same request goes through once the
 * remote is moved, so the command asks on the TV for that and tries again
 * for a while.
 *
 * Strict ES5: runs on node 0.12.
 */
var msg = require('./say').msg;

var UCM_SEND = 'com.webos.service.universalcontrolmanager/sendCommand';
var HDMI_INPUT = /^HDMI_(\d)$/;
var CHANNEL = /^\d{1,4}$/;

// After the input is switched to: a box in standby is still waking.
var SETTLE_MS = 1500;
// The input app in front: looked for this often, for this long.
var FRONT_POLL_MS = 500;
var FRONT_WAIT_MS = 8000;
// The remote asleep: tried again this often, for this long.
var RETRY_MS = 2000;
var RETRY_FOR_MS = 20000;

var lunaFn = null;
/** @type {function(string): void} */
var toastFn = function () {};
var settleMs = SETTLE_MS;
var frontPollMs = FRONT_POLL_MS;
var frontWaitMs = FRONT_WAIT_MS;
var retryMs = RETRY_MS;
var retryForMs = RETRY_FOR_MS;
var now = Date.now;
// Each tune gets a number; one started later stops an earlier one's retries.
var current = 0;

function init(opts) {
  opts = opts || {};
  if (opts.luna) lunaFn = opts.luna;
  if (opts.toast) toastFn = opts.toast;
  settleMs = typeof opts.settleMs === 'number' ? opts.settleMs : SETTLE_MS;
  frontPollMs = typeof opts.frontPollMs === 'number' ? opts.frontPollMs : FRONT_POLL_MS;
  frontWaitMs = typeof opts.frontWaitMs === 'number' ? opts.frontWaitMs : FRONT_WAIT_MS;
  retryMs = typeof opts.retryMs === 'number' ? opts.retryMs : RETRY_MS;
  retryForMs = typeof opts.retryForMs === 'number' ? opts.retryForMs : RETRY_FOR_MS;
  now = opts.now || Date.now;
  current = 0;
}

function inputApp(input) {
  return 'com.webos.app.' + input.replace('_', '').toLowerCase();
}

function frontApp(cb) {
  lunaFn('com.webos.applicationManager/getForegroundAppInfo', {}, function (r) {
    cb(String((r && r.appId) || ''));
  });
}

/*
 * The request: "30", 30, or {channel, input, name} (also as JSON, as it comes
 * over MQTT). input is LG's id, HDMI_1; without one, the HDMI input in front.
 */
function parse(value) {
  if (typeof value === 'string' && /^\s*\{/.test(value)) {
    try { value = JSON.parse(value); } catch (e) { return { error: 'stbChannel: not valid JSON' }; }
  }
  var req = value && typeof value === 'object' ? value : { channel: value };
  var channel = String(req.channel === undefined || req.channel === null ? '' : req.channel).trim();
  if (!CHANNEL.test(channel)) return { error: msg('srv.stb.badChannel', 'a channel is a number of up to 4 digits') };
  var input = req.input ? String(req.input).toUpperCase().replace(/^HDMI(\d)$/, 'HDMI_$1') : '';
  if (input && !HDMI_INPUT.test(input)) return { error: msg('srv.stb.badInput', 'the input is an HDMI input, such as HDMI_1') };
  return { channel: channel, input: input, name: req.name ? String(req.name) : '' };
}

// Switches to the input unless it is in front already, and waits for it.
function bringToFront(input, token, cb) {
  var app = inputApp(input);
  frontApp(function (front) {
    if (front === app) return cb(null, false);
    lunaFn('com.webos.applicationManager/launch', { id: app }, function (r) {
      if (!r || !r.returnValue) return cb(msg('srv.stb.noInput', 'could not switch to {input}', { input: input }));
      var until = now() + frontWaitMs;
      (function look() {
        if (token !== current) return cb('superseded');
        frontApp(function (f) {
          if (f === app) return setTimeout(function () { cb(null, true); }, settleMs);
          if (now() >= until) return cb(msg('srv.stb.noInput', 'could not switch to {input}', { input: input }));
          setTimeout(look, frontPollMs);
        });
      })();
    });
  });
}

function send(req, token, cb) {
  var until = now() + retryForMs;
  var asked = false;
  (function attempt() {
    if (token !== current) return cb({ ok: false, error: 'superseded' });
    lunaFn(UCM_SEND, { channel: req.channel, connectedInput: req.input, key: '', type: 'channel' }, function (r) {
      if (r && r.returnValue) {
        console.log('stb: channel ' + req.channel + ' sent to ' + req.input);
        return cb({ ok: true, channel: req.channel, input: req.input });
      }
      var why = String((r && (r.Response || r.errorText)) || '');
      if (why !== 'invalid_condition_requested' || now() >= until) {
        console.error('stb: channel ' + req.channel + ' not sent to ' + req.input + ': ' + (why || 'no answer'));
        return cb({ ok: false, error: why === 'invalid_condition_requested'
          ? msg('srv.stb.remoteAsleep', 'the remote did not wake, or {input} has no set-top box set up in Device Connector', { input: req.input })
          : msg('srv.stb.refused', 'the TV did not send the channel: {error}', { error: why || 'no answer' }) });
      }
      if (!asked) {
        asked = true;
        var what = req.name || req.channel;
        toastFn(msg('srv.stb.wakeRemote', 'Move the remote to switch to {channel}', { channel: what }));
      }
      setTimeout(attempt, retryMs);
    });
  })();
}

function tune(value, cb) {
  cb = cb || function () {};
  if (!lunaFn) return cb({ ok: false, error: 'not available' });
  var req = parse(value);
  if (req.error) return cb({ ok: false, error: req.error });
  var token = ++current;
  var withInput = function (input) {
    req.input = input;
    bringToFront(input, token, function (err) {
      if (err) return cb({ ok: false, error: err });
      send(req, token, cb);
    });
  };
  if (req.input) return withInput(req.input);
  frontApp(function (front) {
    var m = front.match(/^com\.webos\.app\.hdmi(\d)$/);
    if (!m) return cb({ ok: false, error: msg('srv.stb.whichInput', 'no HDMI input is in front: say which input the box is on') });
    withInput('HDMI_' + m[1]);
  });
}

module.exports = {
  init: init,
  parse: parse,
  tune: tune
};
