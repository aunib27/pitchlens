import { describe, expect, it } from "vitest";
import { PlaybackClock } from "./clock";

describe("PlaybackClock", () => {
  it("starts paused and does not move while paused", () => {
    const c = new PlaybackClock(250, 25);
    c.tick(1);
    expect(c.paused).toBe(true);
    expect(c.position).toBe(0);
  });

  it("advances by elapsed time times fps times speed", () => {
    const c = new PlaybackClock(250, 25);
    c.togglePause();
    c.tick(1);
    expect(c.position).toBe(25);
    c.faster();
    c.tick(1);
    expect(c.position).toBe(75);
  });

  it("clamps at the end and pauses", () => {
    const c = new PlaybackClock(100, 25);
    c.togglePause();
    c.tick(60);
    expect(c.frame).toBe(99);
    expect(c.paused).toBe(true);
  });

  it("restarts when play is pressed at the end", () => {
    const c = new PlaybackClock(100, 25);
    c.seekTo(999);
    c.togglePause();
    expect(c.position).toBe(0);
    expect(c.paused).toBe(false);
  });

  it("seeks in seconds and clamps at zero", () => {
    const c = new PlaybackClock(1000, 25);
    c.seekTo(10);
    expect(c.frame).toBe(250);
    c.seekBy(-60);
    expect(c.frame).toBe(0);
  });

  it("keeps speed within the allowed steps", () => {
    const c = new PlaybackClock(10, 25);
    for (let i = 0; i < 10; i++) c.faster();
    expect(c.speed).toBe(8);
    for (let i = 0; i < 10; i++) c.slower();
    expect(c.speed).toBe(0.25);
  });

  it("an empty clip never plays", () => {
    const c = new PlaybackClock(0, 25);
    c.togglePause();
    expect(c.paused).toBe(true);
  });
});
