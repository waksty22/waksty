class RecipeCapture extends AudioWorkletProcessor {
  constructor() {
    super();
    this.samples = new Float32Array(sampleRate * 6);
    this.offset = 0;
    this.finished = false;
    this.port.onmessage = () => this.finish();
  }
  finish() {
    if (this.finished) return;
    this.finished = true;
    const captured = this.samples.slice(0, this.offset);
    this.port.postMessage({captured, rate: sampleRate}, [captured.buffer]);
  }
  process(inputs) {
    const input = inputs[0]?.[0];
    if (input && !this.finished) {
      const remaining = this.samples.length - this.offset;
      this.samples.set(input.subarray(0, remaining), this.offset);
      this.offset += Math.min(input.length, remaining);
      if (this.offset >= this.samples.length) this.finish();
    }
    return true;
  }
}
registerProcessor("recipe-capture", RecipeCapture);
