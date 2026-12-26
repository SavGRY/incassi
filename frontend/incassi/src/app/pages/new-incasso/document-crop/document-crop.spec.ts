import {ComponentFixture, TestBed} from '@angular/core/testing';
import type {Corners} from '../../../models/Corners';
import {DocumentCropper} from '../../../services/document-cropper';
import {DocumentCrop} from './document-crop';

const FOUND: Corners = [
  {x: 0.2, y: 0.3},
  {x: 0.8, y: 0.3},
  {x: 0.8, y: 0.7},
  {x: 0.2, y: 0.7},
];
const WHOLE_PHOTO: Corners = [
  {x: 0, y: 0},
  {x: 1, y: 0},
  {x: 1, y: 1},
  {x: 0, y: 1},
];

describe('DocumentCrop', () => {
  let fixture: ComponentFixture<DocumentCrop>;
  let component: DocumentCrop;
  let cropped: File[];
  let cancelled: number;
  const cropper = {ready: vi.fn(), detect: vi.fn(), crop: vi.fn(), wholePhoto: vi.fn()};
  const result = new File(['crop'], 'foto.jpg', {type: 'image/jpeg'});
  const whole = new File(['whole'], 'foto.jpg', {type: 'image/jpeg'});

  const element = (): HTMLElement => fixture.nativeElement;
  const button = (label: string): HTMLButtonElement | undefined =>
    [...element().querySelectorAll<HTMLButtonElement>('p-button button')].find((b) => b.textContent?.trim() === label);
  const settle = async (): Promise<void> => {
    // Longer than the pause that lets the spinner show.
    await new Promise((resolve) => setTimeout(resolve, 70));
    await fixture.whenStable();
    fixture.detectChanges();
  };
  /** The browser has decoded the photo: jsdom never does it by itself. */
  const photoLoads = async (): Promise<void> => {
    element().querySelector('img')?.dispatchEvent(new Event('load'));
    await settle();
  };

  beforeEach(async () => {
    vi.stubGlobal('URL', Object.assign(URL, {createObjectURL: vi.fn(() => 'blob:photo'), revokeObjectURL: vi.fn()}));
    cropper.ready.mockReset().mockResolvedValue(undefined);
    cropper.detect.mockReset().mockResolvedValue(FOUND);
    cropper.crop.mockReset().mockResolvedValue(result);
    cropper.wholePhoto.mockReset().mockResolvedValue(whole);
    await TestBed.configureTestingModule({
      imports: [DocumentCrop],
      providers: [{provide: DocumentCropper, useValue: cropper}],
    }).compileComponents();
    fixture = TestBed.createComponent(DocumentCrop);
    component = fixture.componentInstance;
    fixture.componentRef.setInput('photo', new File(['jpeg'], 'foto.jpg', {type: 'image/jpeg'}));
    cropped = [];
    cancelled = 0;
    component.cropped.subscribe((file) => cropped.push(file));
    component.cancelled.subscribe(() => cancelled++);
    fixture.detectChanges();
    await settle();
  });

  afterEach(() => vi.unstubAllGlobals());

  it('cannot confirm before the document has been looked for', () => {
    expect(button('Usa foto')?.disabled).toBe(true);
  });

  it('crops along the corners it found', async () => {
    await photoLoads();
    expect(component.corners()).toEqual(FOUND);

    button('Usa foto')?.click();
    await settle();

    expect(cropper.crop).toHaveBeenCalledWith(element().querySelector('img'), FOUND);
    expect(cropped).toEqual([result]);
  });

  it('starts from the whole photo when no document is found', async () => {
    cropper.detect.mockResolvedValue(null);
    await photoLoads();

    expect(component.corners()).toEqual(WHOLE_PHOTO);
    expect(element().textContent).toContain('Non ho trovato i bordi');
    expect(button('Usa foto')?.disabled).toBe(false);
  });

  it('uses the whole photo when the cropping library cannot be loaded', async () => {
    cropper.ready.mockRejectedValue(new Error('offline'));
    await photoLoads();
    expect(element().querySelectorAll('[data-corner]')).toHaveLength(0);

    button('Usa foto intera')?.click();
    await settle();

    expect(cropper.crop).not.toHaveBeenCalled();
    expect(cropped).toEqual([whole]);
  });

  it('can use the whole photo while the cropping library is still loading', async () => {
    cropper.ready.mockReturnValue(new Promise(() => undefined));
    await photoLoads();

    button('Usa foto intera')?.click();
    await settle();

    expect(cropped).toEqual([whole]);
  });

  it('lets the corners be placed by hand when the detection fails', async () => {
    cropper.detect.mockRejectedValue(new Error('opencv'));
    await photoLoads();

    expect(element().querySelectorAll('[data-corner]')).toHaveLength(4);
    expect(element().textContent).toContain('Riconoscimento non riuscito');
    expect(button('Usa foto')?.disabled).toBe(false);
  });

  it('keeps the corner under the finger, past the edge and with a second finger down', async () => {
    await photoLoads();
    const frame = element().querySelector('img')?.parentElement as HTMLElement;
    vi.spyOn(frame, 'getBoundingClientRect').mockReturnValue(new DOMRect(0, 0, 100, 100));
    const [first, , third] = element().querySelectorAll<HTMLElement>('[data-corner]');
    // jsdom does not capture pointers.
    first.setPointerCapture = third.setPointerCapture = vi.fn();
    const pointer = (target: HTMLElement, type: string, pointerId: number, x: number, y: number) =>
      target.dispatchEvent(Object.assign(new MouseEvent(type, {clientX: x, clientY: y}), {pointerId}));

    pointer(first, 'pointerdown', 1, 20, 30);
    pointer(third, 'pointerdown', 2, 80, 70);
    pointer(third, 'pointermove', 2, 10, 10);
    pointer(first, 'pointermove', 1, -60, 30);
    expect(component.corners()[0]).toEqual({x: 0, y: 0.3});
    pointer(first, 'pointermove', 1, 10, 30);
    expect(component.corners()[0].x).toBeCloseTo(0.1);
    expect(component.corners()[2]).toEqual(FOUND[2]);

    pointer(first, 'lostpointercapture', 1, 10, 30);
    pointer(first, 'pointermove', 1, 50, 50);
    expect(component.corners()[0].x).toBeCloseTo(0.1);
  });

  it('refuses a file the browser cannot show', async () => {
    element().querySelector('img')?.dispatchEvent(new Event('error'));
    await settle();

    expect(element().textContent).toContain('Impossibile aprire la foto');
    expect(button('Usa foto')?.disabled).toBe(true);
  });

  it('moves a corner with the arrow keys, inside the photo', async () => {
    cropper.detect.mockResolvedValue(null);
    await photoLoads();
    const corner = element().querySelector('[data-corner]');

    corner?.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowRight'}));
    corner?.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowUp'}));

    expect(component.corners()[0]).toEqual({x: 0.01, y: 0});
  });

  it('does not crop along sides that cross each other', async () => {
    await photoLoads();
    component.corners.set([FOUND[1], FOUND[0], FOUND[2], FOUND[3]]);
    await settle();

    expect(button('Usa foto')?.disabled).toBe(true);
  });

  it('says so when the crop fails and can be tried again', async () => {
    cropper.crop.mockRejectedValueOnce(new Error('out of memory'));
    await photoLoads();
    button('Usa foto')?.click();
    await settle();

    expect(cropped).toEqual([]);
    expect(element().textContent).toContain('Ritaglio non riuscito');
    expect(button('Usa foto')?.disabled).toBe(false);
  });

  it('cancels and frees the photo', () => {
    button('Annulla')?.click();
    expect(cancelled).toBe(1);

    fixture.destroy();
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:photo');
  });
});
