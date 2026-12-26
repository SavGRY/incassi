import {ChangeDetectionStrategy, Component, inject, input} from '@angular/core';
import {ConfirmationService, type MenuItem, MessageService} from '@openng/optimus-ui/api';
import {Button} from '@openng/optimus-ui/button';
import {Menu} from '@openng/optimus-ui/menu';
import type {IncassiDocument} from '../../models/document';
import {DocumentService} from '../../services/document-service';
import {DELETE_INCASSO_ERRORS, DOWNLOAD_ERRORS} from '../utils';

/**
 * The menu with what can be done on a document.
 *
 * The page provides `ConfirmationService` and `MessageService`, and holds the
 * one `<p-confirmdialog>` and `<p-toast>` that all its menus share.
 */
@Component({
  selector: 'app-document-actions',
  imports: [Button, Menu],
  templateUrl: './document-actions.html',
  styleUrl: './document-actions.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class DocumentActions {
  private readonly documentService = inject(DocumentService);
  private readonly confirmationService = inject(ConfirmationService);
  private readonly messageService = inject(MessageService);

  document = input.required<IncassiDocument>();

  readonly actions: MenuItem[] = [
    {label: 'Scarica', icon: 'fa fa-regular fa-download', command: () => this.onDownload()},
    {
      label: 'Elimina',
      icon: 'fa fa-regular fa-trash',
      iconClass: 'text-red-600! dark:text-red-400!',
      labelClass: 'text-red-600 dark:text-red-400',
      command: () => this.onDelete(),
    },
  ];

  async onDownload(): Promise<void> {
    try {
      await this.documentService.download(this.document());
    } catch (error) {
      this.showError(error, DOWNLOAD_ERRORS, 'Non è stato possibile scaricare il documento. Riprova.');
    }
  }

  onDelete(): void {
    this.confirmationService.confirm({
      header: `Eliminare l'incasso #${this.document().incasso_id}?`,
      message: "L'incasso, i suoi pagamenti e tutti i suoi documenti (busta e riepilogo) andranno persi per sempre.",
      icon: 'fa fa-regular fa-triangle-exclamation',
      acceptLabel: 'Elimina',
      rejectLabel: 'Annulla',
      acceptButtonProps: {severity: 'danger'},
      rejectButtonProps: {severity: 'secondary', outlined: true},
      accept: () => this.deleteIncasso(),
    });
  }

  private async deleteIncasso(): Promise<void> {
    const incassoId = this.document().incasso_id;
    try {
      await this.documentService.deleteIncasso(incassoId);
      this.messageService.add({severity: 'success', summary: `Incasso #${incassoId} eliminato.`});
    } catch (error) {
      this.showError(error, DELETE_INCASSO_ERRORS, "Non è stato possibile eliminare l'incasso. Riprova.");
    }
  }

  private showError(error: unknown, messages: Record<number, string>, fallback: string): void {
    const status = (error as {status?: number}).status ?? 0;
    this.messageService.add({severity: 'error', summary: messages[status] ?? fallback, life: 6000});
  }
}
