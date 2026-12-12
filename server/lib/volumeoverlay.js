/*
 * lib/volumeoverlay.js - a sound system's volume in an overlay, on webOS 11
 *
 * A trial. On webOS 11 surface-manager loads no JS key filters, so
 * lib/levelbar's bar, which lib/speakerbar draws an ARC receiver's volume
 * with, has nowhere to be drawn. The receiver's levels are in LG's CEC log
 * there all the same (lib/cecvolume.js; a C6 on webOS 11.1 with a Sonos Beam
 * logged a <Report Audio Status> within half a second of each press), and the
 * input bar's app (assets/inputbar-app/) draws a level in an overlay window,
 * as it does for a Brightness key. Each level launches it with the level; it
 * is kept loaded between levels, as lib/inputbar.js keeps it for a key.
 *
 * Strict ES5: runs on node 0.12.
 */
var APP = 'com.tvweb.inputbar';
// The app closes 1.8 s after its last level; loaded again once it has.
var PRELOAD_AFTER_MS = 2600;
var FIRST_PRELOAD_MS = 8000;

var lunaFn = null;
var cecVolumeLib = null;
var installFn = null;      // (action, cb): the input bar app's install script
var enabledFn = function () { return false; };
var onFn = function () { return true; };
var nowFn = Date.now;
var running = false;
var installed = false;
var timer = null;
var installTries = 0;

function preload() {
  timer = null;
  if (!running || !installed || !onFn()) return;
  lunaFn('com.webos.applicationManager/launch', { id: APP, preload: 'full' }, function () {});
}

function preloadIn(ms) {
  clearTimeout(timer);
  timer = setTimeout(preload, ms);
  if (timer.unref) timer.unref();
}

function onLevel(r) {
  if (!running || !installed || r.muted || !onFn()) return;
  var at = nowFn();
  lunaFn('com.webos.applicationManager/launch',
    { id: APP, params: { glasshouse: 'osd', what: 'volume', level: r.level, style: 'vertical' } }, function (a) {
      console.log('volumeoverlay: level ' + r.level + (a && a.returnValue ? ' shown, launch answered in ' : ' not shown, answered in ') +
        (nowFn() - at) + ' ms');
    });
  preloadIn(PRELOAD_AFTER_MS);
}

/*
 * opts.luna (call), opts.cecVolume (lib/cecvolume.js), opts.installApp(action, cb),
 * opts.enabled() whether it is wanted, opts.on() whether the TV is on.
 */
function init(opts) {
  opts = opts || {};
  lunaFn = opts.luna;
  cecVolumeLib = opts.cecVolume || null;
  installFn = opts.installApp || null;
  if (typeof opts.enabled === 'function') enabledFn = opts.enabled;
  if (typeof opts.on === 'function') onFn = opts.on;
  if (typeof opts.now === 'function') nowFn = opts.now;
}

function start() {
  if (running || !lunaFn || !cecVolumeLib || !installFn || !enabledFn()) return;
  running = true;
  installFn('status', function (s) {
    if (!running) return;
    if (s && s.installed) return ready();
    if (!s || s.supported === false) return console.log('volumeoverlay: the app cannot be installed on this TV');
    installFn('install', function (r) {
      if (!running) return;
      if (r && r.ok) return ready();
      // Another install may hold the installer as the server starts.
      console.log('volumeoverlay: the app would not install' + (r && r.error ? ': ' + r.error : ''));
      running = false;
      if (++installTries < 4) {
        var again = setTimeout(start, 30000);
        if (again.unref) again.unref();
      }
    });
  });
}

function ready() {
  installed = true;
  var found = cecVolumeLib.start({ onLevel: onLevel });
  console.log('volumeoverlay: following the sound system\'s volume' + (found ? '' : ' (no CEC log yet)'));
  preloadIn(FIRST_PRELOAD_MS);
}

function stop() {
  if (!running) return;
  running = false;
  installed = false;
  clearTimeout(timer);
  timer = null;
  cecVolumeLib.stop();
}

module.exports = { init: init, start: start, stop: stop, onLevel: onLevel, APP: APP };
