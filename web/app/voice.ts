export async function capture(
  seconds: number,
  canvas: () => HTMLCanvasElement | null,
  finish: (b?: Blob, error?: string) => void,
) {
  const mimeType = [
    "audio/webm;codecs=opus",
    "audio/mp4",
    "audio/ogg;codecs=opus",
  ].find((t) => MediaRecorder.isTypeSupported(t));
  if (!mimeType) throw Error();
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: {
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: true,
      channelCount: { ideal: 1 },
    },
  });
  let ctx: AudioContext | undefined;
  const close = () => {
    stream.getTracks().forEach((t) => t.stop());
    void ctx?.close();
  };
  try {
    const recorder = new MediaRecorder(stream, {
      mimeType,
      audioBitsPerSecond: 64000,
    });
    ctx = new AudioContext();
    await ctx.resume();
    const analyser = ctx.createAnalyser();
    ctx.createMediaStreamSource(stream).connect(analyser);
    analyser.fftSize = 256;
    const data = new Float32Array(analyser.fftSize);
    const levels = new Float32Array(26);
    const chunks: Blob[] = [];
    let voiced = 0,
      failed = false;
    const started = performance.now();
    let frame = 0,
      send = true;
    let barColor = "";
    function draw() {
      frame = requestAnimationFrame(draw);
      const c = canvas()?.getContext("2d");
      if (!c) return;
      analyser.getFloatTimeDomainData(data);
      const rms = Math.sqrt(
        data.reduce((sum, v) => sum + v * v, 0) / data.length,
      );
      if (rms > 0.003) voiced++;
      levels.copyWithin(1, 0);
      levels[0] = Math.max(levels[1] * 0.92, Math.min(1, rms * 7));
      c.clearRect(0, 0, 604, 64);
      barColor ||= getComputedStyle(c.canvas).color;
      c.fillStyle = barColor;
      for (let i = 0; i < 51; i++) {
        const h =
          3 + levels[Math.abs(i - 25)] * 58 * Math.exp(-((i - 25) ** 2) / 160);
        c.beginPath();
        c.roundRect(i * 12, 32 - h / 2, 4, h, 2);
        c.fill();
      }
    }
    const stop = (submit: boolean) => {
      if (recorder.state === "recording") {
        send = submit;
        recorder.stop();
      }
    };
    recorder.ondataavailable = (e) => chunks.push(e.data);
    recorder.onerror = () => {
      failed = true;
      send = false;
    };
    recorder.onstop = () => {
      clearTimeout(timer);
      cancelAnimationFrame(frame);
      close();
      if (failed) finish(undefined, "Recording interrupted. Please try again.");
      else if (
        send &&
        (performance.now() - started < 360 || voiced < 2 || !chunks.length)
      )
        finish(
          undefined,
          "I couldn’t hear a full question. Check your microphone and try again.",
        );
      else finish(send ? new Blob(chunks, { type: mimeType }) : undefined);
    };
    recorder.start();
    const timer = setTimeout(() => stop(true), seconds * 1000);
    draw();
    return stop;
  } catch (e) {
    close();
    throw e;
  }
}

export function spoken(text: string) {
  return text
    .replace(/!?\[([^\]]*)\]\([^)]+\)/g, "$1")
    .replace(/(?:https?:\/\/|www\.)\S+/gi, "")
    .replace(/^\s*(?:[-+*>]|#+|[0-9]+\.)\s+/gm, "")
    .replace(/[*_~`]/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

export function englishVoice() {
  const voices = speechSynthesis
    .getVoices()
    .filter((v) => /^en\b/i.test(v.lang));
  const score = (v: SpeechSynthesisVoice) =>
    (v.localService ? 8 : 0) +
    (/en-IN/i.test(v.lang) ? 4 : 0) +
    (/natural|zira/i.test(v.name) ? 2 : 0) +
    (v.default ? 1 : 0);
  return voices.sort((a, b) => score(b) - score(a))[0] || null;
}
