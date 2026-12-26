import {DatePipe} from '@angular/common';
import {ChangeDetectionStrategy, Component, input} from '@angular/core';
import type {IncassiDocument} from '../../models/document';
import {DocumentActions} from '../document-actions/document-actions';
import {DocumentThumbnail} from '../document-thumbnail/document-thumbnail';

@Component({
  selector: 'app-document-card',
  imports: [DocumentThumbnail, DocumentActions, DatePipe],
  templateUrl: './document-card.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class DocumentCard {
  document = input.required<IncassiDocument>();
}
