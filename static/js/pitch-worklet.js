// AudioWorklet pitch detector — runs on the audio thread, so it keeps detecting
// even when the agent tab is backgrounded (unlike requestAnimationFrame, which
// Chrome throttles for hidden tabs). Posts the detected frequency to the main
// thread, which sends note/cents over WebSocket.

class PitchProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.size = 2048;
    this.buf = new Float32Array(this.size);
    this.pos = 0;
  }

  process(inputs) {
    const input = inputs[0];
    if (input && input[0]) {
      const ch = input[0];                 // 128 samples per block
      for (let i = 0; i < ch.length; i++) {
        this.buf[this.pos++] = ch[i];
        if (this.pos >= this.size) {        // full window (~46ms) -> analyse
          this.pos = 0;
          this.port.postMessage(this.autoCorrelate(this.buf, sampleRate));
        }
      }
    }
    return true;   // keep the processor alive
  }

  // cwilso ACF2+ autocorrelation
  autoCorrelate(buf, sampleRate) {
    let SIZE = buf.length, rms = 0;
    for (let i = 0; i < SIZE; i++) rms += buf[i] * buf[i];
    rms = Math.sqrt(rms / SIZE);
    if (rms < 0.01) return -1;             // too quiet
    let r1 = 0, r2 = SIZE - 1, thres = 0.2;
    for (let i = 0; i < SIZE / 2; i++) if (Math.abs(buf[i]) < thres) { r1 = i; break; }
    for (let i = 1; i < SIZE / 2; i++) if (Math.abs(buf[SIZE - i]) < thres) { r2 = SIZE - i; break; }
    const b = buf.slice(r1, r2); SIZE = b.length;
    if (SIZE < 4) return -1;
    const c = new Float32Array(SIZE);
    for (let i = 0; i < SIZE; i++) for (let j = 0; j < SIZE - i; j++) c[i] += b[j] * b[j + i];
    let d = 0; while (d < SIZE - 1 && c[d] > c[d + 1]) d++;
    let maxval = -1, maxpos = -1;
    for (let i = d; i < SIZE; i++) if (c[i] > maxval) { maxval = c[i]; maxpos = i; }
    let T0 = maxpos;
    if (T0 > 0 && T0 < SIZE - 1) {
      const x1 = c[T0 - 1], x2 = c[T0], x3 = c[T0 + 1];
      const a = (x1 + x3 - 2 * x2) / 2, bb = (x3 - x1) / 2;
      if (a) T0 = T0 - bb / (2 * a);
    }
    return T0 > 0 ? sampleRate / T0 : -1;
  }
}

registerProcessor("pitch-processor", PitchProcessor);
