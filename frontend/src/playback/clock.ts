// A TypeScript port of pitch-replay's playback.py. It knows nothing about the
// screen: position is a fractional frame number, advanced by elapsed time.

export const SPEEDS = [0.25, 0.5, 1, 2, 4, 8] as const;
export type Speed = (typeof SPEEDS)[number];

export class PlaybackClock {
  position = 0;
  speed: Speed = 1;
  // Unlike pitch-replay's window, a web page starts paused: no autoplay surprise.
  paused = true;

  constructor(
    readonly nFrames: number,
    readonly fps: number,
  ) {
    if (nFrames < 0 || !(fps > 0)) throw new Error("nFrames must be >= 0 and fps > 0");
  }

  get frame(): number {
    return Math.floor(Math.max(0, Math.min(this.position, this.lastFrame)));
  }

  get lastFrame(): number {
    return Math.max(0, this.nFrames - 1);
  }

  get seconds(): number {
    return this.position / this.fps;
  }

  tick(dtSeconds: number): void {
    if (!Number.isFinite(dtSeconds)) throw new Error("tick must be finite");
    if (!this.paused) this.position += dtSeconds * this.fps * this.speed;
    this.clamp();
  }

  seekTo(seconds: number): void {
    this.position = seconds * this.fps;
    this.clamp();
  }

  seekBy(seconds: number): void {
    this.seekTo(this.seconds + seconds);
  }

  togglePause(): void {
    if (this.nFrames === 0) return;
    // Pressing play at the end restarts, like a video player.
    if (this.paused && this.position >= this.lastFrame) this.position = 0;
    this.paused = !this.paused;
  }

  faster(): void {
    this.speed = SPEEDS[Math.min(SPEEDS.length - 1, SPEEDS.indexOf(this.speed) + 1)] ?? this.speed;
  }

  slower(): void {
    this.speed = SPEEDS[Math.max(0, SPEEDS.indexOf(this.speed) - 1)] ?? this.speed;
  }

  private clamp(): void {
    this.position = Math.max(0, Math.min(this.lastFrame, this.position));
    if (this.position >= this.lastFrame) this.paused = true;
  }
}
