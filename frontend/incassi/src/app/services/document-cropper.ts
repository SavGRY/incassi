import {DOCUMENT} from '@angular/common';
import {Injectable, inject} from '@angular/core';
import type {Corners, Point} from '../models/Corners';

// biome-ignore lint/suspicious/noExplicitAny: OpenCV.js ships no types.
type OpenCv = any;

/** A four-sided shape, in pixels. */
interface Quad {
  points: Point[];
  area: number;
}

/** Finds a document in a photo and cuts it out, straightened like a scan. */
@Injectable({
  providedIn: 'root',
})
export class DocumentCropper {
  private readonly document = inject(DOCUMENT);

  private readonly OPENCV_URL = 'vendor/opencv.js';
  /** How long the user waits for OpenCV before going on without it. */
  private readonly LOAD_TIMEOUT_MS = 20000;
  /** How long a download may take before it counts as stuck, and the next photo starts it over. */
  private readonly STUCK_TIMEOUT_MS = 120000;
  /** Enough to print sharply, and under the canvas limit of iPhones. */
  private readonly MAX_SIDE = 3000;
  /** The edges are looked for on a small copy: faster, and with less noise. */
  private readonly DETECTION_SIDE = 800;
  /** How much of the photo a shape must fill to be the document, not a detail of it... */
  private readonly MIN_AREA = 0.1;
  /** ...nor the edge of the photo itself. */
  private readonly MAX_AREA = 0.98;
  /** How strong an edge must be to count: faint ones close the outline of a blurry sheet. */
  private readonly EDGE_THRESHOLDS = [15, 30, 50];
  /** Sizes, in pixels, of the brush the edges are drawn with, to close their gaps. */
  private readonly EDGE_WIDTHS = [3, 5, 9];

  private opencv?: Promise<void>;

  /**
   * Loads OpenCV (9 MB) the first time it is needed.
   *
   * Resolves to nothing on purpose: `window.cv` has a `then` method, and a
   * promise resolved with it would never settle.
   */
  load(): Promise<void> {
    this.opencv ??= new Promise<void>((resolve, reject) => {
      const script = this.document.createElement('script');
      script.src = this.OPENCV_URL;
      script.onload = () => {
        // Some browsers, such as Cromite, turn WebAssembly off.
        if (!this.cv) return reject(new Error('OpenCV did not start'));
        if (this.cv.Mat) return resolve();
        this.cv.onRuntimeInitialized = () => resolve();
        this.cv.onAbort = reject;
      };
      script.onerror = () => {
        script.remove();
        reject(new Error('OpenCV could not be loaded'));
      };
      setTimeout(() => reject(new Error('The download of OpenCV is stuck')), this.STUCK_TIMEOUT_MS);
      this.document.head.append(script);
    }).catch((error) => {
      // The next photo tries again.
      this.opencv = undefined;
      throw error;
    });
    return this.opencv;
  }

  /**
   * Like `load`, but gives up after `LOAD_TIMEOUT_MS`. The download goes on in
   * the background, so the next photo may find OpenCV ready.
   */
  async ready(): Promise<void> {
    let timer: ReturnType<typeof setTimeout> | undefined;
    const timeout = new Promise<never>((_, reject) => {
      timer = setTimeout(() => reject(new Error('OpenCV is taking too long')), this.LOAD_TIMEOUT_MS);
    });
    try {
      await Promise.race([this.load(), timeout]);
    } finally {
      clearTimeout(timer);
    }
  }

  /**
   * The corners of the document in `photo`, `null` when there is none.
   *
   * A sheet is a clean area closed by an edge, while the grain or the glare of
   * the table around it is full of small ones. So the edges are drawn, and the
   * biggest four-sided hole they leave is the sheet. They are looked for in the
   * brightness and in the saturation: paper has little color, a table often
   * has a lot.
   */
  async detect(photo: HTMLImageElement): Promise<Corners | null> {
    await this.load();
    const cv = this.cv;
    const canvas = this.draw(photo, this.DETECTION_SIDE);
    const image = cv.imread(canvas);
    const gray = new cv.Mat();
    const channels = new cv.MatVector();
    const edges = new cv.Mat();
    const mats = [image, gray, channels, edges];
    try {
      cv.cvtColor(image, gray, cv.COLOR_RGBA2GRAY);
      cv.cvtColor(image, image, cv.COLOR_RGBA2RGB);
      cv.cvtColor(image, image, cv.COLOR_RGB2HSV);
      cv.split(image, channels);
      const saturation = channels.get(1);
      mats.push(saturation);

      let biggest: Quad | null = null;
      for (const channel of [gray, saturation]) {
        cv.GaussianBlur(channel, channel, new cv.Size(5, 5), 0);
        for (const threshold of this.EDGE_THRESHOLDS) {
          for (const width of this.EDGE_WIDTHS) {
            cv.Canny(channel, edges, threshold, threshold * 3);
            const brush = cv.Mat.ones(width, width, cv.CV_8U);
            cv.dilate(edges, edges, brush);
            brush.delete();
            const quad = this.biggestHole(edges);
            if (quad && quad.area > (biggest?.area ?? 0)) biggest = quad;
          }
        }
      }
      return biggest && this.toCorners(biggest.points, canvas);
    } finally {
      for (const mat of mats) mat.delete();
    }
  }

