/**
 * A small stand in for the Web Audio API, enough for the reward sounds' player (reward/sound/):
 * it records the buffer sources started (what would sound, when, how fast and from where) and
 * makes buffers that hold data, and nothing makes sound. jsdom has no Web Audio.
 */
import { vi } from 'vitest'

type Started = { buffer: FakeBuffer | null; at: number; offset: number; rate: number }

class FakeParam {
  value: number
  constructor(value = 1) {
    this.value = value
  }
  setValueAtTime = vi.fn((value: number) => {
    this.value = value
    return this
  })
  linearRampToValueAtTime = vi.fn(() => this)
  setTargetAtTime = vi.fn(() => this)
  setValueCurveAtTime = vi.fn(() => this)
  cancelScheduledValues = vi.fn(() => this)
}

class FakeNode {
  channelCount = 2
  channelCountMode = 'max'
  connect = vi.fn((node: unknown) => node)
  disconnect = vi.fn()
}

export class FakeBuffer {
  readonly numberOfChannels: number
  readonly length: number
  readonly sampleRate: number
  private readonly data: Float32Array[]
  constructor(channels: number, length: number, sampleRate: number) {
    this.numberOfChannels = channels
    this.length = length
    this.sampleRate = sampleRate
    this.data = Array.from({ length: channels }, () => new Float32Array(length))
  }
  getChannelData(channel: number): Float32Array {
    const data = this.data[channel]
    if (!data) throw new Error('No such channel.')
    return data
  }
}

export class FakeAudioContext {
  state: AudioContextState = 'running'
  currentTime = 0
  readonly sampleRate = 8000
  readonly destination = new FakeNode()
  /** Every buffer source started, in order. */
  readonly started: Started[] = []
  /** Every decode asked for. When set, a decode fails. */
  decodes = 0
  failDecode = false

  createGain() {
    return Object.assign(new FakeNode(), { gain: new FakeParam(1) })
  }
  createWaveShaper() {
    return Object.assign(new FakeNode(), { curve: null as Float32Array | null, oversample: 'none' })
  }
  createConvolver() {
    return Object.assign(new FakeNode(), { buffer: null as FakeBuffer | null, normalize: true })
  }
  createBiquadFilter() {
    return Object.assign(new FakeNode(), { type: 'lowpass', frequency: new FakeParam(350), Q: new FakeParam(1) })
  }
  createBuffer(channels: number, length: number, sampleRate: number) {
    return new FakeBuffer(channels, length, sampleRate)
  }
  createBufferSource() {
    const { started } = this
    const source = Object.assign(new FakeNode(), {
      buffer: null as FakeBuffer | null,
      playbackRate: new FakeParam(1),
      start: vi.fn((at?: number, offset?: number) => {
        started.push({ buffer: source.buffer, at: at ?? 0, offset: offset ?? 0, rate: source.playbackRate.value })
      }),
      stop: vi.fn(),
    })
    return source
  }
  /** A decoded recording: a short tone that starts 5 ms in (a decoder's padding). */
  decodeAudioData(bytes: ArrayBuffer): Promise<FakeBuffer> {
    this.decodes += 1
    if (this.failDecode || bytes.byteLength === 0) return Promise.reject(new DOMException('Unable to decode audio data', 'EncodingError'))
    const buffer = new FakeBuffer(1, 800, this.sampleRate)
    const data = buffer.getChannelData(0)
    for (let frame = 40; frame < data.length; frame++) data[frame] = Math.sin(frame / 3) * Math.exp(-(frame - 40) / 200)
    return Promise.resolve(buffer)
  }
  resume() {
    this.state = 'running'
    return Promise.resolve()
  }
  suspend() {
    this.state = 'suspended'
    return Promise.resolve()
  }
  close() {
    this.state = 'closed'
    return Promise.resolve()
  }
}

/** As AudioContext, for the code under test. */
export function asContext(context: FakeAudioContext): AudioContext {
  return context as unknown as AudioContext
}
