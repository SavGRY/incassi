import {
  ChangeDetectionStrategy,
  Component,
  computed,
  inject,
  input,
  type OnDestroy,
  type OnInit,
  output,
  signal,
} from '@angular/core';
import {Button} from '@openng/optimus-ui/button';
import {Dialog} from '@openng/optimus-ui/dialog';
import {Message} from '@openng/optimus-ui/message';
import type {Corners, Point} from '../../../models/Corners';
import {DocumentCropper} from '../../../services/document-cropper';

/**
 * Shows a photo with the outline of the document found in it. The user drags
 * the corners when they are off, then confirms.
 */
@Component({
  selector: 'app-document-crop',
  imports: [Button, Dialog, Message],
  templateUrl: './document-crop.html',
  styleUrl: './document-crop.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class DocumentCrop implements OnInit, OnDestroy {
  private readonly cropper = inject(DocumentCropper);

  photo = input.required<File>();
  cropped = output<File>();
  cancelled = output<void>();

  readonly CORNER_LABELS = ['in alto a sinistra', 'in alto a destra', 'in basso a destra', 'in basso a sinistra'];
  /** How far an arrow key moves a corner. */
  private readonly KEY_STEPS: Record<string, Point> = {
    ArrowLeft: {x: -0.01, y: 0},
    ArrowRight: {x: 0.01, y: 0},
    ArrowUp: {x: 0, y: -0.01},
    ArrowDown: {x: 0, y: 0.01},
  };

  photoUrl = signal('');
  /**
   * - `opening`: the browser is decoding the photo;
   * - `loading`: waiting for OpenCV, only slow the first time. The whole photo can already be used;
   * - `detecting`: looking for the document;
   * - `ready`: the corners can be moved;
   * - `uncroppable`: OpenCV did not load, only the whole photo can be used;
   * - `unreadable`: the browser cannot show the file.
   */
  state = signal<'opening' | 'loading' | 'detecting' | 'ready' | 'uncroppable' | 'unreadable'>('opening');
  message = signal<string | null>(null);
  corners = signal<Corners>([
    {x: 0, y: 0},
    {x: 1, y: 0},
    {x: 1, y: 1},
    {x: 0, y: 1},
  ]);
  isCropping = signal(false);
  /** The finger dragging a corner, and how far from the corner it grabbed it. One at a time. */
  private drag: {pointerId: number; offset: Point} | null = null;
  private isDestroyed = false;

  /** The sides do not cross: every turn from one side to the next goes the same way. */
  private readonly isConvex = computed(() =>
    this.corners().every((corner, i, corners) => {
      const next = corners[(i + 1) % 4];
      const afterNext = corners[(i + 2) % 4];
      return (next.x - corner.x) * (afterNext.y - next.y) - (next.y - corner.y) * (afterNext.x - next.x) > 0;
    })
  );
  /** Without OpenCV the photo can only be used as it is. */
  usesWholePhoto = computed(() => this.state() === 'loading' || this.state() === 'uncroppable');
  canConfirm = computed(() => this.usesWholePhoto() || (this.state() === 'ready' && this.isConvex()));
  /** The outline, on the 100 x 100 grid the SVG stretches over the photo. */
  outline = computed(
    () =>
      `M${this.corners()
        .map(({x, y}) => `${x * 100} ${y * 100}`)
        .join('L')}Z`
  );

  ngOnInit(): void {
    this.photoUrl.set(URL.createObjectURL(this.photo()));
  }

  ngOnDestroy(): void {
    this.isDestroyed = true;
    URL.revokeObjectURL(this.photoUrl());
  }

  async onPhotoLoaded(photo: HTMLImageElement): Promise<void> {
    this.state.set('loading');
    try {
      await this.cropper.ready();
    } catch (error) {
      console.error('OpenCV is not available', error);
      this.message.set('Ritaglio non disponibile: puoi usare la foto intera.');
      this.state.set('uncroppable');
      return;
    }
    this.state.set('detecting');
    await this.nextPaint();
    // Cancelled, or used whole, in the meantime.
    if (this.isDestroyed) return;
    try {
      const corners = await this.cropper.detect(photo);
      if (corners) this.corners.set(corners);
      else this.message.set('Non ho trovato i bordi del documento: trascina gli angoli per ritagliarlo.');
    } catch (error) {
      console.error('Document detection failed', error);
      this.message.set('Riconoscimento non riuscito: trascina gli angoli per ritagliare il documento.');
    }
    this.state.set('ready');
  }

  onPhotoError(): void {
    this.message.set('Impossibile aprire la foto, riprova.');
    this.state.set('unreadable');
  }

  onDragStart(event: PointerEvent, index: number, frame: HTMLElement): void {
    if (this.drag) return;
    (event.currentTarget as HTMLElement).setPointerCapture(event.pointerId);
    const pointer = this.pointerOn(frame, event);
    const corner = this.corners()[index];
    this.drag = {pointerId: event.pointerId, offset: {x: corner.x - pointer.x, y: corner.y - pointer.y}};
  }

  /** Keeps the corner under the finger moving over `frame`, the photo on screen. */
  onDrag(event: PointerEvent, index: number, frame: HTMLElement): void {
    if (this.drag?.pointerId !== event.pointerId) return;
    const pointer = this.pointerOn(frame, event);
    this.setCorner(index, {x: pointer.x + this.drag.offset.x, y: pointer.y + this.drag.offset.y});
  }

  /** The browser always releases the pointer, even when the drag is interrupted. */
  onDragEnd(event: PointerEvent): void {
    if (this.drag?.pointerId === event.pointerId) this.drag = null;
  }

  onKey(event: KeyboardEvent, index: number): void {
    const step = this.KEY_STEPS[event.key];
    if (!step) return;
    event.preventDefault();
    const corner = this.corners()[index];
    this.setCorner(index, {x: corner.x + step.x, y: corner.y + step.y});
  }

  async onConfirm(photo: HTMLImageElement): Promise<void> {
    if (!this.canConfirm() || this.isCropping()) return;
    this.isCropping.set(true);
    this.message.set(null);
    const wholePhoto = this.usesWholePhoto();
    await this.nextPaint();
    try {
      const file = wholePhoto ? await this.cropper.wholePhoto(photo) : await this.cropper.crop(photo, this.corners());
      this.cropped.emit(file);
    } catch (error) {
      console.error('Document crop failed', error);
      this.message.set('Ritaglio non riuscito, riprova.');
    } finally {
      this.isCropping.set(false);
    }
  }

  /** OpenCV blocks the page while it works: lets the browser show the spinner first. */
  private nextPaint(): Promise<void> {
    return new Promise((resolve) => setTimeout(resolve, 50));
  }

  private pointerOn(frame: HTMLElement, event: PointerEvent): Point {
    const {left, top, width, height} = frame.getBoundingClientRect();
    return {x: (event.clientX - left) / width, y: (event.clientY - top) / height};
  }

  /** Puts a corner at `point`, or at the closest edge of the photo. */
  private setCorner(index: number, {x, y}: Point): void {
    const corner = {x: this.clamp(x), y: this.clamp(y)};
    this.corners.update((corners) => corners.map((old, i) => (i === index ? corner : old)) as Corners);
  }

  private clamp(value: number): number {
    return Math.min(1, Math.max(0, value));
  }
}
