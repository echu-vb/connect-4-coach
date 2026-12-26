"use strict";

(function () {
  const STORAGE_KEY = "connect4_sound_enabled";
  let audioCtx = null;
  let noiseBuffer = null;
  let shaperCurve = null;

  let enabled = true;
  try {
    const stored = window.localStorage.getItem(STORAGE_KEY);
    if (stored === "false") enabled = false;
  } catch {
    enabled = true;
  }

  function makeSoftClipCurve() {
    const samples = 256;
    const curve = new Float32Array(samples);
    for (let i = 0; i < samples; i++) {
      const x = (i * 2) / samples - 1;
      curve[i] = Math.tanh(1.65 * x);
    }
    return curve;
  }

  function ensureContext() {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return null;
    if (!audioCtx) {
      audioCtx = new Ctx();
    }
    if (audioCtx.state === "suspended") {
      audioCtx.resume().catch(() => {});
    }
    if (!noiseBuffer && audioCtx) {
      const length = Math.floor(audioCtx.sampleRate * 0.1);
      noiseBuffer = audioCtx.createBuffer(1, length, audioCtx.sampleRate);
      const data = noiseBuffer.getChannelData(0);
      for (let i = 0; i < length; i++) {
        data[i] = Math.random() * 2 - 1;
      }
    }
    if (!shaperCurve) {
      shaperCurve = makeSoftClipCurve();
    }
    return audioCtx;
  }

  function createNoiseSource(ctx, offsetSec, stopSec) {
    const src = ctx.createBufferSource();
    src.buffer = noiseBuffer;
    src.start(offsetSec);
    src.stop(stopSec);
    return src;
  }

  function createMasterBus(ctx, gainLevel) {
    const shaper = ctx.createWaveShaper();
    shaper.curve = shaperCurve;
    shaper.oversample = "2x";

    const master = ctx.createGain();
    master.gain.value = gainLevel;

    shaper.connect(master);
    master.connect(ctx.destination);
    return shaper;
  }

  function triggerWoodSnapAt(ctx, startTime, player, gainScale) {
    const jitter = 0.97 + Math.random() * 0.06;
    const stopTime = startTime + 0.055;
    const bus = createMasterBus(ctx, 0.45 * gainScale);

    // Layer A: Crisp contact transient (0 to 4.5 ms)
    const srcA = createNoiseSource(ctx, startTime, stopTime);
    const hpA = ctx.createBiquadFilter();
    hpA.type = "highpass";
    hpA.frequency.value = 3000 * jitter;

    const peakA = ctx.createBiquadFilter();
    peakA.type = "peaking";
    peakA.frequency.value = 4200 * jitter;
    peakA.Q.value = 1.4;
    peakA.gain.value = 5.5;

    const gainA = ctx.createGain();
    gainA.gain.setValueAtTime(0.0001, startTime);
    gainA.gain.linearRampToValueAtTime(0.95, startTime + 0.0005);
    gainA.gain.exponentialRampToValueAtTime(0.001, startTime + 0.005);

    srcA.connect(hpA);
    hpA.connect(peakA);
    peakA.connect(gainA);
    gainA.connect(bus);

    // Layer B: Dry hardwood resonant knock (two parallel tight band-pass filters)
    const mode1Freq = (player === 2 ? 860 : 780) * jitter;
    const mode2Freq = (player === 2 ? 1820 : 1650) * jitter;

    const srcB1 = createNoiseSource(ctx, startTime, stopTime);
    const bp1 = ctx.createBiquadFilter();
    bp1.type = "bandpass";
    bp1.frequency.value = mode1Freq;
    bp1.Q.value = 6.5;

    const gainB1 = ctx.createGain();
    gainB1.gain.setValueAtTime(0.0001, startTime);
    gainB1.gain.linearRampToValueAtTime(0.9, startTime + 0.0006);
    gainB1.gain.exponentialRampToValueAtTime(0.001, startTime + 0.022);

    srcB1.connect(bp1);
    bp1.connect(gainB1);
    gainB1.connect(bus);

    const srcB2 = createNoiseSource(ctx, startTime, stopTime);
    const bp2 = ctx.createBiquadFilter();
    bp2.type = "bandpass";
    bp2.frequency.value = mode2Freq;
    bp2.Q.value = 8.0;

    const gainB2 = ctx.createGain();
    gainB2.gain.setValueAtTime(0.0001, startTime);
    gainB2.gain.linearRampToValueAtTime(0.55, startTime + 0.0005);
    gainB2.gain.exponentialRampToValueAtTime(0.001, startTime + 0.014);

    srcB2.connect(bp2);
    bp2.connect(gainB2);
    gainB2.connect(bus);

    // Layer C: Tight desk weight (0 to 28 ms)
    const srcC = createNoiseSource(ctx, startTime, stopTime);
    const lpC = ctx.createBiquadFilter();
    lpC.type = "lowpass";
    lpC.frequency.value = 230 * jitter;
    lpC.Q.value = 1.0;

    const gainC = ctx.createGain();
    gainC.gain.setValueAtTime(0.0001, startTime);
    gainC.gain.linearRampToValueAtTime(0.5, startTime + 0.0008);
    gainC.gain.exponentialRampToValueAtTime(0.001, startTime + 0.026);

    srcC.connect(lpC);
    lpC.connect(gainC);
    gainC.connect(bus);
  }

  function playPlaceDisc(player = 1) {
    if (!enabled) return;
    const ctx = ensureContext();
    if (!ctx || !noiseBuffer) return;
    triggerWoodSnapAt(ctx, ctx.currentTime, player, 1.0);
  }

  function playWinCadence() {
    if (!enabled) return;
    const ctx = ensureContext();
    if (!ctx || !noiseBuffer) return;
    const now = ctx.currentTime;
    triggerWoodSnapAt(ctx, now, 1, 0.95);
    triggerWoodSnapAt(ctx, now + 0.048, 2, 1.05);
  }

  function playPauseTap() {
    if (!enabled) return;
    const ctx = ensureContext();
    if (!ctx || !noiseBuffer) return;
    const now = ctx.currentTime;

    const src = createNoiseSource(ctx, now, now + 0.03);
    const bp = ctx.createBiquadFilter();
    bp.type = "bandpass";
    bp.frequency.value = 620;
    bp.Q.value = 4.0;

    const gain = ctx.createGain();
    gain.gain.setValueAtTime(0.0001, now);
    gain.gain.linearRampToValueAtTime(0.18, now + 0.0006);
    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.014);

    src.connect(bp);
    bp.connect(gain);
    gain.connect(ctx.destination);
  }

  function playScrubTick() {
    if (!enabled) return;
    const ctx = ensureContext();
    if (!ctx || !noiseBuffer) return;
    const now = ctx.currentTime;

    const src = createNoiseSource(ctx, now, now + 0.025);
    const bp = ctx.createBiquadFilter();
    bp.type = "bandpass";
    bp.frequency.value = 2200;
    bp.Q.value = 3.2;

    const hp = ctx.createBiquadFilter();
    hp.type = "highpass";
    hp.frequency.value = 3400;

    const gain = ctx.createGain();
    gain.gain.setValueAtTime(0.0001, now);
    gain.gain.linearRampToValueAtTime(0.2, now + 0.0005);
    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.008);

    src.connect(bp);
    bp.connect(hp);
    hp.connect(gain);
    gain.connect(ctx.destination);
  }

  function setEnabled(next) {
    enabled = Boolean(next);
    try {
      window.localStorage.setItem(STORAGE_KEY, String(enabled));
    } catch {
      // Ignore storage failures
    }
    if (enabled) ensureContext();
  }

  function isEnabled() {
    return enabled;
  }

  window.SoundEngine = {
    playPlaceDisc,
    playWinCadence,
    playPauseTap,
    playScrubTick,
    setEnabled,
    isEnabled,
  };
})();
