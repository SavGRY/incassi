import {TestBed} from '@angular/core/testing';
import {DocumentCropper} from './document-cropper';

describe('DocumentCropper', () => {
  let service: DocumentCropper;
  const scripts = (): HTMLScriptElement[] => [
    ...document.head.querySelectorAll<HTMLScriptElement>('script[src*="opencv"]'),
  ];

  beforeEach(() => {
    vi.useFakeTimers();
    service = TestBed.inject(DocumentCropper);
  });

  afterEach(() => {
    for (const script of scripts()) script.remove();
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it('stops waiting for OpenCV, without downloading it again', async () => {
    const waiting = expect(service.ready()).rejects.toThrow('too long');
    await vi.advanceTimersByTimeAsync(20000);
    await waiting;

    vi.stubGlobal('cv', {Mat: class {}});
    scripts()[0].dispatchEvent(new Event('load'));

    await expect(service.ready()).resolves.toBeUndefined();
    expect(scripts()).toHaveLength(1);
  });

  it('starts a stuck download over', async () => {
    const waiting = expect(service.ready()).rejects.toThrow('too long');
    await vi.advanceTimersByTimeAsync(120000);
    await waiting;

    service.load().catch(() => undefined);
    expect(scripts()).toHaveLength(2);
  });

  it('waits for OpenCV to start after the download', async () => {
    const cv: {onRuntimeInitialized?: () => void} = {};
    vi.stubGlobal('cv', cv);
    const ready = service.ready();
    scripts()[0].dispatchEvent(new Event('load'));
    cv.onRuntimeInitialized?.();

    await expect(ready).resolves.toBeUndefined();
  });

  it('fails when the script does not define OpenCV', async () => {
    const ready = expect(service.ready()).rejects.toThrow('did not start');
    scripts()[0].dispatchEvent(new Event('load'));
    await ready;
  });

  it('tries again after a failed download', async () => {
    const ready = expect(service.ready()).rejects.toThrow('could not be loaded');
    scripts()[0].dispatchEvent(new Event('error'));
    await ready;

    service.load().catch(() => undefined);
    expect(scripts()).toHaveLength(1);
  });
});
