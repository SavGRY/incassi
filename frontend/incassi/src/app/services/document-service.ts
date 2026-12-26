import {HttpClient, type HttpResourceRef, httpResource} from '@angular/common/http';
import {computed, Injectable, inject, linkedSignal, type Signal, signal} from '@angular/core';
import {firstValueFrom} from 'rxjs';
import {environment} from '../../environments/environment';
import type {IncassiDocument} from '../models/document';
import {hasHttpStatus, saveFile} from '../shared/utils';

@Injectable({providedIn: 'root'})
export class DocumentService {
  private readonly http = inject(HttpClient);

  private readonly API_URL = `${environment.apiUrl}/incassi`;

  /** The incassi deleted so far: every list leaves their documents out. */
  private readonly deletedIncassi = signal<number[]>([]);

  /**
   * The user's documents, newest first, `limit` of them when given. Those of an
   * incasso leave the list as soon as `deleteIncasso` deletes it.
   *
   * Call it from a component field (it needs an injection context): every
   * page opening loads the documents again, the ones just created included.
   */
  getDocuments(limit?: number): Signal<IncassiDocument[]> {
    const response = httpResource<IncassiDocument[]>(() => {
      // Read here to load again after a deletion: older documents take the free places.
      this.deletedIncassi();
      return {url: `${this.API_URL}/documents`, params: limit ? {limit} : undefined};
    });
    // No value while loading or after a failure: the page keeps the documents it had, none at first.
    const loaded = linkedSignal<IncassiDocument[] | undefined, IncassiDocument[]>({
      source: () => (response.hasValue() ? response.value() : undefined),
      computation: (documents, previous) => documents ?? previous?.value ?? [],
    });
    return computed(() => loaded().filter((document) => !this.deletedIncassi().includes(document.incasso_id)));
  }

  /**
   * The first page of the document `mediaId()` names, as a PNG.
   *
   * Call it from a component field: it needs an injection context.
   */
  getPreview(mediaId: () => number): HttpResourceRef<Blob | undefined> {
    return httpResource.blob(() => `${this.API_URL}/documents/${mediaId()}/preview`);
  }

  /**
   * Deletes an incasso for good, with its payments and all its documents.
   *
   * It rejects on a 404 too, but the incasso is gone: it leaves the lists as well.
   */
  async deleteIncasso(incassoId: number): Promise<void> {
    try {
      await firstValueFrom(this.http.delete(`${this.API_URL}/${incassoId}`));
    } catch (error) {
      if (hasHttpStatus(error, [404])) this.leaveOut(incassoId);
      throw error;
    }
    this.leaveOut(incassoId);
  }

  /** Saves the PDF of `document` on the device. */
  async download(document: IncassiDocument): Promise<void> {
    const name = document.type_of_media === 'scan' ? 'riepilogo' : 'busta';
    const pdf = await firstValueFrom(
      this.http.get(`${this.API_URL}/${document.incasso_id}/documents`, {
        params: {type_of_download: document.type_of_media},
        responseType: 'blob',
      })
    );
    saveFile(pdf, `${name}_${document.incasso_id}.pdf`);
  }

  private leaveOut(incassoId: number): void {
    this.deletedIncassi.update((ids) => [...ids, incassoId]);
  }
}
