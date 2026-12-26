import {ChangeDetectionStrategy, Component, computed, inject, signal} from '@angular/core';
import {RouterLink} from '@angular/router';
import {ConfirmationService, MessageService} from '@openng/optimus-ui/api';
import {ButtonDirective, ButtonIcon} from '@openng/optimus-ui/button';
import {ConfirmDialog} from '@openng/optimus-ui/confirmdialog';
import {Toast} from '@openng/optimus-ui/toast';
import type {DocumentType} from '../../models/document';
import {IncassiDocument} from '../../models/document';
import {DocumentService} from '../../services/document-service';
import {DocumentListItem} from '../../shared/document-list-item/document-list-item';

type DocumentFilter = 'tutti' | DocumentType;

@Component({
  selector: 'app-documenti-list',
  imports: [DocumentListItem, RouterLink, ButtonDirective, ButtonIcon, ConfirmDialog, Toast],
  templateUrl: './document-list.html',
  providers: [ConfirmationService, MessageService],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class DocumentList {
  private readonly documentService = inject(DocumentService);

  private readonly documents = this.documentService.getDocuments();

  filter = signal<DocumentFilter>('tutti');

  filteredDocuments = computed(() => {
    const documents: IncassiDocument[] = this.documents();
    return this.filter() === 'tutti' ? documents : documents.filter((el) => el.type_of_media === this.filter());
  });

  setFilter(filtro: DocumentFilter): void {
    this.filter.set(filtro);
  }
}