  /** Cuts `photo` along `corners` and straightens the result into a JPEG. */
  async crop(photo: HTMLImageElement, corners: Corners): Promise<File> {
    await this.load();
    const cv = this.cv;
    const canvas = this.draw(photo, this.MAX_SIDE);
    const [topLeft, topRight, bottomRight, bottomLeft] = corners.map(({x, y}) => ({
      x: x * canvas.width,
      y: y * canvas.height,
    }));
    const width = Math.round(Math.max(this.distance(topLeft, topRight), this.distance(bottomLeft, bottomRight)));
    const height = Math.round(Math.max(this.distance(topLeft, bottomLeft), this.distance(topRight, bottomRight)));

    const image = cv.imread(canvas);
    const from = cv.matFromArray(
      4,
      1,
      cv.CV_32FC2,
      [topLeft, topRight, bottomRight, bottomLeft].flatMap(({x, y}) => [x, y])
    );
    const to = cv.matFromArray(4, 1, cv.CV_32FC2, [0, 0, width, 0, width, height, 0, height]);
    const transform = cv.getPerspectiveTransform(from, to);
    try {
      cv.warpPerspective(image, image, transform, new cv.Size(width, height));
      cv.imshow(canvas, image);
    } finally {
      for (const mat of [image, from, to, transform]) mat.delete();
    }
    return this.toJpeg(canvas);
  }

  /** The photo as it is, only made smaller when it is huge. Works without OpenCV. */
  wholePhoto(photo: HTMLImageElement): Promise<File> {
    return this.toJpeg(this.draw(photo, this.MAX_SIDE));
  }

  private get cv(): OpenCv {
    return (this.document.defaultView as OpenCv).cv;
  }

  private distance(a: Point, b: Point): number {
    return Math.hypot(a.x - b.x, a.y - b.y);
  }

  private draw(photo: HTMLImageElement, maxSide: number): HTMLCanvasElement {
    const scale = Math.min(1, maxSide / Math.max(photo.naturalWidth, photo.naturalHeight));
    const canvas = this.document.createElement('canvas');
    canvas.width = Math.round(photo.naturalWidth * scale);
    canvas.height = Math.round(photo.naturalHeight * scale);
    const context = canvas.getContext('2d');
    if (!context) throw new Error('No canvas available');
    context.drawImage(photo, 0, 0, canvas.width, canvas.height);
    return canvas;
  }

  private toJpeg(canvas: HTMLCanvasElement): Promise<File> {
    return new Promise((resolve, reject) => {
      canvas.toBlob(
        (blob) => {
          if (blob) resolve(new File([blob], `foto-${Date.now()}.jpg`, {type: 'image/jpeg'}));
          else reject(new Error('The photo could not be encoded'));
        },
        'image/jpeg',
        0.9
      );
    });
  }

  /** The biggest four-sided area enclosed by `edges`, in pixels. */
  private biggestHole(edges: OpenCv): Quad | null {
    const cv = this.cv;
    const contours = new cv.MatVector();
    const hierarchy = new cv.Mat();
    const hull = new cv.Mat();
    const polygon = new cv.Mat();
    const photoArea = edges.rows * edges.cols;
    let biggest: Quad | null = null;
    try {
      cv.findContours(edges, contours, hierarchy, cv.RETR_CCOMP, cv.CHAIN_APPROX_SIMPLE);
      for (let i = 0; i < contours.size(); i++) {
        // The fourth number is the parent: only holes have one.
        if (hierarchy.data32S[4 * i + 3] < 0) continue;
        const contour = contours.get(i);
        // The hull ignores small dents, such as a finger holding the sheet.
        cv.convexHull(contour, hull);
        cv.approxPolyDP(hull, polygon, 0.03 * cv.arcLength(hull, true), true);
        const area = cv.contourArea(polygon);
        // An area much smaller than its hull is jagged, not a sheet.
        const isSolid = cv.contourArea(contour) > 0.8 * area;
        contour.delete();
        if (polygon.rows !== 4 || !isSolid || area <= (biggest?.area ?? 0)) continue;
        if (area < this.MIN_AREA * photoArea || area > this.MAX_AREA * photoArea) continue;
        const [x1, y1, x2, y2, x3, y3, x4, y4] = polygon.data32S;
        const points = [
          {x: x1, y: y1},
          {x: x2, y: y2},
          {x: x3, y: y3},
          {x: x4, y: y4},
        ];
        biggest = {points, area};
      }
      return biggest;
    } finally {
      for (const mat of [contours, hierarchy, hull, polygon]) mat.delete();
    }
  }

  /** Puts the points clockwise from the top left one, as fractions of the photo. */
  private toCorners(points: Point[], {width, height}: HTMLCanvasElement): Corners {
    const centerX = points.reduce((sum, {x}) => sum + x, 0) / points.length;
    const centerY = points.reduce((sum, {y}) => sum + y, 0) / points.length;
    const angle = ({x, y}: Point): number => Math.atan2(y - centerY, x - centerX);
    const clockwise = [...points].sort((a, b) => angle(a) - angle(b));
    const sums = clockwise.map(({x, y}) => x + y);
    const first = sums.indexOf(Math.min(...sums));
    return [...clockwise.slice(first), ...clockwise.slice(0, first)].map(({x, y}) => ({
      x: x / width,
      y: y / height,
    })) as Corners;
  }
}
