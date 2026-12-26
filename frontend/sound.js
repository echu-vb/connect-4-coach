"use strict";

(function () {
  const STORAGE_KEY = "connect4_sound_enabled";
  let audioCtx = null;
  let noiseBuffer = null;

  let enabled = true;
  try {
    const stored = window.localStorage.getItem(STORAGE_KEY);
    if (stored === "false") enabled = false;
  } catch {
    enabled = true;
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
      const length = Math.floor(audioCtx.sampleRate * 0.05);
      noiseBuffer = audioCtx.createBuffer(1, length, audioCtx.sampleRate);
      const data = noiseBuffer.getChannelData(0);
      for (let i = 0; i < length; i++) {
        data[i] = Math.random() * 2 - 1;
      }
    }
    return audioCtx;
  }

  function playPlaceDisc(player = 1) {
    if (!enabled) return;
    const ctx = ensureContext();
    if (!ctx) return;

    const now = ctx.currentTime;
    const jitter = 0.96 + Math.random() * 0.08;

    // Layer 1: Crisp stone/wood transient click
    if (noiseBuffer) {
      const noise = ctx.createBufferSource();
      noise.buffer = noiseBuffer;

      const filter = ctx.createBiquadFilter();
      filter.type = "bandpass";
      filter.frequency.value = (player === 2 ? 2600 : 2200) * jitter;
      filter.Q.value = 2.5;

      const noiseGain = ctx.createGain();
      noiseGain.gain.setValueAtTime(0.32, now);
      noiseGain.gain.exponentialRampToValueAtTime(0.001, now + 0.013);

      noise.connect(filter);
      filter.connect(noiseGain);
      noiseGain.connect(ctx.destination);
      noise.start(now);
      noise.stop(now + 0.016);
    }

    // Layer 2: Short wooden body thud
    const osc = ctx.createOscillator();
    osc.type = "triangle";
    const startFreq = (player === 2 ? 320 : 290) * jitter;
    const endFreq = (player === 2 ? 135 : 115) * jitter;
    osc.frequency.setValueAtTime(startFreq, now);
    osc.frequency.exponentialRampToValueAtTime(endFreq, now + 0.038);

    const oscGain = ctx.createGain();
    oscGain.gain.setValueAtTime(0.35, now);
    oscGain.gain.exponentialRampToValueAtTime(0.001, now + 0.048);

    osc.connect(oscGain);
    oscGain.connect(ctx.destination);
    osc.start(now);
    osc.stop(now + 0.052);
  }

  function playPauseTap() {
    if (!enabled) return;
    const ctx = ensureContext();
    if (!ctx) return;

    const now = ctx.currentTime;
    [0, 0.055].forEach((offset) => {
      const osc = ctx.createOscillator();
      osc.type = "sine";
      osc.frequency.setValueAtTime(190, now + offset);
      osc.frequency.exponentialRampToValueAtTime(110, now + offset + 0.03);

      const filter = ctx.createBiquadFilter();
      filter.type = "lowpass";
      filter.frequency.value = 600;

      const gain = ctx.createGain();
      gain.gain.setValueAtTime(0.14, now + offset);
      gain.gain.exponentialRampToValueAtTime(0.001, now + offset + 0.035);

      osc.connect(filter);
      filter.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now + offset);
      osc.stop(now + offset + 0.04);
    });
  }

  function playScrubTick() {
    if (!enabled) return;
    const ctx = ensureContext();
    if (!ctx) return;

    const now = ctx.currentTime;
    const jitter = 0.97 + Math.random() * 0.06;

    const osc = ctx.createOscillator();
    osc.type = "triangle";
    osc.frequency.setValueAtTime(340 * jitter, now);
    osc.frequency.exponentialRampToValueAtTime(160 * jitter, now + 0.02);

    const gain = ctx.createGain();
    gain.gain.setValueAtTime(0.14, now);
    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.025);

    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(now);
    osc.stop(now + 0.028);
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
    playPauseTap,
    playScrubTick,
    setEnabled,
    isEnabled,
  };
})();
