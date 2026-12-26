import {CurrencyPipe, DatePipe} from '@angular/common';
import {ChangeDetectionStrategy, Component, computed, input} from '@angular/core';
import {Tag} from '@openng/optimus-ui/tag';
import type {IncassiDocument} from '../../models/document';
import {DocumentActions} from '../document-actions/document-actions';
import {DocumentThumbnail} from '../document-thumbnail/document-thumbnail';
import {DOCUMENT_TAGS} from '../utils';

@Component({
  selector: 'app-document-list-item',
  imports: [DocumentThumbnail, DocumentActions, DatePipe, CurrencyPipe, Tag],
  templateUrl: './document-list-item.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class DocumentListItem {
  document = input.required<IncassiDocument>();

  tag = computed(() => DOCUMENT_TAGS[this.document().type_of_media]);
}
