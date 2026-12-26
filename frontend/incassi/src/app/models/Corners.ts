/** A point of a photo, as fractions (0 to 1) of its width and height. */
export interface Point {
  x: number;
  y: number;
}

/** The corners of a document: top left, top right, bottom right, bottom left. */
export type Corners = [Point, Point, Point, Point];
