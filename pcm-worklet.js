/**
 * AudioWorklet that converts the microphone stream (usually 44.1/48 kHz float32) into
 * 16 kHz mono 16-bit PCM, emitted in 100 ms chunks (1600 samples) - the format both
 * speech engines expect. Also reports an RMS level for the on-screen meter.
 */
const TARGET_RATE = 16000;
const CHUNK_SAMPLES = 1600; // 100 ms at 16 kHz

class PCMWorklet extends AudioWorkletProcessor {
  constructor() {
    super();
    this.ratio = sampleRate / TARGET_RATE;
    this.buffer = new Int16Array(CHUNK_SAMPLES);
    this.index = 0;
    this.position = 0;
    this.acc = 0;
    this.count = 0;
    this.levelSum = 0;
    this.levelFrames = 0;
    this.port.onmessage = (event) => {
      if (event.data?.type === "flush") this.flush();
    };
  }

  flush() {
    if (this.index > 0) {
      const out = this.buffer.slice(0, this.index);
      this.port.postMessage({ type: "pcm", buffer: out.buffer }, [out.buffer]);
      this.buffer = new Int16Array(CHUNK_SAMPLES);
      this.index = 0;
    }
    this.port.postMessage({ type: "flushed" });
  }

  process(inputs) {
    const channel = inputs[0] && inputs[0][0];
    if (!channel) return true;

    for (let i = 0; i < channel.length; i++) {
      const s = channel[i];
      this.levelSum += s * s;
      // Box-filter downsampling: average the source samples that map onto one output sample.
      this.acc += s;
      this.count++;
      this.position += 1;
      if (this.position >= this.ratio) {
        this.position -= this.ratio;
        const v = Math.max(-1, Math.min(1, this.acc / this.count));
        this.buffer[this.index++] = v < 0 ? v * 0x8000 : v * 0x7fff;
        this.acc = 0;
        this.count = 0;
        if (this.index === CHUNK_SAMPLES) {
          this.port.postMessage({ type: "pcm", buffer: this.buffer.buffer }, [this.buffer.buffer]);
          this.buffer = new Int16Array(CHUNK_SAMPLES);
          this.index = 0;
        }
      }
    }

    this.levelFrames += channel.length;
    if (this.levelFrames >= 2048) {
      this.port.postMessage({ type: "level", rms: Math.sqrt(this.levelSum / this.levelFrames) });
      this.levelSum = 0;
      this.levelFrames = 0;
    }
    return true;
  }
}

registerProcessor("pcm-worklet", PCMWorklet);
