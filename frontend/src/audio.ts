// Audio utilities: 16kHz PCM mic streaming, 24kHz PCM playback, TTS fallback, and mandi ambient noise simulation

class AudioEngine {
  private playCtx: AudioContext | null = null;
  private nextStartTime = 0;
  private activeSources: AudioBufferSourceNode[] = [];

  private capCtx: AudioContext | null = null;
  private mediaStream: MediaStream | null = null;
  private processor: ScriptProcessorNode | null = null;

  private noiseCtx: AudioContext | null = null;
  private noiseNode: AudioBufferSourceNode | null = null;

  public speakText(text: string, lang: string = "hi-IN") {
    if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(text);
    utter.lang = lang.includes("tanglish") || lang.includes("tamil") ? "en-IN" : "hi-IN";
    utter.rate = 1.05;
    window.speechSynthesis.speak(utter);
  }

  public stopAllPlayback() {
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    for (const src of this.activeSources) {
      try {
        src.stop();
      } catch {
        // ignore
      }
    }
    this.activeSources = [];
    if (this.playCtx) {
      this.nextStartTime = this.playCtx.currentTime;
    }
  }

  public playPcm24kBase64(b64: string) {
    if (typeof window === "undefined") return;
    if (!this.playCtx) {
      this.playCtx = new AudioContext({ sampleRate: 24000 });
      this.nextStartTime = this.playCtx.currentTime;
    }
    if (this.playCtx.state === "suspended") {
      void this.playCtx.resume();
    }

    const raw = atob(b64);
    const bytes = new Uint8Array(raw.length);
    for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);

    const pcm16 = new Int16Array(bytes.buffer);
    const float32 = new Float32Array(pcm16.length);
    for (let i = 0; i < pcm16.length; i++) float32[i] = pcm16[i] / 32768;

    const buf = this.playCtx.createBuffer(1, float32.length, 24000);
    buf.getChannelData(0).set(float32);

    const src = this.playCtx.createBufferSource();
    src.buffer = buf;
    src.connect(this.playCtx.destination);
    const startAt = Math.max(this.playCtx.currentTime, this.nextStartTime);
    src.start(startAt);
    this.nextStartTime = startAt + buf.duration;
    this.activeSources.push(src);
    src.onended = () => {
      this.activeSources = this.activeSources.filter((s) => s !== src);
    };
  }

  public async startMicStream(onPcmChunk: (b64: string) => void): Promise<void> {
    this.mediaStream = await navigator.mediaDevices.getUserMedia({
      audio: {
        channelCount: 1,
        sampleRate: 16000,
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
    });
    this.capCtx = new AudioContext({ sampleRate: 16000 });
    const source = this.capCtx.createMediaStreamSource(this.mediaStream);
    this.processor = this.capCtx.createScriptProcessor(4096, 1, 1);

    this.processor.onaudioprocess = (ev) => {
      const input = ev.inputBuffer.getChannelData(0);
      const pcm16 = new Int16Array(input.length);
      for (let i = 0; i < input.length; i++) {
        const s = Math.max(-1, Math.min(1, input[i]));
        pcm16[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
      }
      const bytes = new Uint8Array(pcm16.buffer);
      let bin = "";
      for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
      onPcmChunk(btoa(bin));
    };

    source.connect(this.processor);
    this.processor.connect(this.capCtx.destination);
  }

  public stopMicStream() {
    if (this.processor) {
      this.processor.disconnect();
      this.processor = null;
    }
    if (this.mediaStream) {
      this.mediaStream.getTracks().forEach((t) => t.stop());
      this.mediaStream = null;
    }
    if (this.capCtx) {
      void this.capCtx.close();
      this.capCtx = null;
    }
  }

  public toggleMandiNoise(enable: boolean) {
    if (!enable) {
      if (this.noiseNode) {
        try {
          this.noiseNode.stop();
        } catch {
          // ignore
        }
        this.noiseNode = null;
      }
      return;
    }
    if (typeof window === "undefined") return;
    if (!this.noiseCtx) this.noiseCtx = new AudioContext();
    const len = this.noiseCtx.sampleRate * 2;
    const buffer = this.noiseCtx.createBuffer(1, len, this.noiseCtx.sampleRate);
    const data = buffer.getChannelData(0);
    let b0 = 0, b1 = 0, b2 = 0;
    for (let i = 0; i < len; i++) {
      const white = Math.random() * 2 - 1;
      b0 = 0.99765 * b0 + white * 0.099046;
      b1 = 0.96300 * b1 + white * 0.2965164;
      b2 = 0.57000 * b2 + white * 1.0526913;
      data[i] = (b0 + b1 + b2 + white * 0.1848) * 0.015;
    }
    const src = this.noiseCtx.createBufferSource();
    src.buffer = buffer;
    src.loop = true;
    src.connect(this.noiseCtx.destination);
    src.start();
    this.noiseNode = src;
  }
}

export const audioEngine = new AudioEngine();
